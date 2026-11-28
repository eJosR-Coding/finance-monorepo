"""Build the Excel workbook that cross-checks the engine.

The point is NOT to paste our numbers into a spreadsheet - that would prove
nothing. Every cell here is a live Excel formula, so the schedule recomputes
inside Excel and a comparison block subtracts it from what the system produced.
If the difference column is not zero, one of the two is wrong.

Same rules as the engine: weekly periods, a grace plan per period (T total,
P partial, S none), a constant French installment and every amount rounded to
7 decimals.

Formula names are written in English (PMT, ROUND). Excel stores them that way
and renders them localized, so a Spanish Excel shows PAGO and REDONDEAR.

Run it with:  uv run python scripts/generate_excel.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from openpyxl import Workbook  # noqa: E402
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side  # noqa: E402
from openpyxl.worksheet.datavalidation import DataValidation  # noqa: E402

from app.core.config import BASE_DIR, settings  # noqa: E402
from app.services.finance import Schedule, build_schedule  # noqa: E402
from scripts.academic_cases import ACADEMIC_CASES, AcademicCase  # noqa: E402

OUTPUT = BASE_DIR.parent.parent / "docs" / "evidence" / "prestameami-cronogramas.xlsx"

INK = "FF201E1D"
ACCENT = "FFEC3013"
SURFACE = "FFEAE9E9"
HEADING = Font(name="Calibri", bold=True, color="FFFFFFFF", size=11)
LABEL = Font(name="Calibri", bold=True, size=10)
TITLE = Font(name="Calibri", bold=True, size=14, color=INK)
NOTE = Font(italic=True, size=9, color="FF605D5D")
MONEY = '"S/" #,##0.00'
AMOUNT7 = "#,##0.0000000"
RATE9 = "0.000000000"
PERCENT = "0.00%"
THIN = Side(style="thin", color="FFBAB6B6")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)

FIRST_ROW = 18
SIMULATOR_ROWS = settings.max_term_days // settings.payment_frequency_days  # 21 weeks
COLUMNS = ["#", "Fecha", "Gracia", "Saldo inicial", "Interes", "Amortizacion", "Cuota",
           "Saldo final"]
GRACE_LETTER = {"total": "T", "partial": "P", "none": "S"}


def _header(sheet, row: int, labels: list[str]) -> None:
    for index, text in enumerate(labels, start=1):
        cell = sheet.cell(row=row, column=index, value=text)
        cell.font = HEADING
        cell.fill = PatternFill("solid", fgColor=INK)
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = BOX


def _label(sheet, row: int, text: str, value=None, number_format: str | None = None):
    sheet.cell(row=row, column=1, value=text).font = LABEL
    cell = sheet.cell(row=row, column=2, value=value)
    if number_format:
        cell.number_format = number_format
    cell.fill = PatternFill("solid", fgColor=SURFACE)
    cell.border = BOX
    return cell


def _schedule_block(sheet, count: int, grace: list[str], dynamic: bool) -> None:
    """Write one row per period, all formulas.

    Column C holds the grace letter of each period (T / P / S) - the only typed
    value in the block. `dynamic` rows hide themselves past n, so the free
    simulator can keep a fixed number of rows.
    """
    for offset in range(count):
        row = FIRST_ROW + offset
        number = offset + 1
        guard = f'IF(A{row}>$B$7,"",' if dynamic else ""
        close = ")" if dynamic else ""

        def put(column: int, formula: str, *, r: int = row, g: str = guard, c: str = close):
            sheet.cell(row=r, column=column, value=f"={g}{formula}{c}")

        sheet.cell(row=row, column=1, value=number)
        put(2, f"$B$10+A{row}*$B$8")
        sheet.cell(row=row, column=2).number_format = "DD/MM/YYYY"
        grace_cell = sheet.cell(row=row, column=3, value=grace[offset])
        grace_cell.alignment = Alignment(horizontal="center")
        grace_cell.fill = PatternFill("solid", fgColor=SURFACE)

        opening = "ROUND($B$4,7)" if number == 1 else f"H{row - 1}"
        put(4, opening)
        # Interest: balance * i. In the last period it is C - balance, so the
        # installment stays constant and the 7th-decimal residue lands here.
        put(5, f'IF(AND(C{row}="S",A{row}=$B$7),ROUND($B$13-D{row},7),ROUND(D{row}*$B$12,7))')
        put(6, f'IF(C{row}="S",IF(A{row}=$B$7,D{row},ROUND($B$13-E{row},7)),0)')
        put(7, f'IF(C{row}="T",0,IF(C{row}="P",E{row},$B$13))')
        put(8, f'IF(C{row}="T",ROUND(D{row}+E{row},7),ROUND(D{row}-F{row},7))')

        for column in range(1, 9):
            cell = sheet.cell(row=row, column=column)
            cell.border = BOX
            if column >= 4:
                cell.number_format = AMOUNT7


def _inputs(sheet, case: AcademicCase | None, count: int) -> None:
    sheet["A3"] = "DATOS DE ENTRADA"
    sheet["A3"].font = Font(bold=True, color=ACCENT, size=10)

    last = FIRST_ROW + count - 1
    _label(sheet, 4, "Capital (P)", float(case.amount) if case else 200.00, MONEY)
    _label(sheet, 5, "TEA (15 % a 35 %)", float(case.annual_rate) / 100 if case else 0.25, PERCENT)
    _label(sheet, 6, "Plazo (dias)", case.term_days if case else 28)
    _label(sheet, 7, "Numero de periodos (n)", case.installments_count if case else 4)
    _label(sheet, 8, "Frecuencia (dias)", settings.payment_frequency_days)
    _label(sheet, 9, "Base anual (dias)", settings.days_per_year)
    date_cell = _label(
        sheet, 10, "Fecha de inicio", case.start_date if case else ACADEMIC_CASES[0].start_date
    )
    date_cell.number_format = "DD/MM/YYYY"
    _label(
        sheet, 11, "Periodos de gracia",
        f'=COUNTIFS(A{FIRST_ROW}:A{last},"<="&B7,C{FIRST_ROW}:C{last},"<>S")',
    )

    rate = _label(sheet, 12, "Tasa semanal (i)", "=ROUND((1+B5)^(B8/B9)-1,9)", RATE9)
    rate.font = Font(bold=True)
    # Constant installment: on the balance left after the grace, over the regular periods.
    _label(
        sheet, 13, "Cuota constante (C)",
        f"=ROUND(PMT(B12,B7-B11,-INDEX(D{FIRST_ROW}:D{last},B11+1)),7)", AMOUNT7,
    )
    _label(sheet, 14, "Interes total", f"=ROUND(SUM(E{FIRST_ROW}:E{last}),7)", AMOUNT7)
    _label(sheet, 15, "Total a pagar", f"=ROUND(SUM(G{FIRST_ROW}:G{last}),7)", AMOUNT7)

    notes = [
        "i = (1 + TEA)^(7 / 360) - 1                 (9 decimales)",
        "C = PAGO(i; n - gracia; -saldo despues de la gracia)   (7 decimales)",
        "T: interes = saldo * i, cuota 0, el interes se suma al saldo",
        "P: cuota = interes, el saldo no cambia",
        "S: interes = saldo * i, amortizacion = C - interes",
        "Ultimo periodo: amortiza todo el saldo; interes = C - saldo",
    ]
    for offset, text in enumerate(notes):
        sheet.cell(row=4 + offset, column=4, value=text).font = NOTE


def _comparison(sheet, schedule: Schedule, count: int) -> None:
    """System value vs Excel formula vs live difference."""
    start = FIRST_ROW + count + 2
    sheet.cell(row=start, column=1, value="COMPARACION SISTEMA vs EXCEL").font = Font(
        bold=True, color=ACCENT, size=10
    )
    _header(sheet, start + 1, ["Variable", "Sistema", "Excel", "Diferencia", "Resultado"])

    last = FIRST_ROW + count - 1
    rows = [
        ("Tasa semanal (i)", float(schedule.periodic_rate), "=B12", RATE9),
        ("Cuota constante (C)", float(schedule.installment_amount), "=B13", AMOUNT7),
        ("Interes total", float(schedule.total_interest), "=B14", AMOUNT7),
        ("Total a pagar", float(schedule.total_payment), "=B15", AMOUNT7),
        ("Saldo final", 0.0, f"=H{last}", AMOUNT7),
    ]
    for offset, (name, system, formula, number_format) in enumerate(rows):
        row = start + 2 + offset
        sheet.cell(row=row, column=1, value=name).font = LABEL
        sheet.cell(row=row, column=2, value=system).number_format = number_format
        sheet.cell(row=row, column=3, value=formula).number_format = number_format
        sheet.cell(row=row, column=4, value=f"=C{row}-B{row}").number_format = number_format
        sheet.cell(row=row, column=5, value=f'=IF(ROUND(D{row},9)=0,"OK","REVISAR")')
        for column in range(1, 6):
            sheet.cell(row=row, column=column).border = BOX

    sheet.cell(
        row=start + 2 + len(rows) + 1,
        column=1,
        value=(
            "La columna Excel son formulas vivas: cambia un dato de entrada y todo "
            "se recalcula. La columna Sistema es lo que devuelve la API."
        ),
    ).font = NOTE


def _widths(sheet) -> None:
    for column, width in zip("ABCDEFGH", [26, 16, 10, 18, 16, 16, 16, 18], strict=False):
        sheet.column_dimensions[column].width = width


def _engine(case: AcademicCase) -> Schedule:
    return build_schedule(
        amount=case.amount,
        annual_rate=case.annual_rate,
        start_date=case.start_date,
        term_days=case.term_days,
        installments_count=case.installments_count,
        payment_frequency_days=case.payment_frequency_days,
        grace_plan=case.grace_plan,
    )


def _case_sheet(workbook: Workbook, case: AcademicCase) -> None:
    schedule = _engine(case)
    count = len(schedule.rows)
    sheet = workbook.create_sheet(case.key.replace("caso-", "Caso "))
    sheet["A1"] = case.title
    sheet["A1"].font = TITLE
    _inputs(sheet, case, count)
    _header(sheet, FIRST_ROW - 1, COLUMNS)
    _schedule_block(sheet, count, [GRACE_LETTER[r.grace.value] for r in schedule.rows], False)
    _comparison(sheet, schedule, count)
    _widths(sheet)


def _simulator_sheet(workbook: Workbook) -> None:
    sheet = workbook.create_sheet("Simulador libre")
    sheet["A1"] = "Simulador libre — cambia los datos y el plan de gracia (T / P / S)"
    sheet["A1"].font = TITLE
    _inputs(sheet, None, SIMULATOR_ROWS)
    _header(sheet, FIRST_ROW - 1, COLUMNS)
    # Demo: 4 weekly periods, the first one total grace, the second partial.
    plan = ["T", "P"] + ["S"] * (SIMULATOR_ROWS - 2)
    _schedule_block(sheet, SIMULATOR_ROWS, plan, dynamic=True)

    letters = DataValidation(type="list", formula1='"T,P,S"', allow_blank=False)
    letters.error = "Usa T (gracia total), P (gracia parcial) o S (sin gracia)."
    sheet.add_data_validation(letters)
    letters.add(f"C{FIRST_ROW}:C{FIRST_ROW + SIMULATOR_ROWS - 1}")

    sheet.cell(
        row=FIRST_ROW + SIMULATOR_ROWS + 1,
        column=1,
        value=(
            f"Limites: monto maximo S/ {settings.max_credit_amount:.2f}, TEA entre "
            f"{settings.min_annual_rate:.0f} % y {settings.max_annual_rate:.0f} %, plazo maximo "
            f"{settings.max_term_days} dias ({SIMULATOR_ROWS} semanas). La gracia va en los "
            "primeros periodos y debe quedar al menos uno en S."
        ),
    ).font = NOTE
    _widths(sheet)


def _readme_sheet(workbook: Workbook) -> None:
    sheet = workbook.active
    sheet.title = "Instrucciones"
    lines = [
        ("Prestameami.pe — verificacion del cronograma en Excel", TITLE),
        ("", None),
        ("Para que sirve", Font(bold=True, color=ACCENT)),
        ("Comprobar, fuera del sistema, que el cronograma que calcula la aplicacion", None),
        ("es correcto. Ninguna celda tiene numeros pegados a mano: todas son formulas", None),
        ("de Excel, asi que el cronograma se recalcula dentro de Excel.", None),
        ("", None),
        ("Como leerlo", Font(bold=True, color=ACCENT)),
        ("1. Las hojas 'Caso 1', 'Caso 2' y 'Caso 3' son los casos del Anexo C.", None),
        ("2. Abajo de cada cronograma hay una tabla que compara:", None),
        ("      Sistema    = lo que devuelve la API", None),
        ("      Excel      = lo que calcula la formula de esta hoja", None),
        ("      Diferencia = Excel menos Sistema, debe dar 0", None),
        ("3. 'Simulador libre' deja cambiar capital, TEA, periodos y el plan de gracia.", None),
        ("", None),
        ("Reglas", Font(bold=True, color=ACCENT)),
        ("   Cuotas semanales (cada 7 dias), TEA entre 15 % y 35 %, base 360 dias.", None),
        ("   Todos los importes se calculan con 7 decimales.", None),
        ("   i = (1 + TEA) ^ (7 / 360) - 1                         (9 decimales)", None),
        ("   Plan de gracia, por periodo:", None),
        ("      T (total):   no se paga; el interes se suma al saldo", None),
        ("      P (parcial): se paga solo el interes; el saldo no cambia", None),
        ("      S (sin gracia): cuota constante C", None),
        ("   C = PAGO(i; periodos sin gracia; -saldo despues de la gracia)", None),
        ("", None),
        ("Por que todas las cuotas son iguales", Font(bold=True, color=ACCENT)),
        ("Con 7 decimales el residuo de redondeo es menor a una diezmillonesima. En el", None),
        ("ultimo periodo se amortiza todo el saldo y el interes es la cuota menos ese", None),
        ("saldo: la cuota no cambia y el saldo cierra en 0 exacto.", None),
        ("", None),
        ("Nota sobre el idioma de Excel", Font(bold=True, color=ACCENT)),
        ("Las formulas se guardan en ingles (PMT, ROUND, COUNTIFS) y Excel las muestra", None),
        ("en el idioma que tengas instalado (PAGO, REDONDEAR, CONTAR.SI.CONJUNTO).", None),
    ]
    for index, (text, font) in enumerate(lines, start=1):
        cell = sheet.cell(row=index, column=1, value=text)
        if font is not None:
            cell.font = font
    sheet.column_dimensions["A"].width = 95


def main() -> None:
    workbook = Workbook()
    _readme_sheet(workbook)
    for case in ACADEMIC_CASES:
        _case_sheet(workbook, case)
    _simulator_sheet(workbook)

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(OUTPUT)
    print(f"Generado: {OUTPUT}")
    print(f"Hojas: {', '.join(workbook.sheetnames)}")


if __name__ == "__main__":
    main()

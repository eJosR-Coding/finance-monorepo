"""Financial engine tests: TEA conversion, French method, grace plan and late interest.

Test names stay in Spanish on purpose - the pytest output goes straight into
the academic report (Anexo F), so the professor reads them as evidence.
"""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.core.enums import GraceType
from app.core.errors import BusinessRuleError
from app.services import finance
from scripts.academic_cases import ACADEMIC_CASES, AcademicCase

START = date(2026, 9, 12)
T, P = GraceType.total, GraceType.partial
SEVEN = Decimal("0.0000001")


def _schedule(case: AcademicCase) -> finance.Schedule:
    return finance.build_schedule(
        amount=case.amount,
        annual_rate=case.annual_rate,
        start_date=case.start_date,
        term_days=case.term_days,
        installments_count=case.installments_count,
        payment_frequency_days=case.payment_frequency_days,
        grace_plan=case.grace_plan,
    )


def _build(amount="200.00", rate="25.00", n=2, term=None, plan=()):
    return finance.build_schedule(
        amount=Decimal(amount), annual_rate=Decimal(rate), start_date=START,
        term_days=term or n * 7, installments_count=n, payment_frequency_days=7,
        grace_plan=plan,
    )


# ── Casos academicos (Anexo C), calculados a mano con 7 decimales ──────────


@pytest.mark.parametrize("case", ACADEMIC_CASES, ids=lambda c: c.key)
def test_caso_academico_reproduce_los_valores_esperados(case: AcademicCase) -> None:
    schedule = _schedule(case)

    assert schedule.periodic_rate == case.expected_periodic_rate
    assert schedule.periodic_rate_percent == case.expected_periodic_rate_percent
    assert schedule.installment_amount == case.expected_installment
    assert schedule.total_interest == case.expected_total_interest
    assert schedule.total_payment == case.expected_total_payment
    assert schedule.final_balance == case.expected_final_balance
    assert len(schedule.rows) == len(case.expected_rows)

    for row, expected in zip(schedule.rows, case.expected_rows, strict=True):
        assert row.installment_number == expected.installment_number
        assert row.grace == expected.grace
        assert row.opening_balance == expected.opening_balance
        assert row.interest_amount == expected.interest_amount
        assert row.amortization_amount == expected.amortization_amount
        assert row.installment_amount == expected.installment_amount
        assert row.closing_balance == expected.closing_balance


@pytest.mark.parametrize("case", ACADEMIC_CASES, ids=lambda c: c.key)
def test_caso_academico_cuadra_capital_mas_intereses(case: AcademicCase) -> None:
    """Total a pagar == capital + interes total, al septimo decimal."""
    schedule = _schedule(case)
    assert schedule.total_payment == schedule.amount + schedule.total_interest


@pytest.mark.parametrize("case", ACADEMIC_CASES, ids=lambda c: c.key)
def test_caso_academico_amortiza_capital_mas_interes_capitalizado(case: AcademicCase) -> None:
    schedule = _schedule(case)
    capitalized = sum(r.interest_amount for r in schedule.rows if r.grace is T)
    amortized = sum(row.amortization_amount for row in schedule.rows)
    assert amortized == schedule.amount + capitalized


# ── TEA: rango y conversion ────────────────────────────────────────────────


def test_tea_a_tasa_semanal_usa_base_360() -> None:
    """TEA 25 %: (1 + 0.25)^(7/360) - 1 = 0.004348329."""
    assert finance.periodic_rate(Decimal("25.00"), 7) == Decimal("0.004348329")


def test_tasa_semanal_tiene_7_decimales_en_porcentaje() -> None:
    percent = finance.periodic_rate(Decimal("25.00"), 7) * 100
    assert -percent.as_tuple().exponent >= 7


@pytest.mark.parametrize("rate", ["15.00", "20.00", "25.50", "35.00"])
def test_tea_dentro_del_rango_se_acepta(rate: str) -> None:
    assert _build(rate=rate).final_balance == Decimal("0")


@pytest.mark.parametrize("rate", ["0.00", "14.99", "35.01", "40.00", "60.00"])
def test_tea_fuera_del_rango_15_35_es_rechazada(rate: str) -> None:
    with pytest.raises(BusinessRuleError) as exc:
        _build(rate=rate)
    assert exc.value.code == "RATE_OUT_OF_RANGE"
    assert exc.value.details == {"min_annual_rate": "15.00", "max_annual_rate": "35.00"}


def test_tasa_anual_negativa_es_rechazada() -> None:
    with pytest.raises(BusinessRuleError) as exc:
        finance.periodic_rate(Decimal("-1.00"), 7)
    assert exc.value.code == "RATE_NEGATIVE"


def test_el_cronograma_no_expone_tcea_ni_tipo_de_tasa() -> None:
    schedule = _build()
    assert not hasattr(schedule, "tcea")
    assert not hasattr(schedule, "rate_type")


# ── 7 decimales y cuota constante ──────────────────────────────────────────


def test_todos_los_importes_tienen_7_decimales() -> None:
    schedule = _build(amount="150.00", rate="30.00", n=4, plan=(T, P))
    values = [schedule.installment_amount, schedule.total_interest, schedule.total_payment]
    for row in schedule.rows:
        values += [row.opening_balance, row.interest_amount, row.amortization_amount,
                   row.installment_amount, row.closing_balance]
    assert all(value.as_tuple().exponent == -7 for value in values)


@pytest.mark.parametrize("amount", ["1.00", "33.33", "99.99", "140.00", "200.00"])
@pytest.mark.parametrize("n", [1, 2, 3, 7, 21])
@pytest.mark.parametrize("rate", ["15.00", "22.75", "35.00"])
def test_la_cuota_es_constante_y_el_saldo_cierra_en_cero(amount: str, n: int, rate: str) -> None:
    schedule = _build(amount=amount, rate=rate, n=n)
    assert {row.installment_amount for row in schedule.rows} == {schedule.installment_amount}
    assert schedule.final_balance == Decimal("0")
    assert sum(r.amortization_amount for r in schedule.rows) == Decimal(amount)
    assert schedule.total_payment == Decimal(amount) + schedule.total_interest


def test_el_interes_del_ultimo_periodo_absorbe_solo_el_residuo() -> None:
    """Interes final = cuota - saldo; difiere de saldo * i en menos de una millonesima."""
    schedule = _build(amount="199.99", rate="33.33", n=21, term=150)
    last = schedule.rows[-1]
    plain = (last.opening_balance * schedule.periodic_rate).quantize(SEVEN)
    assert abs(last.interest_amount - plain) < Decimal("0.000001")


# ── Plan de gracia por periodos ────────────────────────────────────────────


def test_gracia_total_capitaliza_el_interes_y_no_cobra() -> None:
    schedule = _build(amount="100.00", n=3, plan=(T,))
    grace = schedule.rows[0]
    assert grace.grace is T
    assert grace.installment_amount == grace.amortization_amount == Decimal("0")
    assert grace.closing_balance == grace.opening_balance + grace.interest_amount
    assert schedule.financed_principal == grace.closing_balance


def test_gracia_parcial_cobra_solo_el_interes() -> None:
    schedule = _build(amount="100.00", n=3, plan=(P,))
    grace = schedule.rows[0]
    assert grace.grace is P
    assert grace.installment_amount == grace.interest_amount > 0
    assert grace.amortization_amount == Decimal("0")
    assert grace.closing_balance == grace.opening_balance == Decimal("100.0000000")


def test_despues_de_la_gracia_la_cuota_es_constante() -> None:
    schedule = _build(amount="200.00", rate="35.00", n=8, plan=(T, T, P))
    regular = [r for r in schedule.rows if r.grace is GraceType.none]
    assert len(regular) == 5
    assert {r.installment_amount for r in regular} == {schedule.installment_amount}
    # The constant installment is the French one on the balance left by the grace.
    expected = finance.french_installment(
        schedule.financed_principal, schedule.periodic_rate, 5
    ).quantize(SEVEN)
    assert schedule.installment_amount == expected
    assert schedule.final_balance == Decimal("0")


def test_el_plan_de_gracia_debe_dejar_al_menos_una_cuota() -> None:
    with pytest.raises(BusinessRuleError) as exc:
        _build(n=2, plan=(T, P))
    assert exc.value.code == "GRACE_TOO_LONG"


def test_el_plan_de_gracia_solo_acepta_total_o_parcial() -> None:
    with pytest.raises(BusinessRuleError) as exc:
        _build(n=3, plan=(T, GraceType.none))
    assert exc.value.code == "GRACE_INVALID"


def test_los_periodos_de_gracia_tambien_son_semanales() -> None:
    schedule = _build(n=4, plan=(T, P))
    assert [r.due_date for r in schedule.rows] == [
        START + timedelta(days=7 * k) for k in range(1, 5)
    ]


# ── Limites del producto ───────────────────────────────────────────────────


def test_monto_mayor_al_maximo_es_rechazado() -> None:
    with pytest.raises(BusinessRuleError) as exc:
        _build(amount="200.01")
    assert exc.value.code == "AMOUNT_ABOVE_MAX"
    assert "200.00" in exc.value.message


def test_monto_cero_o_negativo_es_rechazado() -> None:
    with pytest.raises(BusinessRuleError) as exc:
        _build(amount="0.00")
    assert exc.value.code == "AMOUNT_NOT_POSITIVE"


def test_plazo_mayor_al_maximo_es_rechazado() -> None:
    with pytest.raises(BusinessRuleError) as exc:
        _build(n=2, term=151)
    assert exc.value.code == "TERM_ABOVE_MAX"
    assert "150" in exc.value.message


def test_el_cronograma_no_puede_pasarse_del_plazo_pactado() -> None:
    """3 cuotas semanales = 21 dias, pero el plazo es 14."""
    with pytest.raises(BusinessRuleError) as exc:
        _build(n=3, term=14)
    assert exc.value.code == "SCHEDULE_EXCEEDS_TERM"


def test_numero_de_cuotas_invalido_es_rechazado() -> None:
    with pytest.raises(BusinessRuleError) as exc:
        _build(n=0, term=14)
    assert exc.value.code == "INSTALLMENTS_INVALID"


def test_las_fechas_de_vencimiento_son_semanales() -> None:
    schedule = _build(n=2)
    assert [row.due_date for row in schedule.rows] == [date(2026, 9, 19), date(2026, 9, 26)]


# ── Interes moratorio: TEA 60 % ────────────────────────────────────────────


def test_sin_dias_de_atraso_no_hay_mora() -> None:
    assert finance.late_interest(Decimal("70.69"), 0) == Decimal("0")
    assert finance.late_interest(Decimal("70.69"), -3) == Decimal("0")


def test_la_mora_crece_con_los_dias_de_atraso() -> None:
    uno = finance.late_interest(Decimal("100.00"), 1)
    cinco = finance.late_interest(Decimal("100.00"), 5)
    assert Decimal("0") < uno < cinco


def test_mora_de_un_anio_equivale_a_la_tea_moratoria_de_60() -> None:
    """360 dias de atraso sobre S/ 100.00 a TEA moratoria 60 % = S/ 60.0000000."""
    assert finance.late_interest(Decimal("100.00"), 360) == Decimal("60.0000000")


def test_mora_de_7_dias_con_7_decimales() -> None:
    """100 * [(1.60)^(7/360) - 1] calculado a mano."""
    factor = Decimal("1.6") ** (Decimal(7) / Decimal(360)) - 1
    expected = (Decimal("100") * factor).quantize(SEVEN)
    assert finance.late_interest(Decimal("100.00"), 7) == expected

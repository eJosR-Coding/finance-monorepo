"""Academic test cases (Anexo C and Anexo F).

Single source of truth: the tests assert the engine reproduces these numbers and
the docs generator builds its tables from here. Change a value once, it changes
everywhere - no duplicated tables drifting apart.

The `expected_*` values were worked out by hand, outside the engine, with the
formulas of the informe and every amount at 7 decimals:

    i = (1 + TEA)^(7/360) - 1                     (weekly rate, 9 dp = 7 dp in %)
    C = P * [ i (1+i)^n ] / [ (1+i)^n - 1 ]       (constant French installment)
    I_t = S_(t-1) * i,  A_t = C - I_t,  S_t = S_(t-1) - A_t

Grace plan: a total period (T) capitalizes its interest and pays nothing; a
partial period (P) pays only the interest. The constant installment is computed
on the balance left after the grace, over the regular periods that remain. The
last period amortizes the whole balance; its interest is C - balance, which
absorbs the 7th-decimal residue so the installment stays constant.
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from app.core.enums import GraceType

D = Decimal
T, P, S = GraceType.total, GraceType.partial, GraceType.none


@dataclass(frozen=True)
class ExpectedRow:
    installment_number: int
    grace: GraceType
    opening_balance: Decimal
    interest_amount: Decimal
    amortization_amount: Decimal
    installment_amount: Decimal
    closing_balance: Decimal


@dataclass(frozen=True)
class AcademicCase:
    key: str
    title: str
    amount: Decimal
    annual_rate: Decimal
    start_date: date
    term_days: int
    installments_count: int
    payment_frequency_days: int

    expected_periodic_rate: Decimal
    expected_periodic_rate_percent: Decimal
    expected_installment: Decimal
    expected_total_interest: Decimal
    expected_total_payment: Decimal
    expected_final_balance: Decimal
    expected_rows: tuple[ExpectedRow, ...]
    grace_plan: tuple[GraceType, ...] = field(default=())


CASE_1 = AcademicCase(
    key="caso-1",
    title="Caso 1 — S/ 200.00, TEA 35 %, 14 dias, 2 cuotas semanales",
    amount=D("200.00"),
    annual_rate=D("35.00"),
    start_date=date(2026, 9, 12),
    term_days=14,
    installments_count=2,
    payment_frequency_days=7,
    expected_periodic_rate=D("0.005852426"),
    expected_periodic_rate_percent=D("0.5852426"),
    expected_installment=D("100.8787177"),
    expected_total_interest=D("1.7574354"),
    expected_total_payment=D("201.7574354"),
    expected_final_balance=D("0.0000000"),
    expected_rows=(
        ExpectedRow(1, S, D("200.0000000"), D("1.1704852"), D("99.7082325"),
                    D("100.8787177"), D("100.2917675")),
        ExpectedRow(2, S, D("100.2917675"), D("0.5869502"), D("100.2917675"),
                    D("100.8787177"), D("0.0000000")),
    ),
)

CASE_2 = AcademicCase(
    key="caso-2",
    title="Caso 2 — S/ 120.00, TEA 20 %, 14 dias, 2 cuotas semanales",
    amount=D("120.00"),
    annual_rate=D("20.00"),
    start_date=date(2026, 9, 12),
    term_days=14,
    installments_count=2,
    payment_frequency_days=7,
    expected_periodic_rate=D("0.003551433"),
    expected_periodic_rate_percent=D("0.3551433"),
    expected_installment=D("60.3198178"),
    expected_total_interest=D("0.6396356"),
    expected_total_payment=D("120.6396356"),
    expected_final_balance=D("0.0000000"),
    expected_rows=(
        ExpectedRow(1, S, D("120.0000000"), D("0.4261720"), D("59.8936458"),
                    D("60.3198178"), D("60.1063542")),
        ExpectedRow(2, S, D("60.1063542"), D("0.2134636"), D("60.1063542"),
                    D("60.3198178"), D("0.0000000")),
    ),
)

CASE_3 = AcademicCase(
    key="caso-3",
    title="Caso 3 — S/ 150.00, TEA 30 %, 28 dias, 4 periodos: gracia total, parcial y 2 cuotas",
    amount=D("150.00"),
    annual_rate=D("30.00"),
    start_date=date(2026, 9, 12),
    term_days=28,
    installments_count=4,
    payment_frequency_days=7,
    grace_plan=(T, P),
    expected_periodic_rate=D("0.005114562"),
    expected_periodic_rate_percent=D("0.5114562"),
    expected_installment=D("75.9624150"),
    expected_total_interest=D("2.6959381"),
    expected_total_payment=D("152.6959381"),
    expected_final_balance=D("0.0000000"),
    expected_rows=(
        # Total grace: nothing paid, the interest joins the balance.
        ExpectedRow(1, T, D("150.0000000"), D("0.7671843"), D("0.0000000"),
                    D("0.0000000"), D("150.7671843")),
        # Partial grace: only the interest is paid.
        ExpectedRow(2, P, D("150.7671843"), D("0.7711081"), D("0.0000000"),
                    D("0.7711081"), D("150.7671843")),
        ExpectedRow(3, S, D("150.7671843"), D("0.7711081"), D("75.1913069"),
                    D("75.9624150"), D("75.5758774")),
        ExpectedRow(4, S, D("75.5758774"), D("0.3865376"), D("75.5758774"),
                    D("75.9624150"), D("0.0000000")),
    ),
)

ACADEMIC_CASES: tuple[AcademicCase, ...] = (CASE_1, CASE_2, CASE_3)

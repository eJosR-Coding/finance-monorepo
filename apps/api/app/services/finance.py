"""Financial engine: TEA conversion, French method with a grace plan, late interest.

Pure module: knows nothing about the database or FastAPI. Numbers and dates in,
a schedule out. This is the ONLY place in the project where financial formulas
are computed - the frontend never re-derives them.

Conventions:
  * 360-day financial year; installments every `payment_frequency_days` days.
  * Only effective annual rates (TEA), between the configured minimum and maximum.
  * Every amount is calculated and stored with 7 decimals. Rates are kept as a
    decimal fraction with 9 decimals (== 7 decimals as a percentage). Two
    decimals are only for showing and for collecting money (cents).
  * The French installment is constant: every non-grace period pays exactly the
    same amount. The last period's interest absorbs the 7th-decimal residue so
    the balance closes at exactly 0.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, getcontext

from app.core.config import settings
from app.core.enums import GraceType
from app.core.errors import BusinessRuleError
from app.core.money import (
    ZERO_AMOUNT,
    amount7,
    decimal_places,
    money,
    percent_to_decimal,
    rate,
    rate_percent,
)

# Headroom for the fractional powers; every rounding step is explicit anyway.
getcontext().prec = 28

ONE = Decimal(1)


# ══════════════════════════════════════════════════════════════════════════
# Rates
# ══════════════════════════════════════════════════════════════════════════


def periodic_rate(annual_rate_percent: Decimal, days: int) -> Decimal:
    """Effective rate for a `days`-long period, derived from the TEA.

        i_d = (1 + TEA)^(d/360) - 1

    `annual_rate_percent` arrives as a percentage (25.00 == 25 %).
    """
    if days <= 0:
        raise BusinessRuleError(
            "FREQUENCY_INVALID", "La frecuencia de pago debe ser de al menos 1 dia."
        )
    if annual_rate_percent < 0:
        raise BusinessRuleError("RATE_NEGATIVE", "La TEA no puede ser negativa.")

    annual = percent_to_decimal(annual_rate_percent)
    if annual == 0:
        return rate(0)
    factor = Decimal(days) / Decimal(settings.days_per_year)
    return rate((ONE + annual) ** factor - ONE)


def validate_rate(annual_rate_percent: Decimal) -> None:
    """The agreed TEA must sit inside the product range and under the legal cap."""
    low, high = settings.min_annual_rate, settings.max_annual_rate
    if annual_rate_percent < low or annual_rate_percent > high:
        raise BusinessRuleError(
            "RATE_OUT_OF_RANGE",
            f"La TEA debe estar entre {low:.2f} % y {high:.2f} %.",
            min_annual_rate=f"{low:.2f}",
            max_annual_rate=f"{high:.2f}",
        )
    # RN-08: never above the BCRP maximum in force (Ley 29571, art. 94).
    cap = settings.max_legal_annual_rate
    if annual_rate_percent > cap:
        raise BusinessRuleError(
            "RATE_ABOVE_LEGAL_MAX",
            f"La TEA de {annual_rate_percent:.2f} % supera la tasa maxima legal vigente "
            f"del BCRP ({cap:.2f} % anual).",
            annual_rate=f"{annual_rate_percent:.2f}",
            max_legal_annual_rate=str(cap),
        )


def late_interest(overdue_amount: Decimal, days_late: int) -> Decimal:
    """Late interest (mora) on the overdue amount, 7 decimals.

    Applies the moratory TEA prorated over the days late on a 360-day year:

        mora = overdue * [ (1 + TEA_mora)^(days/360) - 1 ]
    """
    if days_late <= 0 or overdue_amount <= 0:
        return ZERO_AMOUNT
    exponent = Decimal(days_late) / Decimal(settings.days_per_year)
    factor = (ONE + settings.late_annual_rate) ** exponent - ONE
    return amount7(overdue_amount * factor)


# ══════════════════════════════════════════════════════════════════════════
# Schedule (French method + grace plan)
# ══════════════════════════════════════════════════════════════════════════


@dataclass(frozen=True)
class ScheduleRow:
    installment_number: int
    due_date: date
    grace: GraceType  # total (T), partial (P) or none (S)
    opening_balance: Decimal
    interest_amount: Decimal
    amortization_amount: Decimal
    installment_amount: Decimal
    closing_balance: Decimal


@dataclass(frozen=True)
class Schedule:
    amount: Decimal  # requested principal
    financed_principal: Decimal  # balance the French block is built on (after grace)
    annual_rate: Decimal  # TEA in %, exactly as the user typed it
    periodic_rate: Decimal  # decimal fraction, 9 dp
    periodic_rate_percent: Decimal  # same value as %, 7 dp
    grace_periods: int
    installment_amount: Decimal  # constant French installment, 7 dp
    total_interest: Decimal
    total_payment: Decimal
    rows: tuple[ScheduleRow, ...]

    @property
    def final_balance(self) -> Decimal:
        return self.rows[-1].closing_balance if self.rows else ZERO_AMOUNT


def french_installment(principal: Decimal, periodic: Decimal, periods: int) -> Decimal:
    """Constant French installment, unrounded.

        C = P * [ i (1+i)^n ] / [ (1+i)^n - 1 ]

    With i = 0 it degenerates into C = P / n.
    """
    if periods <= 0:
        raise BusinessRuleError(
            "INSTALLMENTS_INVALID", "El numero de cuotas debe ser de al menos 1."
        )
    if periodic == 0:
        return principal / Decimal(periods)
    growth = (ONE + periodic) ** periods
    return principal * (periodic * growth) / (growth - ONE)


def build_schedule(
    *,
    amount: Decimal,
    annual_rate: Decimal,
    start_date: date,
    term_days: int,
    installments_count: int,
    payment_frequency_days: int,
    grace_plan: Sequence[GraceType] = (),
) -> Schedule:
    """Build a credit's full schedule, one row per period.

    `installments_count` is the total number of periods, grace included.
    `grace_plan` marks the first periods, in order:
      * total   (T) - nothing is paid; the period's interest capitalizes.
      * partial (P) - only the period's interest is paid; the balance stays.
    Every period after the plan is a regular (S) one: the French installment is
    computed once, on the balance left by the grace, over the periods that
    remain - and stays constant until the end.
    """
    plan = tuple(grace_plan)
    validate_terms(
        amount=amount,
        term_days=term_days,
        installments_count=installments_count,
        payment_frequency_days=payment_frequency_days,
        annual_rate=annual_rate,
        grace_plan=plan,
    )
    validate_rate(annual_rate)

    periodic = periodic_rate(annual_rate, payment_frequency_days)
    rows: list[ScheduleRow] = []
    balance = amount7(amount)
    installment = ZERO_AMOUNT
    financed = balance
    regular_periods = installments_count - len(plan)

    for number in range(1, installments_count + 1):
        due_date = start_date + timedelta(days=payment_frequency_days * number)
        grace = plan[number - 1] if number <= len(plan) else GraceType.none
        interest = amount7(balance * periodic)

        if grace is GraceType.total:
            # Nothing is paid: the interest joins the balance.
            closing = amount7(balance + interest)
            rows.append(ScheduleRow(number, due_date, grace, balance, interest,
                                    ZERO_AMOUNT, ZERO_AMOUNT, closing))
            balance = closing
            continue
        if grace is GraceType.partial:
            # Only the interest is paid: the balance does not move.
            rows.append(ScheduleRow(number, due_date, grace, balance, interest,
                                    ZERO_AMOUNT, interest, balance))
            continue

        if installment == ZERO_AMOUNT:
            # First regular period: the constant installment is fixed here,
            # on whatever the grace left, over the periods that remain.
            financed = balance
            installment = amount7(french_installment(balance, periodic, regular_periods))

        if number == installments_count:
            # Last period: amortize the whole balance. The constant installment is
            # kept; the 7th-decimal residue goes to this period's interest.
            amortization = balance
            interest = amount7(installment - amortization)
        else:
            amortization = amount7(installment - interest)
            if amortization <= 0:
                raise BusinessRuleError(
                    "INSTALLMENT_BELOW_INTEREST",
                    "La cuota calculada no alcanza a cubrir el interes del periodo. "
                    "Revisa la tasa o el numero de cuotas.",
                )
        closing = amount7(balance - amortization)
        rows.append(ScheduleRow(number, due_date, grace, balance, interest,
                                amortization, installment, closing))
        balance = closing

    total_interest = amount7(sum((row.interest_amount for row in rows), ZERO_AMOUNT))
    total_payment = amount7(sum((row.installment_amount for row in rows), ZERO_AMOUNT))

    return Schedule(
        amount=money(amount),
        financed_principal=financed,
        annual_rate=Decimal(annual_rate).quantize(Decimal("0.01")),
        periodic_rate=periodic,
        periodic_rate_percent=rate_percent(periodic),
        grace_periods=len(plan),
        installment_amount=installment,
        total_interest=total_interest,
        total_payment=total_payment,
        rows=tuple(rows),
    )


# ══════════════════════════════════════════════════════════════════════════
# Term validation
# ══════════════════════════════════════════════════════════════════════════


def validate_terms(
    *,
    amount: Decimal,
    term_days: int,
    installments_count: int,
    payment_frequency_days: int,
    annual_rate: Decimal,
    grace_plan: Sequence[GraceType] = (),
) -> None:
    """Enforce the product limits. Raises BusinessRuleError with a ready message."""
    symbol = settings.currency_symbol

    if amount <= 0:
        raise BusinessRuleError("AMOUNT_NOT_POSITIVE", "El monto debe ser mayor a 0.")
    if decimal_places(amount) > 2:
        raise BusinessRuleError(
            "AMOUNT_DECIMALS", "El monto admite como maximo 2 decimales (centimos)."
        )
    if decimal_places(annual_rate) > 2:
        raise BusinessRuleError("RATE_DECIMALS", "La TEA admite como maximo 2 decimales.")
    if amount > settings.max_credit_amount:
        raise BusinessRuleError(
            "AMOUNT_ABOVE_MAX",
            f"El monto maximo permitido es {symbol} {settings.max_credit_amount:.2f}.",
            max_amount=str(settings.max_credit_amount),
        )
    if term_days < settings.min_term_days:
        raise BusinessRuleError(
            "TERM_TOO_SHORT", f"El plazo minimo permitido es {settings.min_term_days} dia."
        )
    if term_days > settings.max_term_days:
        raise BusinessRuleError(
            "TERM_ABOVE_MAX",
            f"El plazo maximo permitido es {settings.max_term_days} dias.",
            max_term_days=settings.max_term_days,
        )
    if installments_count < 1:
        raise BusinessRuleError(
            "INSTALLMENTS_INVALID", "El numero de cuotas debe ser de al menos 1."
        )
    if payment_frequency_days < 1:
        raise BusinessRuleError(
            "FREQUENCY_INVALID", "La frecuencia de pago debe ser de al menos 1 dia."
        )
    if annual_rate < 0:
        raise BusinessRuleError("RATE_NEGATIVE", "La TEA no puede ser negativa.")
    if any(g not in (GraceType.total, GraceType.partial) for g in grace_plan):
        raise BusinessRuleError(
            "GRACE_INVALID", "Cada periodo de gracia debe ser total o parcial."
        )
    if len(grace_plan) >= installments_count:
        raise BusinessRuleError(
            "GRACE_TOO_LONG",
            "El plan de gracia debe dejar al menos 1 cuota normal para amortizar el capital.",
            max_grace_periods=installments_count - 1,
        )

    last_day = installments_count * payment_frequency_days
    if last_day > term_days:
        raise BusinessRuleError(
            "SCHEDULE_EXCEEDS_TERM",
            f"El cronograma termina en {last_day} dias y el plazo pactado es de "
            f"{term_days} dias. Ajusta el numero de cuotas.",
            last_day=last_day,
            term_days=term_days,
        )

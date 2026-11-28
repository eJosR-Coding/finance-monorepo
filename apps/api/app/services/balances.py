"""Balances derived from installments and credits.

There is deliberately no "paid" column in the ERD: how much an installment has
received is deduced by summing its payments. These helpers are the single place
that math happens, so nobody reinvents it slightly differently elsewhere.

Amounts are carried with 7 decimals. Money, though, changes hands in cents: an
installment counts as settled once what is still owed rounds to S/ 0.00.
"""

from decimal import Decimal

from app.core.money import ZERO_AMOUNT, ZERO_MONEY, amount7, money
from app.models import Credit, Installment


def interest_paid(installment: Installment) -> Decimal:
    """Compensatory interest already collected on this installment."""
    return amount7(
        sum((p.compensatory_interest_amount for p in installment.payments), ZERO_AMOUNT)
    )


def principal_paid(installment: Installment) -> Decimal:
    """Principal already amortized on this installment."""
    return amount7(sum((p.principal_amount for p in installment.payments), ZERO_AMOUNT))


def late_interest_paid(installment: Installment) -> Decimal:
    """Late interest already collected on this installment."""
    return amount7(sum((p.late_interest_amount for p in installment.payments), ZERO_AMOUNT))


def paid_amount(installment: Installment) -> Decimal:
    """What was applied to the installment itself (late fees are a separate charge)."""
    return amount7(interest_paid(installment) + principal_paid(installment))


def outstanding_amount(installment: Installment) -> Decimal:
    """What is still owed on this installment, 7 decimals (0 once settled)."""
    remaining = amount7(installment.installment_amount - paid_amount(installment))
    if money(remaining) <= ZERO_MONEY:
        return ZERO_AMOUNT
    return remaining


def interest_pending(installment: Installment) -> Decimal:
    return max(amount7(installment.interest_amount - interest_paid(installment)), ZERO_AMOUNT)


def principal_pending(installment: Installment) -> Decimal:
    return max(
        amount7(installment.amortization_amount - principal_paid(installment)), ZERO_AMOUNT
    )


def is_settled(installment: Installment) -> bool:
    """Settled when what's left rounds to 0.00 - money moves in cents.

    A total-grace period (installment of 0) is settled from the start: nothing
    is collected on it, its interest went into the balance.
    """
    return outstanding_amount(installment) == ZERO_AMOUNT


def credit_outstanding(credit: Credit) -> Decimal:
    """Credit outstanding: what the unsettled installments still owe.

    Late interest stays out of it: it's an extra charge, it neither shrinks nor
    grows the agreed schedule balance.
    """
    return amount7(sum((outstanding_amount(i) for i in credit.installments), ZERO_AMOUNT))

"""Delinquency: flags overdue installments/credits and blocks or frees clients.

Runs on reads (dashboard, lists, detail) and before granting a credit, so the
state the user sees always matches today's date. For a local academic app this
is simpler and lowkey more honest than a cron job.
"""

from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core import clock
from app.core.enums import ClientCreditStatus, CreditStatus, InstallmentStatus
from app.core.money import ZERO_AMOUNT, amount7, money
from app.models import Client, Credit, Installment
from app.services import balances, finance


def days_late(installment: Installment, today: date) -> int:
    """Days late for an installment. 0 if it's current or already settled."""
    if balances.is_settled(installment):
        return 0
    return max((today - installment.due_date).days, 0)


def late_interest_due(installment: Installment, on: date) -> Decimal:
    """Late interest (mora) still owed on an installment at date `on`.

    Accrued on the unpaid installment amount for the days late, net of the mora
    already collected. This is the single source for the payment allocation and
    for every screen that shows mora.
    """
    outstanding = balances.outstanding_amount(installment)
    accrued = finance.late_interest(outstanding, days_late(installment, on))
    already_charged = balances.late_interest_paid(installment)
    return max(amount7(accrued - already_charged), ZERO_AMOUNT)


def payable(installment: Installment, on: date) -> Decimal:
    """What to collect today to clear the installment, in cents: owed + mora."""
    return money(balances.outstanding_amount(installment) + late_interest_due(installment, on))


def credit_late_interest_due(credit: Credit, on: date) -> Decimal:
    return amount7(sum((late_interest_due(i, on) for i in credit.installments), ZERO_AMOUNT))


def credit_days_late(credit: Credit, on: date) -> int:
    """Days late of the oldest unpaid installment (0 when the credit is current)."""
    return max((days_late(i, on) for i in credit.installments), default=0)


def sync(session: Session, today: date | None = None) -> None:
    """Recompute installment, credit and client states. Does not commit."""
    today = today or clock.today()

    # populate_existing is the important bit: without it, objects already sitting
    # in the identity map keep their stale collections and a client that just went
    # overdue would never get flagged.
    credits = list(
        session.scalars(
            select(Credit)
            .options(selectinload(Credit.installments).selectinload(Installment.payments))
            .execution_options(populate_existing=True)
        )
    )

    for credit in credits:
        has_overdue = False
        all_settled = True

        for installment in credit.installments:
            if balances.is_settled(installment):
                installment.status = InstallmentStatus.paid
                continue
            all_settled = False
            if installment.due_date < today:
                installment.status = InstallmentStatus.overdue
                has_overdue = True
            else:
                installment.status = InstallmentStatus.pending

        credit.outstanding_balance = balances.credit_outstanding(credit)
        if all_settled:
            credit.status = CreditStatus.paid
            credit.outstanding_balance = ZERO_AMOUNT
        elif has_overdue:
            credit.status = CreditStatus.overdue
        else:
            credit.status = CreditStatus.active

    # Flush before the next query: it re-reads Credit rows through
    # selectinload(Client.credits), and populate_existing would otherwise
    # overwrite the statuses we just set with the stale DB values.
    session.flush()

    # A client stays blocked while at least one credit is overdue.
    clients = list(
        session.scalars(
            select(Client)
            .options(selectinload(Client.credits))
            .execution_options(populate_existing=True)
        )
    )
    for client in clients:
        blocked = any(credit.status == CreditStatus.overdue for credit in client.credits)
        client.credit_status = (
            ClientCreditStatus.blocked if blocked else ClientCreditStatus.enabled
        )


def has_overdue_debt(client: Client) -> bool:
    return any(credit.status == CreditStatus.overdue for credit in client.credits)

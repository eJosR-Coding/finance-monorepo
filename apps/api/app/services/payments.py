"""Payment use cases: preview an allocation and actually record it.

The waterfall is fixed by the assignment and non-negotiable:
    1. late interest (mora)
    2. compensatory interest
    3. principal
"""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core import clock
from app.core.config import settings
from app.core.enums import PaymentMethod
from app.core.errors import BusinessRuleError, ConflictError, NotFoundError
from app.core.money import ZERO_AMOUNT, ZERO_MONEY, amount7, decimal_places, money
from app.models import Credit, Installment, Payment
from app.repositories import credits as credits_repo
from app.repositories import payments as payments_repo
from app.schemas.payment import (
    PaymentAllocation,
    PaymentCreate,
    PaymentListItem,
    PaymentPreview,
    PaymentRead,
    PaymentResult,
)
from app.services import balances, delinquency


@dataclass
class _Slice:
    """One installment's share of the money received."""

    installment: Installment
    late_interest: Decimal
    interest: Decimal
    principal: Decimal

    @property
    def total(self) -> Decimal:
        return amount7(self.late_interest + self.interest + self.principal)


def _validate_input(credit: Credit, amount: Decimal, payment_date: date, today: date) -> None:
    """Same checks for the preview and the real thing."""
    if amount <= ZERO_MONEY:
        raise BusinessRuleError("PAYMENT_NOT_POSITIVE", "El monto del pago debe ser mayor a 0.")
    if decimal_places(amount) > 2:
        raise BusinessRuleError(
            "AMOUNT_DECIMALS", "El monto admite como maximo 2 decimales (centimos)."
        )
    if payment_date > today:
        raise BusinessRuleError(
            "PAYMENT_DATE_IN_FUTURE",
            "La fecha del pago no puede ser posterior a hoy.",
            today=today.isoformat(),
        )
    if payment_date < credit.start_date:
        raise BusinessRuleError(
            "PAYMENT_BEFORE_CREDIT",
            "La fecha del pago no puede ser anterior a la fecha del credito.",
        )


def _late_interest_due(installment: Installment, payment_date: date) -> Decimal:
    """Late interest still owed on an installment, net of what was already charged."""
    return delinquency.late_interest_due(installment, payment_date)


def _recent_duplicate(
    credit: Credit,
    payload: PaymentCreate,
    amount: Decimal,
    when: date,
    target: Installment,
):
    """Find a payment batch identical to this one inside the resubmit window.

    A single register() can write several Payment rows (money cascading into
    later installments), so we compare the SUM of the rows written recently with
    the same date and method against the amount being requested now.

    When the caller names the installment (the UI always does), we also compare
    it. Collecting installment 1 and then installment 2 back to back, same
    amount, same method, is a perfectly normal afternoon in a bodega and used to
    trip the guard; a genuine resubmit aims at the very same installment.

    When no target is named we stay conservative and flag on amount + date +
    method alone, because there is nothing left to tell the two apart.

    Either way it's a heuristic, not a cryptographic idempotency key. That's
    what `allow_duplicate` is for: the caller can insist, and nothing is
    silently lost.
    """
    cutoff = clock.now() - timedelta(seconds=settings.duplicate_window_seconds)
    recent = [
        payment
        for payment in credit.payments
        if payment.created_at >= cutoff
        and payment.payment_date == when
        and payment.payment_method == (payload.payment_method or PaymentMethod.cash)
    ]
    if not recent:
        return None
    if money(sum((p.amount_received for p in recent), ZERO_MONEY)) != amount:
        return None
    if payload.installment_id is not None:
        # The earliest row of that batch is where the previous payment started.
        started_at = min(recent, key=lambda p: p.id)
        if started_at.installment_id != target.id:
            return None
    return max(recent, key=lambda p: p.id)


def _targets(credit: Credit, installment_id: int | None) -> list[Installment]:
    """Unsettled installments to collect against, oldest first.

    `installment_id` just picks where to start; anything before it is skipped
    (the UI defaults to the oldest pending one anyway).
    """
    pending = sorted(
        (i for i in credit.installments if not balances.is_settled(i)),
        key=lambda i: i.installment_number,
    )
    if installment_id is None:
        return pending
    start = next((i for i in pending if i.id == installment_id), None)
    if start is None:
        raise NotFoundError(
            "INSTALLMENT_NOT_FOUND", "La cuota indicada no existe o ya esta pagada."
        )
    return [i for i in pending if i.installment_number >= start.installment_number]


def _allocate(
    credit: Credit, amount: Decimal, payment_date: date, installment_id: int | None
) -> tuple[list[_Slice], Decimal]:
    """Split `amount` (cents) across installments. Returns the slices and what's left.

    Each installment takes at most what it costs to clear it today, rounded to
    cents (`delinquency.payable`). Inside it, the fixed order applies: mora,
    compensatory interest, principal - all with 7 decimals. When the installment
    is paid in full, the rounding difference of a fraction of a cent goes to
    principal, so every slice adds up exactly to the cents received.
    """
    remaining = money(amount)
    slices: list[_Slice] = []

    for installment in _targets(credit, installment_id):
        if remaining <= ZERO_MONEY:
            break

        payable = delinquency.payable(installment, payment_date)
        portion = min(remaining, payable)
        remaining = money(remaining - portion)

        rest = amount7(portion)
        pay_late = min(rest, _late_interest_due(installment, payment_date))
        rest = amount7(rest - pay_late)
        pay_interest = min(rest, balances.interest_pending(installment))
        rest = amount7(rest - pay_interest)
        pay_principal = min(rest, balances.principal_pending(installment))
        rest = amount7(rest - pay_principal)
        if portion == payable and rest > ZERO_AMOUNT:
            pay_principal = amount7(pay_principal + rest)  # sub-cent rounding

        current = _Slice(installment, pay_late, pay_interest, pay_principal)
        if current.total == ZERO_AMOUNT:
            # Nothing left to apply here; move on instead of writing a no-op row.
            continue
        slices.append(current)

    return slices, remaining


def _balance_after(credit: Credit, slices: list[_Slice]) -> Decimal:
    """Credit balance once the slices are applied, settling each installment in cents."""
    applied = {s.installment.id: s.interest + s.principal for s in slices}
    remaining = ZERO_AMOUNT
    for installment in credit.installments:
        left = amount7(balances.outstanding_amount(installment) - applied.get(installment.id, 0))
        if money(left) > ZERO_MONEY:
            remaining = amount7(remaining + left)
    return remaining


def _outcome(target_due: Decimal, applied: Decimal, unapplied: Decimal) -> str:
    if unapplied > ZERO_MONEY:
        return "surplus"
    if applied >= target_due:
        return "exact"
    return "partial"


def preview(
    session: Session, credit_id: int, payload: PaymentCreate, today: date | None = None
) -> PaymentPreview:
    """Dry run: show the split without writing anything."""
    today = today or clock.today()
    delinquency.sync(session, today)
    session.commit()

    credit = credits_repo.get(session, credit_id)
    if credit is None:
        raise NotFoundError("CREDIT_NOT_FOUND", "El credito indicado no existe.")

    payment_date = payload.payment_date or today
    _validate_input(credit, payload.amount_received, payment_date, today)
    targets = _targets(credit, payload.installment_id)
    if not targets:
        raise ConflictError("CREDIT_ALREADY_PAID", "Este credito ya esta cancelado.")

    first = targets[0]
    target_due = delinquency.payable(first, payment_date)

    slices, unapplied = _allocate(
        credit, payload.amount_received, payment_date, payload.installment_id
    )
    applied = money(sum((s.total for s in slices), ZERO_AMOUNT))
    principal_applied = amount7(sum((s.principal for s in slices), ZERO_AMOUNT))
    interest_applied = amount7(sum((s.interest for s in slices), ZERO_AMOUNT))
    late_applied = amount7(sum((s.late_interest for s in slices), ZERO_AMOUNT))

    return PaymentPreview(
        amount_received=money(payload.amount_received),
        due_amount=target_due,
        late_interest_amount=late_applied,
        compensatory_interest_amount=interest_applied,
        principal_amount=principal_applied,
        total_applied=applied,
        remaining_balance=_balance_after(credit, slices),
        unapplied_amount=unapplied,
        outcome=_outcome(target_due, applied, unapplied),
        days_late=delinquency.days_late(first, payment_date),
        allocations=[_to_allocation(s) for s in slices],
    )


def _to_allocation(current: _Slice) -> PaymentAllocation:
    return PaymentAllocation(
        installment_id=current.installment.id,
        installment_number=current.installment.installment_number,
        late_interest_amount=current.late_interest,
        compensatory_interest_amount=current.interest,
        principal_amount=current.principal,
        total_applied=current.total,
        installment_status=current.installment.status,
    )


def register(
    session: Session, credit_id: int, payload: PaymentCreate, today: date | None = None
) -> PaymentResult:
    """Record a payment. Everything lands in one transaction or nothing does."""
    today = today or clock.today()
    try:
        delinquency.sync(session, today)

        credit = credits_repo.get(session, credit_id)
        if credit is None:
            raise NotFoundError("CREDIT_NOT_FOUND", "El credito indicado no existe.")

        payment_date = payload.payment_date or today
        _validate_input(credit, payload.amount_received, payment_date, today)
        amount = money(payload.amount_received)

        targets = _targets(credit, payload.installment_id)
        if not targets:
            raise ConflictError("CREDIT_ALREADY_PAID", "Este credito ya esta cancelado.")

        if not payload.allow_duplicate:
            twin = _recent_duplicate(credit, payload, amount, payment_date, targets[0])
            if twin is not None:
                seconds = int((clock.now() - twin.created_at).total_seconds())
                raise ConflictError(
                    "DUPLICATE_PAYMENT",
                    f"Ya registraste un pago identico de S/ {amount:.2f} hace "
                    f"{seconds} segundos. Si el cliente pago dos veces, confirma "
                    f"para registrarlo igual.",
                    seconds_ago=seconds,
                    amount=str(amount),
                )

        slices, unapplied = _allocate(credit, amount, payment_date, payload.installment_id)
        if unapplied > ZERO_MONEY:
            # We don't hand back change: the bodega owner should charge the exact debt.
            acceptable = money(amount - unapplied)
            raise BusinessRuleError(
                "PAYMENT_EXCEEDS_DEBT",
                f"El monto excede la deuda pendiente. El maximo a cobrar es "
                f"S/ {acceptable:.2f}.",
                max_amount=str(acceptable),
            )

        created: list[Payment] = []
        for current in slices:
            payment = Payment(
                credit_id=credit.id,
                installment_id=current.installment.id,
                payment_date=payment_date,
                amount_received=money(current.total),
                late_interest_amount=current.late_interest,
                compensatory_interest_amount=current.interest,
                principal_amount=current.principal,
                remaining_balance=ZERO_AMOUNT,  # set right below, once applied
                payment_method=payload.payment_method or PaymentMethod.cash,
                notes=payload.notes,
            )
            session.add(payment)
            current.installment.payments.append(payment)
            payment.remaining_balance = balances.credit_outstanding(credit)
            created.append(payment)

        session.flush()
        # Re-run the delinquency pass so installment/credit/client states settle.
        delinquency.sync(session, today)
        session.commit()
    except Exception:
        session.rollback()
        raise

    refreshed = credits_repo.get(session, credit_id)
    assert refreshed is not None

    return PaymentResult(
        credit_id=credit_id,
        payment_date=payment_date,
        amount_received=money(sum((p.amount_received for p in created), ZERO_MONEY)),
        late_interest_amount=amount7(
            sum((p.late_interest_amount for p in created), ZERO_AMOUNT)
        ),
        compensatory_interest_amount=amount7(
            sum((p.compensatory_interest_amount for p in created), ZERO_AMOUNT)
        ),
        principal_amount=amount7(sum((p.principal_amount for p in created), ZERO_AMOUNT)),
        remaining_balance=refreshed.outstanding_balance,
        credit_status=refreshed.status,
        client_credit_status=refreshed.client.credit_status,
        allocations=[_to_allocation(s) for s in slices],
        payments=[PaymentRead.model_validate(p) for p in created],
    )


def list_all(session: Session) -> list[PaymentListItem]:
    """Every payment in the shop, newest first, with client and credit context."""
    return [
        PaymentListItem(
            **PaymentRead.model_validate(payment).model_dump(),
            credit_code=payment.credit.code,
            client_id=payment.credit.client_id,
            client_name=payment.credit.client.full_name,
        )
        for payment in payments_repo.list_all(session)
    ]


def list_for_credit(session: Session, credit_id: int) -> list[PaymentRead]:
    credit = credits_repo.get(session, credit_id)
    if credit is None:
        raise NotFoundError("CREDIT_NOT_FOUND", "El credito indicado no existe.")
    ordered = sorted(credit.payments, key=lambda p: (p.payment_date, p.id), reverse=True)
    return [PaymentRead.model_validate(p) for p in ordered]

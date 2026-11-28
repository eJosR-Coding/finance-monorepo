"""PAYMENT - a collected amount and how it split across late fee, interest, principal."""

from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, String
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core import clock
from app.core.enums import PaymentMethod
from app.core.types import AmountColumn, MoneyColumn
from app.database import Base

if TYPE_CHECKING:
    from app.models.credit import Credit
    from app.models.installment import Installment


class Payment(Base):
    __tablename__ = "payments"
    # Informe 8.5 / 8.7: positive amount, and strict allocation - late fee +
    # interest + principal must add up exactly to what was received.
    __table_args__ = (
        CheckConstraint("CAST(amount_received AS NUMERIC) > 0", name="ck_payment_amount_positive"),
        CheckConstraint(
            "ROUND(CAST(late_interest_amount AS NUMERIC)"
            " + CAST(compensatory_interest_amount AS NUMERIC)"
            " + CAST(principal_amount AS NUMERIC), 2)"
            " = ROUND(CAST(amount_received AS NUMERIC), 2)",
            name="ck_payment_allocation_matches",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    credit_id: Mapped[int] = mapped_column(
        ForeignKey("credits.id", ondelete="RESTRICT"), index=True
    )
    installment_id: Mapped[int] = mapped_column(
        ForeignKey("installments.id", ondelete="RESTRICT"), index=True
    )

    payment_date: Mapped[date] = mapped_column(Date)
    amount_received: Mapped[Decimal] = mapped_column(MoneyColumn)

    # Mandatory academic waterfall: late fee -> compensatory interest -> principal.
    # The split of the cents received, with 7 decimals.
    late_interest_amount: Mapped[Decimal] = mapped_column(AmountColumn)
    compensatory_interest_amount: Mapped[Decimal] = mapped_column(AmountColumn)
    principal_amount: Mapped[Decimal] = mapped_column(AmountColumn)

    remaining_balance: Mapped[Decimal] = mapped_column(AmountColumn)  # credit balance after

    payment_method: Mapped[PaymentMethod] = mapped_column(
        SAEnum(PaymentMethod, native_enum=False, validate_strings=True, length=10)
    )
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=clock.now)

    credit: Mapped["Credit"] = relationship(back_populates="payments")
    installment: Mapped["Installment"] = relationship(back_populates="payments")

    def __repr__(self) -> str:
        return f"<Payment {self.amount_received} on credit {self.credit_id}>"

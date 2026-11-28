"""Credit schemas: simulation, creation and reads.

`Amount` fields carry the 7-decimal calculation; `Money` fields are cents (what
is typed or collected).
"""

from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, computed_field

from app.core.config import settings
from app.core.enums import CreditStatus, GraceType, InstallmentStatus
from app.schemas.common import Amount, Money, Percent, Rate, RatePercent

LATE_ANNUAL_RATE_PERCENT = settings.late_annual_rate * 100


class CreditTerms(BaseModel):
    """Terms that define a credit. Shared by simulate and create."""

    client_id: int = Field(examples=[1])
    amount: Decimal = Field(gt=0, examples=["200.00"])
    annual_rate: Decimal = Field(
        ge=0, examples=["25.00"], description="TEA en porcentaje: 25.00 = 25 %"
    )
    start_date: date = Field(examples=["2026-09-12"])
    term_days: int = Field(ge=1, examples=[14])
    installments_count: int = Field(
        ge=1, examples=[2], description="Total de periodos semanales, incluida la gracia."
    )
    payment_frequency_days: int = Field(
        default=settings.payment_frequency_days,
        ge=1,
        examples=[7],
        description="Cuotas semanales: siempre 7 dias. Si se omite, se asume 7.",
    )
    grace_plan: list[GraceType] = Field(
        default_factory=list,
        examples=[["total", "partial"]],
        description=(
            "Plan de gracia: un valor por cada uno de los primeros periodos, "
            "'total' (no se paga, el interes se capitaliza) o 'partial' (solo interes)."
        ),
    )


class CreditCreateRequest(CreditTerms):
    """Granting a credit. Carries the duplicate override; simulating does not."""

    allow_duplicate: bool = Field(
        default=False,
        description=(
            "Confirma a proposito un credito identico a uno reciente. "
            "Sin esto, un reenvio accidental se rechaza."
        ),
    )


class SimulationRequest(CreditTerms):
    """Client is optional when simulating - you may be shopping terms first."""

    client_id: int | None = Field(default=None, examples=[1])


class ScheduleRowRead(BaseModel):
    installment_number: int
    due_date: date
    grace_type: GraceType
    opening_balance: Amount
    interest: Amount
    amortization: Amount
    installment: Amount
    closing_balance: Amount


class SimulationResponse(BaseModel):
    """Simulator output. Persists nothing."""

    amount: Money
    financed_principal: Amount
    annual_rate: Percent
    periodic_rate: Rate
    periodic_rate_percent: RatePercent
    installment_amount: Amount
    total_interest: Amount
    total_payment: Amount
    final_balance: Amount
    term_days: int
    installments_count: int
    payment_frequency_days: int
    grace_periods: int
    late_annual_rate_percent: Percent = Field(
        default=LATE_ANNUAL_RATE_PERCENT,
        description="TEA moratoria vigente en el sistema.",
    )
    schedule: list[ScheduleRowRead]


class InstallmentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    installment_number: int
    due_date: date
    grace_type: GraceType
    opening_balance: Amount
    interest_amount: Amount
    amortization_amount: Amount
    installment_amount: Amount
    closing_balance: Amount
    status: InstallmentStatus
    paid_amount: Amount = Decimal("0")
    outstanding_amount: Amount = Decimal("0")
    days_late: int = 0
    late_interest: Amount = Decimal("0")  # mora accrued and still unpaid, as of today
    total_due: Money = Decimal("0.00")  # outstanding + mora in cents: what clears it today


class CreditRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    client_id: int
    amount: Money
    start_date: date
    term_days: int
    annual_rate: Percent
    periodic_rate: Rate
    installments_count: int
    payment_frequency_days: int
    grace_periods: int
    total_interest: Amount
    total_payment: Amount
    outstanding_balance: Amount
    status: CreditStatus
    created_at: datetime

    @computed_field
    @property
    def code(self) -> str:
        return f"CR-{self.id:04d}"

    @computed_field
    @property
    def periodic_rate_percent(self) -> str:
        return f"{self.periodic_rate * 100:.7f}"


class CreditListItem(CreditRead):
    client_name: str
    next_due_date: date | None = None
    days_late: int = 0  # of the oldest overdue installment
    late_interest_due: Amount = Decimal("0")


class CreditDetail(CreditListItem):
    client_dni: str
    client_credit_status: str
    installment_amount: Amount  # the constant French installment
    late_annual_rate_percent: Percent
    overdue_amount: Amount  # unpaid installments already past due
    total_due_today: Money  # overdue installments + mora, in cents
    installments: list[InstallmentRead]


class CreditListResponse(BaseModel):
    items: list[CreditListItem]
    total: int

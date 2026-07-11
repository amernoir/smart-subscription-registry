import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.models.obligation import Category, Recurrence, Status


class ObligationCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    amount: Decimal = Field(..., gt=0, decimal_places=2)
    currency: str = Field(..., min_length=3, max_length=3, pattern=r"^[A-Z]{3}$")
    category: Category
    recurrence: Recurrence | None = None
    next_payment_date: date


class ObligationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    amount: Decimal
    currency: str
    category: Category
    recurrence: Recurrence | None
    next_payment_date: date
    status: Status
    created_at: datetime
    updated_at: datetime


class PaymentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    obligation_id: uuid.UUID
    amount: Decimal
    currency: str
    paid_at: datetime


class ObligationResponse(BaseModel):
    obligation: ObligationRead
    warning: str | None = None


class CurrencyTotal(BaseModel):
    currency: str
    total: Decimal
    count: int


class UpcomingResponse(BaseModel):
    obligations: list[ObligationRead]
    totals: list[CurrencyTotal]
    renewal_alerts: list[ObligationRead]

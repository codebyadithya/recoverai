"""Invoice schemas."""
import re
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.common import (
    BlockerType,
    InvoiceSource,
    PageMeta,
    PaymentStatus,
    WorkflowStatus,
)

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_PHONE_RE = re.compile(r"^\+?[0-9][0-9\s\-()]{5,18}[0-9]$")


class InvoiceBase(BaseModel):
    """Validated invoice input fields (used by later CSV/manual creation)."""

    invoice_number: str = Field(min_length=1, max_length=64)
    customer_name: str = Field(min_length=1, max_length=200)
    contact_name: str | None = Field(default=None, max_length=200)
    contact_email: str | None = Field(default=None, max_length=254)
    contact_phone: str | None = Field(default=None, max_length=32)
    amount_paise: int = Field(gt=0, description="Amount in integer paise")
    currency: str = Field(default="INR", min_length=3, max_length=3)
    invoice_date: date
    due_date: date
    payment_status: PaymentStatus = PaymentStatus.UNPAID
    workflow_status: WorkflowStatus = WorkflowStatus.NOT_STARTED
    blocker_type: BlockerType | None = None
    source: InvoiceSource = InvoiceSource.MANUAL

    @field_validator("invoice_number", "customer_name", mode="before")
    @classmethod
    def _strip_required(cls, v):
        return v.strip() if isinstance(v, str) else v

    @field_validator("contact_name", "contact_email", "contact_phone", mode="before")
    @classmethod
    def _blank_to_none(cls, v):
        if isinstance(v, str):
            v = v.strip()
            return v or None
        return v

    @field_validator("contact_email")
    @classmethod
    def _check_email(cls, v):
        if v is not None and not _EMAIL_RE.match(v):
            raise ValueError("Invalid email address")
        return v

    @field_validator("contact_phone")
    @classmethod
    def _check_phone(cls, v):
        if v is not None and not _PHONE_RE.match(v):
            raise ValueError("Invalid phone number")
        return v

    @model_validator(mode="after")
    def _check_dates(self):
        if self.due_date < self.invoice_date:
            raise ValueError("due_date must not be before invoice_date")
        return self


class InvoiceCreate(InvoiceBase):
    pass


class InvoiceResponse(InvoiceBase):
    model_config = ConfigDict(from_attributes=True)

    id: str
    is_demo: bool
    created_at: datetime
    updated_at: datetime


class InvoiceListResponse(PageMeta):
    items: list[InvoiceResponse]


class SeedResponse(BaseModel):
    inserted_count: int
    skipped_count: int
    total_count: int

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
    paid_amount_paise: int = Field(default=0, ge=0, description="Amount already paid, paise")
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

    @field_validator("invoice_number")
    @classmethod
    def _normalise_invoice_number(cls, v: str) -> str:
        # Documented rule: invoice numbers are stored trimmed and upper-case.
        return v.upper()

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
    """Input model; also enforces the payment-state invariants."""

    @model_validator(mode="after")
    def _check_payment_state(self):
        paid, total, status = self.paid_amount_paise, self.amount_paise, self.payment_status
        if paid > total:
            raise ValueError("paid_amount_paise must not exceed amount_paise")
        if status == PaymentStatus.UNPAID and paid != 0:
            raise ValueError("UNPAID invoices must have paid_amount_paise = 0")
        if status == PaymentStatus.PARTIALLY_PAID and not 0 < paid < total:
            raise ValueError("PARTIALLY_PAID requires 0 < paid_amount_paise < amount_paise")
        if status == PaymentStatus.PAID and paid != total:
            raise ValueError("PAID requires paid_amount_paise = amount_paise")
        return self


class InvoiceResponse(InvoiceBase):
    """Invoice as returned by the API. Derived fields are computed, never stored."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    is_demo: bool
    created_at: datetime
    updated_at: datetime
    balance_due_paise: int
    days_overdue: int
    is_overdue: bool
    is_due_soon: bool


class InvoiceListResponse(PageMeta):
    items: list[InvoiceResponse]


class SeedResponse(BaseModel):
    inserted_count: int
    skipped_count: int
    total_count: int


class RowError(BaseModel):
    field: str | None = None
    message: str


class ImportRowResult(BaseModel):
    row_number: int
    invoice_number: str | None
    status: str  # CREATED | SKIPPED_EXISTING | SKIPPED_DUPLICATE_IN_FILE | REJECTED
    message: str
    errors: list[RowError] = []


class ImportResponse(BaseModel):
    status: str  # "completed" | "completed_with_errors"
    total_rows: int
    created_count: int
    skipped_existing_count: int
    skipped_duplicate_in_file_count: int
    rejected_count: int
    ignored_columns: list[str]
    results: list[ImportRowResult]

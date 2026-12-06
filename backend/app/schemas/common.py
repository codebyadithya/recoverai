"""Shared enums and pagination structures (part of the API contract)."""
from enum import Enum

from pydantic import BaseModel, Field


class PaymentStatus(str, Enum):
    UNPAID = "UNPAID"
    PARTIALLY_PAID = "PARTIALLY_PAID"
    PAID = "PAID"
    CANCELLED = "CANCELLED"


class WorkflowStatus(str, Enum):
    NOT_STARTED = "NOT_STARTED"
    IN_PROGRESS = "IN_PROGRESS"
    ACTION_REQUIRED = "ACTION_REQUIRED"
    AWAITING_CUSTOMER = "AWAITING_CUSTOMER"
    CLOSED = "CLOSED"


class InvoiceSource(str, Enum):
    DEMO = "DEMO"
    CSV = "CSV"
    MANUAL = "MANUAL"


class BlockerType(str, Enum):
    MISSING_PO = "MISSING_PO"
    MISSING_GRN = "MISSING_GRN"
    INVOICE_MISMATCH = "INVOICE_MISMATCH"
    QUANTITY_DISPUTE = "QUANTITY_DISPUTE"
    APPROVAL_PENDING = "APPROVAL_PENDING"
    PROMISE_TO_PAY = "PROMISE_TO_PAY"
    CLAIMED_ALREADY_PAID = "CLAIMED_ALREADY_PAID"
    WRONG_CONTACT = "WRONG_CONTACT"
    NO_COMMITMENT = "NO_COMMITMENT"
    OTHER = "OTHER"


class TaskType(str, Enum):
    VERIFY_AND_SEND_DOCUMENT = "VERIFY_AND_SEND_DOCUMENT"
    REVIEW_INVOICE_DISPUTE = "REVIEW_INVOICE_DISPUTE"
    VERIFY_PAYMENT = "VERIFY_PAYMENT"
    SCHEDULE_FOLLOW_UP = "SCHEDULE_FOLLOW_UP"
    CONTACT_CORRECT_PERSON = "CONTACT_CORRECT_PERSON"
    MANUAL_REVIEW = "MANUAL_REVIEW"


class TaskPriority(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    URGENT = "URGENT"


class TaskStatus(str, Enum):
    OPEN = "OPEN"
    IN_PROGRESS = "IN_PROGRESS"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class PaginationParams(BaseModel):
    limit: int = Field(50, ge=1, le=100)
    offset: int = Field(0, ge=0)


class PageMeta(BaseModel):
    total: int
    limit: int
    offset: int


def enum_values(enum_cls: type[Enum]) -> list[str]:
    return [e.value for e in enum_cls]

"""Invoice business logic: business date, balances, overdue calculation, listing."""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.database import repositories as repo
from app.database.models import Invoice
from app.schemas.common import (
    BlockerType,
    InvoiceSource,
    PaymentStatus,
    WorkflowStatus,
    enum_values,
)
from app.schemas.invoice import InvoiceListResponse, InvoiceResponse

DUE_SOON_DAYS = 7
_DERIVED = {"balance_due_paise", "days_overdue", "is_overdue", "is_due_soon"}
_STORED_FIELDS = [f for f in InvoiceResponse.model_fields if f not in _DERIVED]


def business_date(now_utc: datetime, tz_name: str) -> date:
    """Calendar date in the business timezone for an aware timestamp."""
    if now_utc.tzinfo is None:
        raise ValueError("now_utc must be timezone-aware")
    return now_utc.astimezone(ZoneInfo(tz_name)).date()


def balance_due(invoice: Invoice) -> int:
    return invoice.amount_paise - invoice.paid_amount_paise


def has_open_balance(invoice: Invoice) -> bool:
    return (
        invoice.payment_status in repo.OPEN_PAYMENT_STATUSES and balance_due(invoice) > 0
    )


def is_overdue(invoice: Invoice, today: date) -> bool:
    return has_open_balance(invoice) and invoice.due_date < today


def days_overdue(invoice: Invoice, today: date) -> int:
    return (today - invoice.due_date).days if is_overdue(invoice, today) else 0


def is_due_soon(invoice: Invoice, today: date) -> bool:
    return has_open_balance(invoice) and today <= invoice.due_date <= today + timedelta(
        days=DUE_SOON_DAYS
    )


def to_response(invoice: Invoice, today: date) -> InvoiceResponse:
    data = {name: getattr(invoice, name) for name in _STORED_FIELDS}
    data.update(
        balance_due_paise=balance_due(invoice),
        days_overdue=days_overdue(invoice, today),
        is_overdue=is_overdue(invoice, today),
        is_due_soon=is_due_soon(invoice, today),
    )
    return InvoiceResponse.model_validate(data)


def _check_enum(name: str, value: str | None, enum_cls) -> str | None:
    if value is None:
        return None
    allowed = enum_values(enum_cls)
    if value not in allowed:
        raise AppError(
            422, "INVALID_FILTER", f"Invalid value for {name}", {"field": name, "allowed": allowed}
        )
    return value


def list_invoices(
    db: Session,
    today: date,
    *,
    limit: int,
    offset: int,
    search: str | None = None,
    payment_status: str | None = None,
    workflow_status: str | None = None,
    blocker_type: str | None = None,
    source: str | None = None,
    overdue_only: bool = False,
    due_date_from: date | None = None,
    due_date_to: date | None = None,
    sort_by: str = "invoice_number",
    sort_order: str = "asc",
) -> InvoiceListResponse:
    if sort_by not in repo.SORT_COLUMNS:
        raise AppError(
            422, "INVALID_FILTER", "Unsupported sort_by",
            {"field": "sort_by", "allowed": list(repo.SORT_COLUMNS)},
        )
    if sort_order not in ("asc", "desc"):
        raise AppError(
            422, "INVALID_FILTER", "Unsupported sort_order",
            {"field": "sort_order", "allowed": ["asc", "desc"]},
        )
    if due_date_from and due_date_to and due_date_from > due_date_to:
        raise AppError(422, "INVALID_DATE_RANGE", "due_date_from must not be after due_date_to")
    filters = repo.InvoiceFilters(
        search=search or None,
        payment_status=_check_enum("payment_status", payment_status, PaymentStatus),
        workflow_status=_check_enum("workflow_status", workflow_status, WorkflowStatus),
        blocker_type=_check_enum("blocker_type", blocker_type, BlockerType),
        source=_check_enum("source", source, InvoiceSource),
        overdue_only=overdue_only,
        due_date_from=due_date_from,
        due_date_to=due_date_to,
        today=today,
    )
    items, total = repo.list_invoices(db, limit, offset, filters, sort_by, sort_order)
    return InvoiceListResponse(
        items=[to_response(i, today) for i in items], total=total, limit=limit, offset=offset
    )


def paise_to_inr_str(paise: int) -> str:
    """Exact paise -> '125000.00' using integer arithmetic (no floats)."""
    sign = "-" if paise < 0 else ""
    whole, frac = divmod(abs(paise), 100)
    return f"{sign}{whole}.{frac:02d}"


def paise_to_inr_spoken(paise: int) -> str:
    """Indian digit grouping for prompts/speech, e.g. 12500000 -> 'Rs. 1,25,000.00'."""
    whole, _, frac = paise_to_inr_str(paise).partition(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups + [tail])
    return f"Rs. {whole}.{frac}"

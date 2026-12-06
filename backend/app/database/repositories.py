"""Lightweight data-access functions. Callers own the transaction (commit)."""
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session

from app.database.models import ActivityLog, Invoice, ResolutionTask

OPEN_PAYMENT_STATUSES = ("UNPAID", "PARTIALLY_PAID")
OPEN_TASK_STATUSES = ("OPEN", "IN_PROGRESS", "AWAITING_APPROVAL")

SORT_COLUMNS = {
    "due_date": Invoice.due_date,
    "invoice_date": Invoice.invoice_date,
    "amount_paise": Invoice.amount_paise,
    "customer_name": Invoice.customer_name,
    "invoice_number": Invoice.invoice_number,
    "created_at": Invoice.created_at,
}

_balance = Invoice.amount_paise - Invoice.paid_amount_paise


def open_balance_clause():
    """Invoice still owes money: unpaid/partially paid with a positive balance."""
    return and_(Invoice.payment_status.in_(OPEN_PAYMENT_STATUSES), _balance > 0)


@dataclass
class InvoiceFilters:
    search: str | None = None
    payment_status: str | None = None
    workflow_status: str | None = None
    blocker_type: str | None = None
    source: str | None = None
    overdue_only: bool = False
    due_date_from: date | None = None
    due_date_to: date | None = None
    today: date | None = None  # business date, required when overdue_only


def get_invoice(db: Session, invoice_id: str) -> Invoice | None:
    return db.get(Invoice, invoice_id)


def existing_invoice_numbers(db: Session, numbers: list[str]) -> set[str]:
    """Upper-cased numbers already stored (case-insensitive match)."""
    if not numbers:
        return set()
    rows = db.scalars(
        select(func.upper(Invoice.invoice_number)).where(
            func.upper(Invoice.invoice_number).in_([n.upper() for n in numbers])
        )
    )
    return set(rows)


def add_invoice(db: Session, **fields) -> Invoice:
    invoice = Invoice(**fields)
    db.add(invoice)
    db.flush()
    return invoice


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def list_invoices(
    db: Session,
    limit: int,
    offset: int,
    filters: InvoiceFilters | None = None,
    sort_by: str = "invoice_number",
    sort_order: str = "asc",
) -> tuple[list[Invoice], int]:
    f = filters or InvoiceFilters()
    conds = []
    if f.search:
        pattern = f"%{_escape_like(f.search.strip())}%"
        conds.append(
            or_(
                Invoice.invoice_number.ilike(pattern, escape="\\"),
                Invoice.customer_name.ilike(pattern, escape="\\"),
                Invoice.contact_name.ilike(pattern, escape="\\"),
            )
        )
    for column, value in (
        (Invoice.payment_status, f.payment_status),
        (Invoice.workflow_status, f.workflow_status),
        (Invoice.blocker_type, f.blocker_type),
        (Invoice.source, f.source),
    ):
        if value is not None:
            conds.append(column == value)
    if f.overdue_only:
        conds.append(and_(open_balance_clause(), Invoice.due_date < f.today))
    if f.due_date_from:
        conds.append(Invoice.due_date >= f.due_date_from)
    if f.due_date_to:
        conds.append(Invoice.due_date <= f.due_date_to)

    total = db.scalar(select(func.count()).select_from(Invoice).where(*conds)) or 0
    column = SORT_COLUMNS[sort_by]  # caller validates against the whitelist
    primary = column.desc() if sort_order == "desc" else column.asc()
    items = db.scalars(
        select(Invoice)
        .where(*conds)
        .order_by(primary, Invoice.invoice_number.asc(), Invoice.id.asc())
        .limit(limit)
        .offset(offset)
    ).all()
    return list(items), total


def invoice_aggregates(db: Session, today: date) -> dict:
    """All invoice dashboard metrics in one SQL statement (integer paise only)."""
    open_ = open_balance_clause()
    active = Invoice.payment_status != "CANCELLED"

    def total(expr, cond):
        return func.coalesce(func.sum(case((cond, expr), else_=0)), 0)

    def count(cond):
        return total(1, cond)

    def bucket(lo: int | None, hi: int | None):
        # days overdue in [lo, hi]  <=>  due_date in [today-hi, today-lo]
        cond = open_
        if lo is not None:
            cond = and_(cond, Invoice.due_date <= today - timedelta(days=lo))
        if hi is not None:
            cond = and_(cond, Invoice.due_date >= today - timedelta(days=hi))
        return cond

    overdue = and_(open_, Invoice.due_date < today)
    cols = {
        "total_invoice_count": func.count(),
        "active_invoice_count": count(active),
        "unpaid_invoice_count": count(Invoice.payment_status == "UNPAID"),
        "partially_paid_invoice_count": count(Invoice.payment_status == "PARTIALLY_PAID"),
        "paid_invoice_count": count(Invoice.payment_status == "PAID"),
        "cancelled_invoice_count": count(Invoice.payment_status == "CANCELLED"),
        "total_invoiced_amount_paise": total(Invoice.amount_paise, active),
        "total_paid_amount_paise": total(Invoice.paid_amount_paise, active),
        "total_outstanding_amount_paise": total(_balance, open_),
        "total_overdue_amount_paise": total(_balance, overdue),
        "overdue_invoice_count": count(overdue),
        "due_soon_invoice_count": count(
            and_(open_, Invoice.due_date >= today, Invoice.due_date <= today + timedelta(days=7))
        ),
        "unresolved_blocker_count": count(and_(open_, Invoice.blocker_type.is_not(None))),
    }
    for name, (lo, hi) in AGEING_BUCKETS.items():
        cols[f"b_{name}_count"] = count(bucket(lo, hi))
        cols[f"b_{name}_amount"] = total(_balance, bucket(lo, hi))
    row = db.execute(select(*[expr.label(k) for k, expr in cols.items()])).one()
    return dict(row._mapping)


# name -> (min days overdue, max days overdue or None)
AGEING_BUCKETS = {"1-30": (1, 30), "31-60": (31, 60), "61-90": (61, 90), "90+": (91, None)}


def open_task_count(db: Session) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(ResolutionTask)
            .where(ResolutionTask.status.in_(OPEN_TASK_STATUSES))
        )
        or 0
    )


def list_activity(
    db: Session, invoice_id: str, limit: int, offset: int
) -> tuple[list[ActivityLog], int]:
    base = ActivityLog.invoice_id == invoice_id
    total = db.scalar(select(func.count()).select_from(ActivityLog).where(base)) or 0
    items = db.scalars(
        select(ActivityLog)
        .where(base)
        .order_by(ActivityLog.created_at.desc(), ActivityLog.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return list(items), total


def add_task(db: Session, **fields) -> ResolutionTask:
    task = ResolutionTask(**fields)
    db.add(task)
    db.flush()
    return task


def list_tasks(
    db: Session, limit: int, offset: int, *, invoice_id: str | None = None,
    analysis_id: str | None = None, status: str | None = None,
) -> tuple[list[ResolutionTask], int]:
    conds = []
    if invoice_id:
        conds.append(ResolutionTask.invoice_id == invoice_id)
    if analysis_id:
        conds.append(ResolutionTask.analysis_id == analysis_id)
    if status:
        conds.append(ResolutionTask.status == status)
    total = db.scalar(select(func.count()).select_from(ResolutionTask).where(*conds)) or 0
    items = db.scalars(
        select(ResolutionTask).where(*conds)
        .order_by(ResolutionTask.created_at.desc(), ResolutionTask.id)
        .limit(limit)
        .offset(offset)
    ).all()
    return list(items), total


def add_activity(
    db: Session, invoice_id: str, event_type: str, description: str, metadata: dict | None = None
) -> ActivityLog:
    log = ActivityLog(
        invoice_id=invoice_id,
        event_type=event_type,
        description=description,
        metadata_=metadata,
    )
    db.add(log)
    db.flush()
    return log


def get_analysis(db: Session, analysis_id: str):
    from app.database.models import VoiceAnalysis
    return db.get(VoiceAnalysis, analysis_id)


def get_analysis_by_key(db: Session, key: str):
    from app.database.models import VoiceAnalysis
    return db.scalar(select(VoiceAnalysis).where(VoiceAnalysis.idempotency_key == key))


def latest_analysis_for_session(db: Session, session_id: str):
    from app.database.models import VoiceAnalysis
    return db.scalar(
        select(VoiceAnalysis).where(VoiceAnalysis.voice_session_id == session_id)
        .order_by(VoiceAnalysis.created_at.desc(), VoiceAnalysis.id.desc()).limit(1)
    )


def processing_analysis_for_session(db: Session, session_id: str):
    from app.database.models import VoiceAnalysis
    return db.scalar(
        select(VoiceAnalysis).where(
            VoiceAnalysis.voice_session_id == session_id, VoiceAnalysis.status == "PROCESSING"
        ).limit(1)
    )

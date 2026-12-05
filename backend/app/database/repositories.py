"""Lightweight data-access functions. Callers own the transaction (commit)."""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.models import ActivityLog, Invoice, ResolutionTask


def get_invoice(db: Session, invoice_id: str) -> Invoice | None:
    return db.get(Invoice, invoice_id)


def existing_invoice_numbers(db: Session, numbers: list[str]) -> set[str]:
    rows = db.scalars(select(Invoice.invoice_number).where(Invoice.invoice_number.in_(numbers)))
    return set(rows)


def add_invoice(db: Session, **fields) -> Invoice:
    invoice = Invoice(**fields)
    db.add(invoice)
    db.flush()
    return invoice


def list_invoices(db: Session, limit: int, offset: int) -> tuple[list[Invoice], int]:
    total = db.scalar(select(func.count()).select_from(Invoice)) or 0
    items = db.scalars(
        select(Invoice).order_by(Invoice.invoice_number, Invoice.id).limit(limit).offset(offset)
    ).all()
    return list(items), total


def add_task(db: Session, **fields) -> ResolutionTask:
    task = ResolutionTask(**fields)
    db.add(task)
    db.flush()
    return task


def list_tasks(db: Session, limit: int, offset: int) -> tuple[list[ResolutionTask], int]:
    total = db.scalar(select(func.count()).select_from(ResolutionTask)) or 0
    items = db.scalars(
        select(ResolutionTask)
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

"""SQLAlchemy models. Timestamps are stored as naive UTC and returned tz-aware UTC."""
import uuid
from datetime import date, datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    TypeDecorator,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.connection import Base
from app.schemas.common import (
    BlockerType,
    InvoiceSource,
    PaymentStatus,
    TaskPriority,
    TaskStatus,
    TaskType,
    WorkflowStatus,
    enum_values,
)


class UTCDateTime(TypeDecorator):
    """Always persists UTC and always returns timezone-aware UTC datetimes."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("Naive datetime not allowed; use timezone-aware UTC")
        return value.astimezone(timezone.utc).replace(tzinfo=None)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return value.replace(tzinfo=timezone.utc)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id() -> str:
    return str(uuid.uuid4())


def _in(column: str, enum_cls) -> str:
    values = ", ".join(f"'{v}'" for v in enum_values(enum_cls))
    return f"{column} IN ({values})"


class Invoice(Base):
    __tablename__ = "invoices"
    __table_args__ = (
        CheckConstraint("amount_paise > 0", name="ck_invoices_amount_positive"),
        CheckConstraint(_in("payment_status", PaymentStatus), name="ck_invoices_payment_status"),
        CheckConstraint(_in("workflow_status", WorkflowStatus), name="ck_invoices_workflow_status"),
        CheckConstraint(_in("source", InvoiceSource), name="ck_invoices_source"),
        CheckConstraint(
            "blocker_type IS NULL OR " + _in("blocker_type", BlockerType),
            name="ck_invoices_blocker_type",
        ),
        Index("ix_invoices_due_date", "due_date"),
        Index("ix_invoices_payment_status", "payment_status"),
        Index("ix_invoices_workflow_status", "workflow_status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    invoice_number: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    customer_name: Mapped[str] = mapped_column(String(200))
    contact_name: Mapped[str | None] = mapped_column(String(200))
    contact_email: Mapped[str | None] = mapped_column(String(254))
    contact_phone: Mapped[str | None] = mapped_column(String(32))
    amount_paise: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    invoice_date: Mapped[date] = mapped_column(Date)
    due_date: Mapped[date] = mapped_column(Date)
    payment_status: Mapped[str] = mapped_column(String(20))
    workflow_status: Mapped[str] = mapped_column(String(20))
    blocker_type: Mapped[str | None] = mapped_column(String(30))
    source: Mapped[str] = mapped_column(String(10))
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    tasks: Mapped[list["ResolutionTask"]] = relationship(back_populates="invoice")
    activities: Mapped[list["ActivityLog"]] = relationship(back_populates="invoice")


class ResolutionTask(Base):
    __tablename__ = "resolution_tasks"
    __table_args__ = (
        CheckConstraint(_in("task_type", TaskType), name="ck_tasks_type"),
        CheckConstraint(_in("priority", TaskPriority), name="ck_tasks_priority"),
        CheckConstraint(_in("status", TaskStatus), name="ck_tasks_status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    invoice_id: Mapped[str] = mapped_column(ForeignKey("invoices.id"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    task_type: Mapped[str] = mapped_column(String(40))
    priority: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(20), index=True)
    assigned_to: Mapped[str | None] = mapped_column(String(200))
    due_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    requires_approval: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    invoice: Mapped[Invoice] = relationship(back_populates="tasks")


class ActivityLog(Base):
    __tablename__ = "activity_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    invoice_id: Mapped[str] = mapped_column(ForeignKey("invoices.id"), index=True)
    event_type: Mapped[str] = mapped_column(String(50))
    description: Mapped[str] = mapped_column(Text)
    # "metadata" is reserved by SQLAlchemy's declarative API; the column keeps that name.
    metadata_: Mapped[dict | None] = mapped_column("metadata", JSON)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    invoice: Mapped[Invoice] = relationship(back_populates="activities")

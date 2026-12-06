"""SQLAlchemy models. Timestamps are stored as naive UTC and returned tz-aware UTC."""
import uuid
from datetime import date, datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    TypeDecorator,
    text,
    UniqueConstraint,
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
        CheckConstraint("paid_amount_paise >= 0", name="ck_invoices_paid_nonneg"),
        CheckConstraint("paid_amount_paise <= amount_paise", name="ck_invoices_paid_lte_amount"),
        CheckConstraint(
            "(payment_status = 'UNPAID' AND paid_amount_paise = 0)"
            " OR (payment_status = 'PARTIALLY_PAID' AND paid_amount_paise > 0"
            " AND paid_amount_paise < amount_paise)"
            " OR (payment_status = 'PAID' AND paid_amount_paise = amount_paise)"
            " OR payment_status = 'CANCELLED'",
            name="ck_invoices_payment_consistency",
        ),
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
        Index("ix_invoices_source", "source"),
        Index("ix_invoices_customer_name", "customer_name"),
        Index("ix_invoices_created_at", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    invoice_number: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    customer_name: Mapped[str] = mapped_column(String(200))
    contact_name: Mapped[str | None] = mapped_column(String(200))
    contact_email: Mapped[str | None] = mapped_column(String(254))
    contact_phone: Mapped[str | None] = mapped_column(String(32))
    amount_paise: Mapped[int] = mapped_column(Integer)
    paid_amount_paise: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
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
        # DB-level duplicate guard: at most one task per analysis and per review decision.
        Index("uq_tasks_analysis_id", "analysis_id", unique=True, sqlite_where=text("analysis_id IS NOT NULL")),
        Index("uq_tasks_review_id", "review_id", unique=True, sqlite_where=text("review_id IS NOT NULL")),
        Index("ix_resolution_tasks_voice_session_id", "voice_session_id"),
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
    # B5 traceability (nullable: manually created tasks have none of these).
    analysis_id: Mapped[str | None] = mapped_column(ForeignKey("voice_analyses.id"))
    review_id: Mapped[str | None] = mapped_column(ForeignKey("analysis_reviews.id"))
    voice_session_id: Mapped[str | None] = mapped_column(ForeignKey("voice_sessions.id"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    invoice: Mapped[Invoice] = relationship(back_populates="tasks")


class ActivityLog(Base):
    __tablename__ = "activity_logs"
    __table_args__ = (
        Index("ix_activity_logs_invoice_created", "invoice_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    invoice_id: Mapped[str] = mapped_column(ForeignKey("invoices.id"), index=True)
    event_type: Mapped[str] = mapped_column(String(50))
    description: Mapped[str] = mapped_column(Text)
    # "metadata" is reserved by SQLAlchemy's declarative API; the column keeps that name.
    metadata_: Mapped[dict | None] = mapped_column("metadata", JSON)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    invoice: Mapped[Invoice] = relationship(back_populates="activities")


class SchemaMigration(Base):
    """Bookkeeping for app.database.migrations."""

    __tablename__ = "schema_migrations"

    version: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    name: Mapped[str] = mapped_column(String(100))
    applied_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class VoiceSessionStatus:
    CREATING = "CREATING"
    READY = "READY"
    ACTIVE = "ACTIVE"
    ENDED = "ENDED"
    FAILED = "FAILED"
    CREATION_UNKNOWN = "CREATION_UNKNOWN"
    ALL = (CREATING, READY, ACTIVE, ENDED, FAILED, CREATION_UNKNOWN)


class VoiceSession(Base):
    """One Hey Koala browser voice session. The provider room token is NEVER stored."""

    __tablename__ = "voice_sessions"
    __table_args__ = (
        CheckConstraint(
            "status IN (" + ", ".join(f"'{v}'" for v in VoiceSessionStatus.ALL) + ")",
            name="ck_voice_sessions_status",
        ),
        Index("ix_voice_sessions_invoice_id", "invoice_id"),
        Index("ix_voice_sessions_status", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    invoice_id: Mapped[str] = mapped_column(ForeignKey("invoices.id"))
    provider: Mapped[str] = mapped_column(String(20), default="HEYKOALA")
    client_request_id: Mapped[str] = mapped_column(String(128), unique=True)
    room_name: Mapped[str | None] = mapped_column(String(255), unique=True)
    agent_name: Mapped[str | None] = mapped_column(String(255))
    participant_identity: Mapped[str] = mapped_column(String(128), unique=True)
    participant_name: Mapped[str] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(20))
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    participant_joined_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    participant_left_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    last_event_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    failure_code: Mapped[str | None] = mapped_column(String(50))
    failure_message: Mapped[str | None] = mapped_column(String(300))
    # B7: conversation language selected at creation (NULL on pre-B7 rows == English). Authoritative for the
    # config callback; never taken from callback metadata.
    language_code: Mapped[str | None] = mapped_column(String(10))
    # The speech configuration HeyKoala was actually served (NULL until the config callback runs).
    served_stt_provider: Mapped[str | None] = mapped_column(String(50))
    served_stt_model: Mapped[str | None] = mapped_column(String(80))
    served_tts_model: Mapped[str | None] = mapped_column(String(80))
    served_tts_speaker: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    invoice: Mapped[Invoice] = relationship()


class VoiceEvent(Base):
    __tablename__ = "voice_events"
    __table_args__ = (
        Index("ix_voice_events_voice_session_id", "voice_session_id"),
        Index("ix_voice_events_room_name", "room_name"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    # Nullable: events can arrive before the room is matched to a session.
    voice_session_id: Mapped[str | None] = mapped_column(ForeignKey("voice_sessions.id"))
    provider_event_id: Mapped[str | None] = mapped_column(String(255))
    deduplication_key: Mapped[str] = mapped_column(String(100), unique=True)
    room_name: Mapped[str] = mapped_column(String(255))
    event_type: Mapped[str] = mapped_column(String(30))
    participant_identity: Mapped[str | None] = mapped_column(String(128))
    provider_occurred_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    received_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    payload_metadata: Mapped[dict | None] = mapped_column(JSON)


class VoiceTranscriptEntry(Base):
    __tablename__ = "voice_transcript_entries"
    __table_args__ = (
        UniqueConstraint("voice_session_id", "client_entry_id", name="uq_transcript_session_client_entry"),
        UniqueConstraint("voice_session_id", "sequence", name="uq_transcript_session_sequence"),
        Index("ix_voice_transcript_entries_voice_session_id", "voice_session_id"),
        Index("ix_voice_transcript_entries_created_at", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    voice_session_id: Mapped[str] = mapped_column(ForeignKey("voice_sessions.id"))
    client_entry_id: Mapped[str] = mapped_column(String(36))
    # Per-session arrival order (assigned by the backend); timestamps can tie.
    sequence: Mapped[int] = mapped_column(Integer)
    speaker: Mapped[str] = mapped_column(String(50))
    text: Mapped[str] = mapped_column(Text)
    is_final: Mapped[bool] = mapped_column(Boolean)
    # B7: only stored when the client supplies them from a real provider event; never invented.
    detected_language_code: Mapped[str | None] = mapped_column(String(10))
    language_probability: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class VoiceAnalysis(Base):
    """One AI analysis of one ENDED voice session. Stores the VALIDATED structured result only:
    no prompt, no transcript copy, no raw model output, no credentials."""

    __tablename__ = "voice_analyses"
    __table_args__ = (
        CheckConstraint("status IN ('PROCESSING', 'COMPLETED', 'FAILED')", name="ck_voice_analyses_status"),
        Index("ix_voice_analyses_invoice_id", "invoice_id"),
        Index("ix_voice_analyses_voice_session_id", "voice_session_id"),
        Index("ix_voice_analyses_status", "status"),
        Index("ix_voice_analyses_created_at", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    invoice_id: Mapped[str] = mapped_column(ForeignKey("invoices.id"))
    voice_session_id: Mapped[str] = mapped_column(ForeignKey("voice_sessions.id"))
    status: Mapped[str] = mapped_column(String(12))
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True)
    provider_gateway: Mapped[str] = mapped_column(String(40))
    requested_model: Mapped[str] = mapped_column(String(100))
    reported_model: Mapped[str | None] = mapped_column(String(100))
    provider_response_id: Mapped[str | None] = mapped_column(String(255))
    prompt_version: Mapped[str] = mapped_column(String(20))
    schema_version: Mapped[str] = mapped_column(String(20))
    transcript_hash: Mapped[str] = mapped_column(String(64))
    result_json: Mapped[dict | None] = mapped_column(JSON)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    total_tokens: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    error_code: Mapped[str | None] = mapped_column(String(50))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class AnalysisReview(Base):
    """A persisted human decision on an AI analysis. Rows are never updated or deleted by the
    application; a new decision is a new row (history is retained)."""

    __tablename__ = "analysis_reviews"
    __table_args__ = (
        CheckConstraint("decision IN ('APPROVE', 'REJECT', 'REQUEST_MANUAL_REVIEW')", name="ck_reviews_decision"),
        CheckConstraint("status IN ('APPROVED', 'REJECTED', 'MANUAL_REVIEW_REQUIRED')", name="ck_reviews_status"),
        CheckConstraint("policy_status IN ('ALLOWED', 'REQUIRES_REVIEW', 'BLOCKED')", name="ck_reviews_policy_status"),
        # At most one terminal decision per analysis, and one manual-review request.
        Index("uq_reviews_one_terminal_per_analysis", "analysis_id", unique=True,
              sqlite_where=text("status IN ('APPROVED', 'REJECTED')")),
        Index("uq_reviews_one_manual_per_analysis", "analysis_id", unique=True,
              sqlite_where=text("status = 'MANUAL_REVIEW_REQUIRED'")),
        Index("ix_analysis_reviews_analysis_id", "analysis_id"),
        Index("ix_analysis_reviews_invoice_id", "invoice_id"),
        Index("ix_analysis_reviews_status", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    analysis_id: Mapped[str] = mapped_column(ForeignKey("voice_analyses.id"))
    invoice_id: Mapped[str] = mapped_column(ForeignKey("invoices.id"))
    decision: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(30))
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True)
    comment: Mapped[str | None] = mapped_column(Text)
    rejection_reason: Mapped[str | None] = mapped_column(Text)
    reviewer_label: Mapped[str | None] = mapped_column(String(80))  # UNVERIFIED (no authentication yet)
    policy_version: Mapped[str] = mapped_column(String(20))
    policy_status: Mapped[str] = mapped_column(String(20))
    policy_snapshot: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    decided_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class OutboundCallState:
    CREATED = "CREATED"
    DISPATCHING = "DISPATCHING"
    ACCEPTED = "ACCEPTED"  # provider said the call was initiated. NOT "answered".
    ROOM_ACTIVE = "ROOM_ACTIVE"  # a lifecycle event showed room activity. Still NOT proof of answer.
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    OUTCOME_UNKNOWN = "OUTCOME_UNKNOWN"
    EXPIRED = "EXPIRED"  # no terminal event within the TTL; treated as ended, outcome NOT confirmed
    ALL = (CREATED, DISPATCHING, ACCEPTED, ROOM_ACTIVE, COMPLETED, FAILED, OUTCOME_UNKNOWN, EXPIRED)
    # A destination may have at most ONE record in these states (enforced by a partial unique index).
    LIVE = (CREATED, DISPATCHING, ACCEPTED, ROOM_ACTIVE, OUTCOME_UNKNOWN)


class OutboundCall(Base):
    """One real outbound PSTN call attempt (Hey Koala POST /call). Persisted BEFORE dispatch."""

    __tablename__ = "outbound_calls"
    __table_args__ = (
        CheckConstraint(
            "state IN (" + ", ".join(f"'{v}'" for v in OutboundCallState.ALL) + ")",
            name="ck_outbound_calls_state",
        ),
        # DB-level guard against ringing the same number twice: one live record per destination.
        Index("uq_outbound_one_live_per_destination", "destination_number", unique=True,
              sqlite_where=text("state IN ('CREATED', 'DISPATCHING', 'ACCEPTED', 'ROOM_ACTIVE', 'OUTCOME_UNKNOWN')")),
        Index("ix_outbound_calls_invoice_id", "invoice_id"),
        Index("ix_outbound_calls_state", "state"),
        Index("ix_outbound_calls_destination_number", "destination_number"),
        Index("ix_outbound_calls_voice_session_id", "voice_session_id"),
        Index("ix_outbound_calls_created_at", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    invoice_id: Mapped[str] = mapped_column(ForeignKey("invoices.id"))
    # Linked session lets the existing event / transcript / B4 analysis / B5 review pipeline be reused.
    voice_session_id: Mapped[str | None] = mapped_column(ForeignKey("voice_sessions.id"))
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True)
    destination_number: Mapped[str] = mapped_column(String(20))  # E.164; masked in every API response/log
    from_number: Mapped[str] = mapped_column(String(20))
    state: Mapped[str] = mapped_column(String(20))
    room_name: Mapped[str | None] = mapped_column(String(255), unique=True)
    participant_id: Mapped[str | None] = mapped_column(String(255))
    sip_call_id: Mapped[str | None] = mapped_column(String(255))
    dispatch_id: Mapped[str | None] = mapped_column(String(255))
    provider_response: Mapped[dict | None] = mapped_column(JSON)  # sanitised, bounded subset only
    failure_code: Mapped[str | None] = mapped_column(String(50))
    failure_message: Mapped[str | None] = mapped_column(String(300))
    language_code: Mapped[str | None] = mapped_column(String(10))  # B7: stored BEFORE dispatch; read by the callback
    dispatched_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    callback_received_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

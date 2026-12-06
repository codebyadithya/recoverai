"""Small, explicit, forward-only SQLite migrations (additive; never drops data).

* Brand-new database: ``create_all`` builds the complete current schema and every
  migration is stamped as applied.
* Existing database (e.g. B1): pending migrations run in order, each is idempotent
  (it inspects the schema first), and is recorded in ``schema_migrations``.

Limitation: SQLite cannot add CHECK constraints to an existing table without a table
rebuild, so the payment-consistency CHECKs exist on new databases only. Migrated
databases rely on application-level validation for those invariants.
"""
import logging
from collections.abc import Callable

from sqlalchemy import Connection, Engine, inspect, text

from app.database.connection import Base
from app.database.models import (
    SchemaMigration,
    AnalysisReview,
    OutboundCall,
    ResolutionTask,
    VoiceAnalysis,
    VoiceEvent,
    VoiceSession,
    VoiceTranscriptEntry,
    utcnow,
)

logger = logging.getLogger("recoverai.migrations")


def _m1_add_paid_amount(conn: Connection) -> None:
    cols = {c["name"] for c in inspect(conn).get_columns("invoices")}
    if "paid_amount_paise" not in cols:
        conn.execute(
            text("ALTER TABLE invoices ADD COLUMN paid_amount_paise INTEGER NOT NULL DEFAULT 0")
        )
    # Backfill (idempotent: only touches rows still at the default 0).
    conn.execute(
        text(
            "UPDATE invoices SET paid_amount_paise = amount_paise "
            "WHERE payment_status = 'PAID' AND paid_amount_paise = 0"
        )
    )
    # B1 did not record how much a partially paid invoice had received. To satisfy
    # 0 < paid < amount, assume half (B1 only ever contained synthetic demo data).
    res = conn.execute(
        text(
            "UPDATE invoices SET paid_amount_paise = amount_paise / 2 "
            "WHERE payment_status = 'PARTIALLY_PAID' AND paid_amount_paise = 0 "
            "AND amount_paise >= 2"
        )
    )
    if res.rowcount:
        logger.warning(
            "Migration 1: assumed 50%% paid for %s PARTIALLY_PAID invoice(s)", res.rowcount
        )


_INDEXES = {
    "ix_invoices_source": "invoices (source)",
    "ix_invoices_customer_name": "invoices (customer_name)",
    "ix_invoices_created_at": "invoices (created_at)",
    "ix_activity_logs_invoice_created": "activity_logs (invoice_id, created_at)",
    "ix_resolution_tasks_status": "resolution_tasks (status)",
}


def _m2_add_indexes(conn: Connection) -> None:
    for name, target in _INDEXES.items():
        conn.execute(text(f"CREATE INDEX IF NOT EXISTS {name} ON {target}"))


def _m3_voice_tables(conn: Connection) -> None:
    """Create the voice tables (and their indexes/constraints) if missing. Additive only."""
    for model in (VoiceSession, VoiceEvent, VoiceTranscriptEntry):  # FK-dependency order
        model.__table__.create(conn, checkfirst=True)


def _m4_voice_analyses(conn: Connection) -> None:
    """Create voice_analyses (and its indexes/constraints) if missing. Additive only."""
    VoiceAnalysis.__table__.create(conn, checkfirst=True)


def _m5_policy_reviews(conn: Connection) -> None:
    """B5: analysis_reviews table + traceability columns and duplicate-guard indexes on tasks.

    SQLite can ADD COLUMN with a REFERENCES clause (nullable, default NULL) but cannot add
    constraints to existing tables otherwise; the partial UNIQUE indexes provide the DB-level
    duplicate protection instead.
    """
    AnalysisReview.__table__.create(conn, checkfirst=True)
    cols = {c["name"] for c in inspect(conn).get_columns("resolution_tasks")}
    for name, ref in (("analysis_id", "voice_analyses"), ("review_id", "analysis_reviews"),
                      ("voice_session_id", "voice_sessions")):
        if name not in cols:
            conn.execute(text(f"ALTER TABLE resolution_tasks ADD COLUMN {name} VARCHAR(36) REFERENCES {ref} (id)"))
    conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS uq_tasks_analysis_id ON resolution_tasks (analysis_id) "
                      "WHERE analysis_id IS NOT NULL"))
    conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS uq_tasks_review_id ON resolution_tasks (review_id) "
                      "WHERE review_id IS NOT NULL"))
    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_resolution_tasks_voice_session_id "
                      "ON resolution_tasks (voice_session_id)"))


def _m6_outbound_calls(conn: Connection) -> None:
    """B6: outbound_calls table (additive; nothing existing is altered)."""
    OutboundCall.__table__.create(conn, checkfirst=True)


def _m7_language_columns(conn: Connection) -> None:
    """B7: nullable language columns. Additive; existing rows keep NULL (== English)."""
    wanted = {
        "voice_sessions": [("language_code", "VARCHAR(10)"), ("served_stt_provider", "VARCHAR(50)"),
                           ("served_stt_model", "VARCHAR(80)"), ("served_tts_model", "VARCHAR(80)"),
                           ("served_tts_speaker", "VARCHAR(80)")],
        "voice_transcript_entries": [("detected_language_code", "VARCHAR(10)"), ("language_probability", "FLOAT")],
        "outbound_calls": [("language_code", "VARCHAR(10)")],
    }
    for table, columns in wanted.items():
        existing = {c["name"] for c in inspect(conn).get_columns(table)}
        for name, ddl in columns:
            if name not in existing:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))


MIGRATIONS: list[tuple[int, str, Callable[[Connection], None]]] = [
    (1, "add_invoice_paid_amount_paise", _m1_add_paid_amount),
    (2, "add_b2_indexes", _m2_add_indexes),
    (3, "add_voice_tables", _m3_voice_tables),
    (4, "add_voice_analyses", _m4_voice_analyses),
    (5, "add_policy_reviews_and_task_links", _m5_policy_reviews),
    (6, "add_outbound_calls", _m6_outbound_calls),
    (7, "add_language_columns", _m7_language_columns),
]


def initialise_schema(engine: Engine) -> None:
    fresh = not inspect(engine).has_table("invoices")
    Base.metadata.create_all(engine)  # creates only missing tables
    with engine.begin() as conn:
        applied = {r[0] for r in conn.execute(text("SELECT version FROM schema_migrations"))}
        for version, name, fn in MIGRATIONS:
            if version in applied:
                continue
            if not fresh:
                logger.info("Applying migration %s: %s", version, name)
                fn(conn)
            conn.execute(
                SchemaMigration.__table__.insert().values(
                    version=version, name=name, applied_at=utcnow()
                )
            )

"""Migration 3 tested against a copy of the B2 schema (all tables except voice_*)."""
import tempfile
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from app.database.connection import Base, create_db_engine, init_db
from app.database.migrations import MIGRATIONS
from app.database.models import SchemaMigration, utcnow

VOICE = {"voice_sessions", "voice_events", "voice_transcript_entries"}
LATER = VOICE | {"voice_analyses", "analysis_reviews", "resolution_tasks"}

# B5 added columns to resolution_tasks that reference later tables, so old-schema fixtures must
# create that table from its historical DDL instead of the current metadata.
LEGACY_TASKS_DDL = [
    "CREATE TABLE resolution_tasks (id VARCHAR(36) NOT NULL PRIMARY KEY, invoice_id VARCHAR(36) NOT NULL "
    "REFERENCES invoices (id), title VARCHAR(200) NOT NULL, description TEXT, task_type VARCHAR(40) NOT NULL, "
    "priority VARCHAR(10) NOT NULL, status VARCHAR(20) NOT NULL, assigned_to VARCHAR(200), due_at DATETIME, "
    "requires_approval BOOLEAN NOT NULL, created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL)",
    "CREATE INDEX ix_resolution_tasks_invoice_id ON resolution_tasks (invoice_id)",
    "CREATE INDEX ix_resolution_tasks_status ON resolution_tasks (status)",
]


@pytest.fixture()
def b2_engine():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        engine = create_db_engine(f"sqlite:///{(Path(tmp) / 'b2.db').as_posix()}")
        tables = [t for t in Base.metadata.sorted_tables if t.name not in LATER]
        Base.metadata.create_all(engine, tables=tables)
        with engine.begin() as c:
            for ddl in LEGACY_TASKS_DDL:
                c.execute(text(ddl))
            for v, name in ((1, "add_invoice_paid_amount_paise"), (2, "add_b2_indexes")):
                c.execute(SchemaMigration.__table__.insert().values(version=v, name=name, applied_at=utcnow()))
            c.execute(text("INSERT INTO invoices (id, invoice_number, customer_name, amount_paise, paid_amount_paise,"
                           " currency, invoice_date, due_date, payment_status, workflow_status, source, is_demo,"
                           " created_at, updated_at) VALUES ('i1','INV-1','C',1000,0,'INR','2026-01-01','2026-02-01',"
                           "'UNPAID','NOT_STARTED','CSV',0,'2026-12-01 00:00:00','2026-12-01 00:00:00')"))
            c.execute(text("INSERT INTO resolution_tasks (id, invoice_id, title, task_type, priority, status,"
                           " requires_approval, created_at, updated_at) VALUES ('t1','i1','T','MANUAL_REVIEW','LOW',"
                           "'OPEN',0,'2026-12-01 00:00:00','2026-12-01 00:00:00')"))
            c.execute(text("INSERT INTO activity_logs (id, invoice_id, event_type, description, created_at)"
                           " VALUES ('a1','i1','INVOICE_IMPORTED','d','2026-12-01 00:00:00')"))
        assert not VOICE & set(inspect(engine).get_table_names())
        yield engine
        engine.dispose()


def count(engine, table):
    with engine.connect() as c:
        return c.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar()


def test_b2_database_upgrades_with_data_intact(b2_engine):
    init_db(b2_engine)
    assert VOICE <= set(inspect(b2_engine).get_table_names())
    assert (count(b2_engine, "invoices"), count(b2_engine, "resolution_tasks"), count(b2_engine, "activity_logs")) == (1, 1, 1)
    with b2_engine.connect() as c:
        assert c.execute(text("SELECT customer_name, amount_paise FROM invoices")).one() == ("C", 1000)
        versions = [r[0] for r in c.execute(text("SELECT version FROM schema_migrations ORDER BY version"))]
    assert versions == [m[0] for m in MIGRATIONS] and 3 in versions


def test_repeat_startup_is_safe(b2_engine):
    init_db(b2_engine)
    init_db(b2_engine)
    init_db(b2_engine)
    assert count(b2_engine, "schema_migrations") == len(MIGRATIONS)
    assert count(b2_engine, "invoices") == 1


def test_voice_indexes_and_constraints_exist(b2_engine):
    init_db(b2_engine)
    insp = inspect(b2_engine)
    names = lambda t: {i["name"] for i in insp.get_indexes(t)}  # noqa: E731
    assert {"ix_voice_sessions_invoice_id", "ix_voice_sessions_status"} <= names("voice_sessions")
    assert {"ix_voice_events_voice_session_id", "ix_voice_events_room_name"} <= names("voice_events")
    assert {"ix_voice_transcript_entries_voice_session_id", "ix_voice_transcript_entries_created_at"} <= names(
        "voice_transcript_entries")
    uniques = {u["name"]: u["column_names"] for u in insp.get_unique_constraints("voice_transcript_entries")}
    assert uniques["uq_transcript_session_client_entry"] == ["voice_session_id", "client_entry_id"]
    # unique indexes backing the spec'd UNIQUE columns
    flat = [tuple(u["column_names"]) for t in ("voice_sessions", "voice_events")
            for u in insp.get_unique_constraints(t)]
    for col in ("client_request_id", "room_name", "participant_identity", "deduplication_key"):
        assert (col,) in flat, col
    cols = {c["name"] for c in insp.get_columns("voice_sessions")}
    assert "token" not in cols and not any("token" in c for c in cols)


def test_foreign_keys_enforced_after_migration(b2_engine):
    init_db(b2_engine)
    with pytest.raises(IntegrityError):
        with b2_engine.begin() as c:
            c.execute(text("INSERT INTO voice_sessions (id, invoice_id, provider, client_request_id,"
                           " participant_identity, participant_name, status, created_at, updated_at)"
                           " VALUES ('v1','missing','HEYKOALA','k','p','n','CREATING','2026-12-01 00:00:00','2026-12-01 00:00:00')"))
    with b2_engine.begin() as c:
        c.execute(text("INSERT INTO voice_sessions (id, invoice_id, provider, client_request_id,"
                       " participant_identity, participant_name, status, created_at, updated_at)"
                       " VALUES ('v1','i1','HEYKOALA','k','p','n','CREATING','2026-12-01 00:00:00','2026-12-01 00:00:00')"))
    with pytest.raises(IntegrityError):
        with b2_engine.begin() as c:
            c.execute(text("INSERT INTO voice_transcript_entries (id, voice_session_id, client_entry_id, sequence,"
                           " speaker, text, is_final, created_at) VALUES ('e1','nope','c',1,'user','t',1,'2026-12-01 00:00:00')"))

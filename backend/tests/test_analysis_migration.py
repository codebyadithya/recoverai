"""Migration 4 tested against a copy of the B3 schema (everything except voice_analyses)."""
import tempfile
from pathlib import Path

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from app.database.connection import Base, create_db_engine, init_db
from app.database.migrations import MIGRATIONS
from app.database.models import SchemaMigration, utcnow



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
def b3_engine():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        engine = create_db_engine(f"sqlite:///{(Path(tmp) / 'b3.db').as_posix()}")
        Base.metadata.create_all(engine, tables=[t for t in Base.metadata.sorted_tables
                                                 if t.name not in ("voice_analyses", "analysis_reviews", "resolution_tasks")])
        with engine.begin() as c:
            for ddl in LEGACY_TASKS_DDL:
                c.execute(text(ddl))
            for v, name in ((1, "a"), (2, "b"), (3, "add_voice_tables")):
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
            c.execute(text("INSERT INTO voice_sessions (id, invoice_id, provider, client_request_id, participant_identity,"
                           " participant_name, status, created_at, updated_at) VALUES ('v1','i1','HEYKOALA','k1','p1','n',"
                           "'ENDED','2026-12-01 00:00:00','2026-12-01 00:00:00')"))
            c.execute(text("INSERT INTO voice_transcript_entries (id, voice_session_id, client_entry_id, sequence, speaker,"
                           " text, is_final, created_at) VALUES ('e1','v1','c1',1,'user','hello',1,'2026-12-01 00:00:00')"))
        assert "voice_analyses" not in inspect(engine).get_table_names()
        yield engine
        engine.dispose()


def count(e, t):
    with e.connect() as c:
        return c.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar()


def test_b3_upgrades_with_all_data_intact(b3_engine):
    init_db(b3_engine)
    assert "voice_analyses" in inspect(b3_engine).get_table_names()
    for t in ("invoices", "resolution_tasks", "activity_logs", "voice_sessions", "voice_transcript_entries"):
        assert count(b3_engine, t) == 1, t
    with b3_engine.connect() as c:
        assert [r[0] for r in c.execute(text("SELECT version FROM schema_migrations ORDER BY version"))] == [m[0] for m in MIGRATIONS]
        assert c.execute(text("SELECT text FROM voice_transcript_entries")).scalar() == "hello"
    assert 4 in [m[0] for m in MIGRATIONS]  # B4's migration is still registered (later ones may follow)


def test_repeat_startup_safe(b3_engine):
    for _ in range(3):
        init_db(b3_engine)
    assert count(b3_engine, "schema_migrations") == len(MIGRATIONS) and count(b3_engine, "invoices") == 1


def test_indexes_unique_key_and_foreign_keys(b3_engine):
    init_db(b3_engine)
    insp = inspect(b3_engine)
    names = {i["name"] for i in insp.get_indexes("voice_analyses")}
    assert {"ix_voice_analyses_invoice_id", "ix_voice_analyses_voice_session_id",
            "ix_voice_analyses_status", "ix_voice_analyses_created_at"} <= names
    assert ["idempotency_key"] in [u["column_names"] for u in insp.get_unique_constraints("voice_analyses")]
    cols = {c["name"] for c in insp.get_columns("voice_analyses")}
    assert {"result_json", "transcript_hash", "provider_gateway", "requested_model", "reported_model",
            "provider_response_id", "prompt_version", "schema_version", "input_tokens", "output_tokens",
            "total_tokens", "latency_ms", "error_code", "completed_at"} <= cols

    row = ("INSERT INTO voice_analyses (id, invoice_id, voice_session_id, status, idempotency_key, provider_gateway,"
           " requested_model, prompt_version, schema_version, transcript_hash, created_at) VALUES "
           "('{id}','{inv}','{ses}','PROCESSING','{key}','FORGEX_OPENROUTER','m','1','1','h','2026-12-01 00:00:00')")
    with b3_engine.begin() as c:
        c.execute(text(row.format(id="a1", inv="i1", ses="v1", key="k-1")))
    with pytest.raises(IntegrityError):  # duplicate idempotency key
        with b3_engine.begin() as c:
            c.execute(text(row.format(id="a2", inv="i1", ses="v1", key="k-1")))
    with pytest.raises(IntegrityError):  # unknown session
        with b3_engine.begin() as c:
            c.execute(text(row.format(id="a3", inv="i1", ses="nope", key="k-2")))
    with pytest.raises(IntegrityError):  # unknown invoice
        with b3_engine.begin() as c:
            c.execute(text(row.format(id="a4", inv="nope", ses="v1", key="k-3")))

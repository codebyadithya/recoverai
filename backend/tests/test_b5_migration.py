"""Migration 5 against a populated copy of the B4 schema.

B4's resolution_tasks table (no analysis_id / review_id / voice_session_id) is written out by hand;
every other table comes from the current metadata (unchanged since B4).
"""
import tempfile
from pathlib import Path

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from app.database.connection import Base, create_db_engine, init_db
from app.database.migrations import MIGRATIONS
from app.database.models import SchemaMigration, utcnow

B4_TASKS_DDL = """
CREATE TABLE resolution_tasks (
    id VARCHAR(36) NOT NULL PRIMARY KEY,
    invoice_id VARCHAR(36) NOT NULL REFERENCES invoices (id),
    title VARCHAR(200) NOT NULL, description TEXT,
    task_type VARCHAR(40) NOT NULL, priority VARCHAR(10) NOT NULL, status VARCHAR(20) NOT NULL,
    assigned_to VARCHAR(200), due_at DATETIME, requires_approval BOOLEAN NOT NULL,
    created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL
);
CREATE INDEX ix_resolution_tasks_invoice_id ON resolution_tasks (invoice_id);
CREATE INDEX ix_resolution_tasks_status ON resolution_tasks (status);
"""
LATER = {"resolution_tasks", "analysis_reviews"}


@pytest.fixture()
def b4_engine():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        engine = create_db_engine(f"sqlite:///{(Path(tmp) / 'b4.db').as_posix()}")
        Base.metadata.create_all(engine, tables=[t for t in Base.metadata.sorted_tables if t.name not in LATER])
        with engine.begin() as c:
            for stmt in B4_TASKS_DDL.strip().split(";\n"):
                if stmt.strip():
                    c.execute(text(stmt))
            for v in range(1, 5):
                c.execute(SchemaMigration.__table__.insert().values(version=v, name=f"m{v}", applied_at=utcnow()))
            ts = "'2026-12-01 00:00:00'"
            c.execute(text("INSERT INTO invoices (id, invoice_number, customer_name, amount_paise, paid_amount_paise,"
                           " currency, invoice_date, due_date, payment_status, workflow_status, source, is_demo,"
                           f" created_at, updated_at) VALUES ('i1','INV-1','C',1000,0,'INR','2026-01-01','2026-02-01',"
                           f"'UNPAID','NOT_STARTED','CSV',0,{ts},{ts})"))
            c.execute(text("INSERT INTO resolution_tasks (id, invoice_id, title, task_type, priority, status,"
                           f" requires_approval, created_at, updated_at) VALUES ('t1','i1','Old task','MANUAL_REVIEW','LOW','OPEN',0,{ts},{ts})"))
            c.execute(text(f"INSERT INTO activity_logs (id, invoice_id, event_type, description, created_at) VALUES ('a1','i1','INVOICE_IMPORTED','d',{ts})"))
            c.execute(text("INSERT INTO voice_sessions (id, invoice_id, provider, client_request_id, participant_identity,"
                           f" participant_name, status, created_at, updated_at) VALUES ('v1','i1','HEYKOALA','k1','p1','n','ENDED',{ts},{ts})"))
            c.execute(text("INSERT INTO voice_transcript_entries (id, voice_session_id, client_entry_id, sequence, speaker,"
                           f" text, is_final, created_at) VALUES ('e1','v1','c1',1,'user','hello',1,{ts})"))
            c.execute(text("INSERT INTO voice_analyses (id, invoice_id, voice_session_id, status, idempotency_key,"
                           " provider_gateway, requested_model, prompt_version, schema_version, transcript_hash, result_json,"
                           f" created_at) VALUES ('an1','i1','v1','COMPLETED','key-0001','FORGEX_OPENROUTER','m','1','1','h','{{\"x\": 1}}',{ts})"))
        assert "analysis_reviews" not in inspect(engine).get_table_names()
        assert "analysis_id" not in {c["name"] for c in inspect(engine).get_columns("resolution_tasks")}
        yield engine
        engine.dispose()


def count(e, t):
    with e.connect() as c:
        return c.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar()


def test_b4_database_upgrades_and_every_row_is_preserved(b4_engine):
    init_db(b4_engine)
    for table in ("invoices", "resolution_tasks", "activity_logs", "voice_sessions", "voice_transcript_entries",
                  "voice_analyses"):
        assert count(b4_engine, table) == 1, table
    with b4_engine.connect() as c:
        row = c.execute(text("SELECT title, analysis_id, review_id, voice_session_id FROM resolution_tasks")).one()
        assert row == ("Old task", None, None, None)  # old task untouched, new links empty
        assert c.execute(text("SELECT amount_paise, payment_status FROM invoices")).one() == (1000, "UNPAID")
        assert c.execute(text("SELECT text FROM voice_transcript_entries")).scalar() == "hello"
        assert c.execute(text("SELECT status FROM voice_analyses")).scalar() == "COMPLETED"
        assert [r[0] for r in c.execute(text("SELECT version FROM schema_migrations ORDER BY version"))] == [m[0] for m in MIGRATIONS]
    assert 5 in [m[0] for m in MIGRATIONS]  # B5 migration still registered (later ones may follow)


def test_repeat_startup_is_safe(b4_engine):
    for _ in range(3):
        init_db(b4_engine)
    assert count(b4_engine, "schema_migrations") == len(MIGRATIONS) and count(b4_engine, "resolution_tasks") == 1


def test_new_columns_indexes_and_constraints(b4_engine):
    init_db(b4_engine)
    insp = inspect(b4_engine)
    assert {"analysis_id", "review_id", "voice_session_id"} <= {c["name"] for c in insp.get_columns("resolution_tasks")}
    task_idx = {i["name"]: i for i in insp.get_indexes("resolution_tasks")}
    assert task_idx["uq_tasks_analysis_id"]["unique"] and task_idx["uq_tasks_review_id"]["unique"]
    assert "ix_resolution_tasks_voice_session_id" in task_idx
    rev_idx = {i["name"]: i for i in insp.get_indexes("analysis_reviews")}
    assert {"uq_reviews_one_terminal_per_analysis", "uq_reviews_one_manual_per_analysis",
            "ix_analysis_reviews_analysis_id", "ix_analysis_reviews_invoice_id", "ix_analysis_reviews_status"} <= set(rev_idx)
    assert ["idempotency_key"] in [u["column_names"] for u in insp.get_unique_constraints("analysis_reviews")]


def test_duplicate_guards_and_foreign_keys_work_after_migration(b4_engine):
    init_db(b4_engine)
    ts = "'2026-12-01 00:00:00'"
    task = ("INSERT INTO resolution_tasks (id, invoice_id, title, task_type, priority, status, requires_approval,"
            " analysis_id, created_at, updated_at) VALUES ('{id}','i1','T','MANUAL_REVIEW','LOW','OPEN',0,{an}," + ts + "," + ts + ")")
    with b4_engine.begin() as c:
        c.execute(text(task.format(id="n1", an="'an1'")))
        c.execute(text(task.format(id="n2", an="NULL")))  # many manual tasks (NULL analysis) remain allowed
        c.execute(text(task.format(id="n3", an="NULL")))
    with pytest.raises(IntegrityError):  # second task for the same analysis
        with b4_engine.begin() as c:
            c.execute(text(task.format(id="n4", an="'an1'")))
    with pytest.raises(IntegrityError):  # unknown analysis
        with b4_engine.begin() as c:
            c.execute(text(task.format(id="n5", an="'missing'")))
    review = ("INSERT INTO analysis_reviews (id, analysis_id, invoice_id, decision, status, idempotency_key,"
              " policy_version, policy_status, policy_snapshot, created_at, decided_at) VALUES "
              "('{id}','an1','i1','{d}','{s}','{k}','1','ALLOWED','{{}}'," + ts + "," + ts + ")")
    with b4_engine.begin() as c:
        c.execute(text(review.format(id="r1", d="REQUEST_MANUAL_REVIEW", s="MANUAL_REVIEW_REQUIRED", k="k-1")))
        c.execute(text(review.format(id="r2", d="APPROVE", s="APPROVED", k="k-2")))
    with pytest.raises(IntegrityError):  # a second terminal decision
        with b4_engine.begin() as c:
            c.execute(text(review.format(id="r3", d="REJECT", s="REJECTED", k="k-3")))
    with pytest.raises(IntegrityError):  # duplicate idempotency key
        with b4_engine.begin() as c:
            c.execute(text(review.format(id="r4", d="REQUEST_MANUAL_REVIEW", s="MANUAL_REVIEW_REQUIRED", k="k-1")))
    with pytest.raises(IntegrityError):  # invalid status value
        with b4_engine.begin() as c:
            c.execute(text(review.format(id="r5", d="APPROVE", s="PENDING", k="k-5")))


def test_old_tasks_still_work_through_the_api(b4_engine):
    from fastapi.testclient import TestClient
    from app.core.config import Settings
    from app.main import create_app

    url = str(b4_engine.url)
    with TestClient(create_app(Settings(_env_file=None, database_url=url))) as c:
        items = c.get("/api/tasks").json()["items"]
        assert [t["title"] for t in items] == ["Old task"] and items[0]["analysis_id"] is None
        assert c.patch("/api/tasks/t1", json={"status": "IN_PROGRESS"}).json()["status"] == "IN_PROGRESS"

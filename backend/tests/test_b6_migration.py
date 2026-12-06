"""Migration 6 against a populated copy of the B5 schema (every table except outbound_calls)."""
import tempfile
from pathlib import Path

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from app.database.connection import Base, create_db_engine, init_db
from app.database.migrations import MIGRATIONS
from app.database.models import SchemaMigration, utcnow

TS = "'2026-12-01 00:00:00'"


@pytest.fixture()
def b5_engine():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        engine = create_db_engine(f"sqlite:///{(Path(tmp) / 'b5.db').as_posix()}")
        Base.metadata.create_all(engine, tables=[t for t in Base.metadata.sorted_tables if t.name != "outbound_calls"])
        with engine.begin() as c:
            for v in range(1, 6):
                c.execute(SchemaMigration.__table__.insert().values(version=v, name=f"m{v}", applied_at=utcnow()))
            c.execute(text("INSERT INTO invoices (id, invoice_number, customer_name, amount_paise, paid_amount_paise,"
                           " currency, invoice_date, due_date, payment_status, workflow_status, source, is_demo,"
                           f" created_at, updated_at) VALUES ('i1','INV-1','C',1000,0,'INR','2026-01-01','2026-02-01','UNPAID','NOT_STARTED','CSV',0,{TS},{TS})"))
            c.execute(text("INSERT INTO voice_sessions (id, invoice_id, provider, client_request_id, participant_identity,"
                           f" participant_name, status, created_at, updated_at) VALUES ('v1','i1','HEYKOALA','k1','p1','n','ENDED',{TS},{TS})"))
            c.execute(text("INSERT INTO resolution_tasks (id, invoice_id, title, task_type, priority, status, requires_approval,"
                           f" created_at, updated_at) VALUES ('t1','i1','Old','MANUAL_REVIEW','LOW','OPEN',0,{TS},{TS})"))
            c.execute(text(f"INSERT INTO activity_logs (id, invoice_id, event_type, description, created_at) VALUES ('a1','i1','X','d',{TS})"))
        assert "outbound_calls" not in inspect(engine).get_table_names()
        yield engine
        engine.dispose()


def count(e, t):
    with e.connect() as c:
        return c.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar()


def test_b5_database_upgrades_with_every_row_preserved(b5_engine):
    init_db(b5_engine)
    assert "outbound_calls" in inspect(b5_engine).get_table_names()
    for t in ("invoices", "voice_sessions", "resolution_tasks", "activity_logs"):
        assert count(b5_engine, t) == 1, t
    with b5_engine.connect() as c:
        assert [r[0] for r in c.execute(text("SELECT version FROM schema_migrations ORDER BY version"))] == [m[0] for m in MIGRATIONS]
    assert 6 in [m[0] for m in MIGRATIONS]


def test_repeat_startup_is_safe(b5_engine):
    for _ in range(3):
        init_db(b5_engine)
    assert count(b5_engine, "schema_migrations") == len(MIGRATIONS) and count(b5_engine, "invoices") == 1


def test_constraints_and_indexes(b5_engine):
    init_db(b5_engine)
    insp = inspect(b5_engine)
    idx = {i["name"]: i for i in insp.get_indexes("outbound_calls")}
    assert idx["uq_outbound_one_live_per_destination"]["unique"]
    assert {"ix_outbound_calls_invoice_id", "ix_outbound_calls_state", "ix_outbound_calls_destination_number",
            "ix_outbound_calls_voice_session_id", "ix_outbound_calls_created_at"} <= set(idx)
    assert ["idempotency_key"] in [u["column_names"] for u in insp.get_unique_constraints("outbound_calls")]
    cols = {c["name"] for c in insp.get_columns("outbound_calls")}
    assert {"invoice_id", "voice_session_id", "destination_number", "from_number", "room_name", "participant_id",
            "sip_call_id", "dispatch_id", "idempotency_key", "state", "provider_response", "created_at",
            "updated_at"} <= cols
    row = ("INSERT INTO outbound_calls (id, invoice_id, idempotency_key, destination_number, from_number, state,"
           " created_at, updated_at) VALUES ('{id}','{inv}','{key}','{dest}','+918000000000','{state}'," + TS + "," + TS + ")")
    with b5_engine.begin() as c:
        c.execute(text(row.format(id="o1", inv="i1", key="k-1", dest="+919000000001", state="ACCEPTED")))
        c.execute(text(row.format(id="o2", inv="i1", key="k-2", dest="+919000000001", state="FAILED")))  # ended: allowed
        c.execute(text(row.format(id="o3", inv="i1", key="k-3", dest="+919000000001", state="COMPLETED")))
    with pytest.raises(IntegrityError):  # second LIVE record for the same number
        with b5_engine.begin() as c:
            c.execute(text(row.format(id="o4", inv="i1", key="k-4", dest="+919000000001", state="CREATED")))
    with pytest.raises(IntegrityError):  # duplicate idempotency key
        with b5_engine.begin() as c:
            c.execute(text(row.format(id="o5", inv="i1", key="k-1", dest="+919000000009", state="FAILED")))
    with pytest.raises(IntegrityError):  # unknown invoice
        with b5_engine.begin() as c:
            c.execute(text(row.format(id="o6", inv="nope", key="k-6", dest="+919000000008", state="FAILED")))
    with pytest.raises(IntegrityError):  # states are limited to the documented set (no RINGING/CONNECTED)
        with b5_engine.begin() as c:
            c.execute(text(row.format(id="o7", inv="i1", key="k-7", dest="+919000000007", state="RINGING")))
    with b5_engine.begin() as c:  # a finished call frees the number again
        c.execute(text("UPDATE outbound_calls SET state='COMPLETED' WHERE id='o1'"))
        c.execute(text(row.format(id="o8", inv="i1", key="k-8", dest="+919000000001", state="DISPATCHING")))

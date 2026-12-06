"""Migration 7 against a populated copy of the B6 schema (the eight B7 columns removed, rows inserted)."""
import tempfile
from pathlib import Path

import pytest
from sqlalchemy import inspect, text

from app.database.connection import Base, create_db_engine, init_db
from app.database.migrations import MIGRATIONS
from app.database.models import SchemaMigration, utcnow

B7_COLUMNS = {
    "voice_sessions": ["language_code", "served_stt_provider", "served_stt_model", "served_tts_model", "served_tts_speaker"],
    "voice_transcript_entries": ["detected_language_code", "language_probability"],
    "outbound_calls": ["language_code"],
}
TS = "'2026-12-01 00:00:00'"


@pytest.fixture()
def b6_engine():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        engine = create_db_engine(f"sqlite:///{(Path(tmp) / 'b6.db').as_posix()}")
        Base.metadata.create_all(engine)
        with engine.begin() as c:
            for table, cols in B7_COLUMNS.items():  # turn the current schema back into the B6 schema
                for col in cols:
                    c.execute(text(f"ALTER TABLE {table} DROP COLUMN {col}"))
            c.execute(text("DELETE FROM schema_migrations"))
            for v in range(1, 7):
                c.execute(SchemaMigration.__table__.insert().values(version=v, name=f"m{v}", applied_at=utcnow()))
            c.execute(text("INSERT INTO invoices (id, invoice_number, customer_name, amount_paise, paid_amount_paise,"
                           " currency, invoice_date, due_date, payment_status, workflow_status, source, is_demo,"
                           f" created_at, updated_at) VALUES ('i1','INV-1','C',1000,0,'INR','2026-01-01','2026-02-01','UNPAID','NOT_STARTED','CSV',0,{TS},{TS})"))
            c.execute(text("INSERT INTO voice_sessions (id, invoice_id, provider, client_request_id, participant_identity,"
                           f" participant_name, status, created_at, updated_at) VALUES ('v1','i1','HEYKOALA','k1','p1','n','ENDED',{TS},{TS})"))
            c.execute(text("INSERT INTO voice_transcript_entries (id, voice_session_id, client_entry_id, sequence, speaker,"
                           f" text, is_final, created_at) VALUES ('e1','v1','c1',1,'user','ನಮಸ್ಕಾರ',1,{TS})"))
            c.execute(text("INSERT INTO outbound_calls (id, invoice_id, voice_session_id, idempotency_key, destination_number,"
                           f" from_number, state, created_at, updated_at) VALUES ('o1','i1','v1','key-1','+919000000001','+918000000000','COMPLETED',{TS},{TS})"))
        names = {t: {c["name"] for c in inspect(engine).get_columns(t)} for t in B7_COLUMNS}
        assert not any(set(cols) & names[t] for t, cols in B7_COLUMNS.items())
        yield engine
        engine.dispose()


def test_b6_database_upgrades_and_every_row_is_preserved(b6_engine):
    init_db(b6_engine)
    insp = inspect(b6_engine)
    for table, cols in B7_COLUMNS.items():
        assert set(cols) <= {c["name"] for c in insp.get_columns(table)}, table
    with b6_engine.connect() as c:
        assert c.execute(text("SELECT COUNT(*) FROM invoices")).scalar() == 1
        # pre-B7 rows keep NULL language (== English) and their original data
        assert c.execute(text("SELECT language_code, served_stt_model, status FROM voice_sessions")).one() == (None, None, "ENDED")
        assert c.execute(text("SELECT text, detected_language_code, language_probability FROM voice_transcript_entries")).one() == ("ನಮಸ್ಕಾರ", None, None)
        assert c.execute(text("SELECT language_code, state, idempotency_key FROM outbound_calls")).one() == (None, "COMPLETED", "key-1")
        assert [r[0] for r in c.execute(text("SELECT version FROM schema_migrations ORDER BY version"))] == [m[0] for m in MIGRATIONS]
    assert 7 in [m[0] for m in MIGRATIONS]


def test_repeat_startup_is_safe(b6_engine):
    for _ in range(3):
        init_db(b6_engine)
    with b6_engine.connect() as c:
        assert c.execute(text("SELECT COUNT(*) FROM schema_migrations")).scalar() == len(MIGRATIONS)
        assert c.execute(text("SELECT COUNT(*) FROM voice_transcript_entries")).scalar() == 1


def test_existing_constraints_survive_the_upgrade(b6_engine):
    from sqlalchemy.exc import IntegrityError
    init_db(b6_engine)
    with pytest.raises(IntegrityError):  # outbound idempotency key still unique
        with b6_engine.begin() as c:
            c.execute(text("INSERT INTO outbound_calls (id, invoice_id, idempotency_key, destination_number, from_number, state,"
                           f" created_at, updated_at) VALUES ('o2','i1','key-1','+919000000002','+918000000000','FAILED',{TS},{TS})"))
    with pytest.raises(IntegrityError):  # one LIVE call per destination (partial unique index) still enforced
        with b6_engine.begin() as c:
            c.execute(text("INSERT INTO outbound_calls (id, invoice_id, idempotency_key, destination_number, from_number, state,"
                           f" created_at, updated_at) VALUES ('o3','i1','key-3','+919000000009','+918000000000','ACCEPTED',{TS},{TS})"))
            c.execute(text("INSERT INTO outbound_calls (id, invoice_id, idempotency_key, destination_number, from_number, state,"
                           f" created_at, updated_at) VALUES ('o4','i1','key-4','+919000000009','+918000000000','CREATED',{TS},{TS})"))


def test_upgraded_database_serves_old_and_new_rows_through_the_api(b6_engine):
    from fastapi.testclient import TestClient
    from app.core.config import Settings
    from app.main import create_app

    with TestClient(create_app(Settings(_env_file=None, database_url=str(b6_engine.url)))) as c:
        assert c.get("/api/voice/sessions/v1").json()["language_code"] is None
        assert c.get("/api/voice/sessions/v1/transcript").json()["items"][0]["text"] == "ನಮಸ್ಕಾರ"
        assert c.get("/api/outbound/calls/o1").json()["language_code"] is None

"""Migration tests run against a hand-written copy of the original B1 schema."""
import sqlite3
import tempfile
from pathlib import Path

import pytest
from sqlalchemy import inspect, text

from app.database.connection import create_db_engine, init_db
from app.database.migrations import MIGRATIONS

B1_SCHEMA = """
CREATE TABLE invoices (
    id VARCHAR(36) NOT NULL PRIMARY KEY,
    invoice_number VARCHAR(64) NOT NULL,
    customer_name VARCHAR(200) NOT NULL,
    contact_name VARCHAR(200), contact_email VARCHAR(254), contact_phone VARCHAR(32),
    amount_paise INTEGER NOT NULL,
    currency VARCHAR(3) NOT NULL,
    invoice_date DATE NOT NULL, due_date DATE NOT NULL,
    payment_status VARCHAR(20) NOT NULL, workflow_status VARCHAR(20) NOT NULL,
    blocker_type VARCHAR(30), source VARCHAR(10) NOT NULL,
    is_demo BOOLEAN NOT NULL,
    created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL,
    CONSTRAINT ck_invoices_amount_positive CHECK (amount_paise > 0)
);
CREATE UNIQUE INDEX ix_invoices_invoice_number ON invoices (invoice_number);
CREATE INDEX ix_invoices_due_date ON invoices (due_date);
CREATE TABLE resolution_tasks (
    id VARCHAR(36) NOT NULL PRIMARY KEY,
    invoice_id VARCHAR(36) NOT NULL REFERENCES invoices (id),
    title VARCHAR(200) NOT NULL, description TEXT,
    task_type VARCHAR(40) NOT NULL, priority VARCHAR(10) NOT NULL, status VARCHAR(20) NOT NULL,
    assigned_to VARCHAR(200), due_at DATETIME, requires_approval BOOLEAN NOT NULL,
    created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL
);
CREATE TABLE activity_logs (
    id VARCHAR(36) NOT NULL PRIMARY KEY,
    invoice_id VARCHAR(36) NOT NULL REFERENCES invoices (id),
    event_type VARCHAR(50) NOT NULL, description TEXT NOT NULL, metadata JSON,
    created_at DATETIME NOT NULL
);
"""

ROWS = [  # (id, number, amount, status)
    ("id-unpaid", "INV-U", 1000000, "UNPAID"),
    ("id-paid", "INV-P", 3300000, "PAID"),
    ("id-part", "INV-H", 4200000, "PARTIALLY_PAID"),
    ("id-canc", "INV-C", 500000, "CANCELLED"),
]


@pytest.fixture()
def b1_db_url():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        path = Path(tmp) / "b1.db"
        con = sqlite3.connect(path)
        con.executescript(B1_SCHEMA)
        for id_, num, amt, st in ROWS:
            con.execute(
                "INSERT INTO invoices VALUES (?,?,?,NULL,NULL,NULL,?,'INR','2026-10-01','2026-11-01',?,'NOT_STARTED',NULL,'DEMO',1,'2026-12-01 00:00:00','2026-12-01 00:00:00')",
                (id_, num, "Cust " + num, amt, st),
            )
        con.execute("INSERT INTO activity_logs VALUES ('a1','id-unpaid','INVOICE_SEEDED','d',NULL,'2026-12-01 00:00:00')")
        con.commit()
        con.close()
        yield f"sqlite:///{path.as_posix()}"


def rows(engine):
    with engine.connect() as c:
        return {r[0]: r[1:] for r in c.execute(text(
            "SELECT invoice_number, amount_paise, paid_amount_paise, payment_status FROM invoices"))}


def test_b1_database_upgraded_without_data_loss(b1_db_url):
    engine = create_db_engine(b1_db_url)
    init_db(engine)
    r = rows(engine)
    assert len(r) == 4
    assert r["INV-U"] == (1000000, 0, "UNPAID")
    assert r["INV-P"] == (3300000, 3300000, "PAID")            # consistent paid amount
    assert r["INV-H"] == (4200000, 2100000, "PARTIALLY_PAID")  # 0 < paid < amount
    assert r["INV-C"] == (500000, 0, "CANCELLED")
    with engine.connect() as c:
        assert c.execute(text("SELECT COUNT(*) FROM activity_logs")).scalar() == 1  # history kept
        applied = [x[0] for x in c.execute(text("SELECT version FROM schema_migrations ORDER BY version"))]
    assert applied == [m[0] for m in MIGRATIONS]
    names = {i["name"] for i in inspect(engine).get_indexes("invoices")}
    assert {"ix_invoices_source", "ix_invoices_created_at", "ix_invoices_customer_name"} <= names
    engine.dispose()


def test_migration_is_repeatable(b1_db_url):
    engine = create_db_engine(b1_db_url)
    init_db(engine)
    before = rows(engine)
    init_db(engine)
    init_db(engine)
    assert rows(engine) == before
    with engine.connect() as c:
        assert c.execute(text("SELECT COUNT(*) FROM schema_migrations")).scalar() == len(MIGRATIONS)
    engine.dispose()


def test_partial_failure_recovery_is_idempotent(b1_db_url):
    """Column already added but migration not stamped (simulated crash) -> safe rerun."""
    engine = create_db_engine(b1_db_url)
    with engine.begin() as c:
        c.execute(text("ALTER TABLE invoices ADD COLUMN paid_amount_paise INTEGER NOT NULL DEFAULT 0"))
    init_db(engine)
    assert rows(engine)["INV-P"][1] == 3300000
    engine.dispose()


def test_upgraded_db_works_through_api(b1_db_url):
    from fastapi.testclient import TestClient

    from app.core.config import Settings
    from app.main import create_app

    with TestClient(create_app(Settings(_env_file=None, database_url=b1_db_url))) as c:
        body = c.get("/api/invoices").json()
        assert body["total"] == 4
        by = {i["invoice_number"]: i for i in body["items"]}
        assert by["INV-H"]["balance_due_paise"] == 2100000
        assert by["INV-P"]["balance_due_paise"] == 0
        assert c.get("/api/dashboard/summary").status_code == 200


def test_new_database_gets_full_schema_and_constraints(client, db):
    insp = inspect(client.app.state.engine)
    assert "paid_amount_paise" in {c["name"] for c in insp.get_columns("invoices")}
    assert {"schema_migrations", "invoices", "resolution_tasks", "activity_logs"} <= set(insp.get_table_names())
    with client.app.state.engine.connect() as c:
        assert c.execute(text("SELECT COUNT(*) FROM schema_migrations")).scalar() == len(MIGRATIONS)
    names = {i["name"] for i in insp.get_indexes("invoices")}
    assert {"ix_invoices_source", "ix_invoices_created_at", "ix_invoices_customer_name",
            "ix_invoices_due_date", "ix_invoices_payment_status"} <= names
    assert "ix_activity_logs_invoice_created" in {i["name"] for i in insp.get_indexes("activity_logs")}


@pytest.mark.parametrize(
    "status,amount,paid",
    [("UNPAID", 100, 5), ("PARTIALLY_PAID", 100, 0), ("PARTIALLY_PAID", 100, 100),
     ("PAID", 100, 50), ("UNPAID", 100, -1), ("CANCELLED", 100, 101)],
)
def test_db_constraints_reject_inconsistent_payment_state(make_invoice, status, amount, paid):
    from sqlalchemy.exc import IntegrityError

    with pytest.raises(IntegrityError):
        make_invoice(payment_status=status, amount_paise=amount, paid_amount_paise=paid)


def test_cancelled_keeps_payment_info(make_invoice):
    inv = make_invoice(payment_status="CANCELLED", amount_paise=100, paid_amount_paise=40)
    assert inv.paid_amount_paise == 40

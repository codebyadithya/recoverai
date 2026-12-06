from datetime import datetime, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.database.models import ActivityLog, Invoice, ResolutionTask


def _first_invoice(client):
    return client.get("/api/invoices").json()["items"][0]


def _payload(invoice_id, **over):
    p = {"invoice_id": invoice_id, "title": "Send PO copy", "task_type": "VERIFY_AND_SEND_DOCUMENT"}
    p.update(over)
    return p


def test_create_and_list_task(seeded, db):
    inv = _first_invoice(seeded)
    r = seeded.post("/api/tasks", json=_payload(inv["id"], priority="HIGH", requires_approval=True))
    assert r.status_code == 201
    task = r.json()
    assert task["invoice_id"] == inv["id"]
    assert task["status"] == "OPEN" and task["priority"] == "HIGH"
    assert task["requires_approval"] is True
    assert task["created_at"].endswith("Z")

    listing = seeded.get("/api/tasks").json()
    assert listing["total"] == 1 and listing["limit"] == 50 and listing["offset"] == 0
    assert listing["items"][0]["id"] == task["id"]

    logs = db.scalars(select(ActivityLog).where(ActivityLog.event_type == "TASK_CREATED")).all()
    assert len(logs) == 1 and logs[0].invoice_id == inv["id"]
    assert logs[0].metadata_["task_id"] == task["id"]


def test_due_at_normalised_to_utc(seeded):
    inv = _first_invoice(seeded)
    r = seeded.post("/api/tasks", json=_payload(inv["id"], due_at="2026-12-10T10:00:00+05:30"))
    assert r.json()["due_at"] == "2026-12-10T04:30:00Z"
    parsed = datetime.fromisoformat(r.json()["created_at"].replace("Z", "+00:00"))
    assert parsed.tzinfo is not None and parsed.utcoffset().total_seconds() == 0


def test_naive_due_at_rejected(seeded):
    inv = _first_invoice(seeded)
    r = seeded.post("/api/tasks", json=_payload(inv["id"], due_at="2026-12-10T10:00:00"))
    assert r.status_code == 422


def test_invalid_invoice_reference(client):
    r = client.post("/api/tasks", json=_payload("nope"))
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "INVOICE_NOT_FOUND"
    assert client.get("/api/tasks").json()["total"] == 0


@pytest.mark.parametrize(
    "over",
    [{"status": "DONE"}, {"priority": "CRITICAL"}, {"task_type": "NOPE"}, {"title": "  "}],
)
def test_invalid_task_fields(seeded, over):
    inv = _first_invoice(seeded)
    r = seeded.post("/api/tasks", json=_payload(inv["id"], **over))
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "VALIDATION_ERROR"


def test_task_pagination(seeded):
    inv = _first_invoice(seeded)
    for i in range(3):
        seeded.post("/api/tasks", json=_payload(inv["id"], title=f"T{i}"))
    p = seeded.get("/api/tasks?limit=2&offset=0").json()
    q = seeded.get("/api/tasks?limit=2&offset=2").json()
    assert p["total"] == 3 and len(p["items"]) == 2 and len(q["items"]) == 1
    assert {t["id"] for t in p["items"]}.isdisjoint(t["id"] for t in q["items"])


def test_multiple_tasks_per_invoice_and_persistence(seeded, db):
    inv = _first_invoice(seeded)
    for t in ("VERIFY_PAYMENT", "SCHEDULE_FOLLOW_UP"):
        assert seeded.post("/api/tasks", json=_payload(inv["id"], task_type=t)).status_code == 201
    invoice = db.get(Invoice, inv["id"])
    assert len(invoice.tasks) == 2
    assert all(t.invoice.id == inv["id"] for t in invoice.tasks)
    assert db.scalar(select(ActivityLog).where(ActivityLog.event_type == "INVOICE_SEEDED")) is not None


def test_foreign_key_enforced(db):
    db.add(
        ResolutionTask(
            invoice_id="missing", title="x", task_type="MANUAL_REVIEW",
            priority="LOW", status="OPEN",
        )
    )
    with pytest.raises(IntegrityError):
        db.commit()


def test_utc_roundtrip_in_database(db, seeded):
    inv = db.scalars(select(Invoice)).first()
    assert inv.created_at.tzinfo is not None
    assert inv.created_at.utcoffset().total_seconds() == 0
    assert abs((datetime.now(timezone.utc) - inv.created_at).total_seconds()) < 60

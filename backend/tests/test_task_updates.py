import json

import pytest
from sqlalchemy import select

from app.database.models import ActivityLog, Invoice
from tests.b5_helpers import make_analysis, review


@pytest.fixture()
def task(aclient, fake_model, voice_invoice):
    a = make_analysis(aclient, fake_model, voice_invoice.id)
    r = review(aclient, a["analysis_id"], comment="approved after checking the record")
    return r.json()["task"]


def patch(client, task_id, status, **extra):
    return client.patch(f"/api/tasks/{task_id}", json={"status": status, **extra})


def ledger(db, invoice_id):
    db.expire_all()
    i = db.get(Invoice, invoice_id)
    return i.payment_status, i.paid_amount_paise, i.amount_paise


def test_valid_progression_and_events(aclient, adb, task, voice_invoice):
    r = patch(aclient, task["id"], "IN_PROGRESS", updated_by="Asha")
    assert r.status_code == 200 and r.json()["status"] == "IN_PROGRESS"
    assert patch(aclient, task["id"], "COMPLETED", note="Verified").json()["status"] == "COMPLETED"
    evs = [a for a in adb.scalars(select(ActivityLog).where(ActivityLog.event_type == "TASK_STATUS_CHANGED")
                                  .order_by(ActivityLog.created_at, ActivityLog.id))]
    assert [(e.metadata_["from_status"], e.metadata_["to_status"]) for e in evs] == [
        ("OPEN", "IN_PROGRESS"), ("IN_PROGRESS", "COMPLETED")]
    assert evs[0].metadata_["actor_label"] == "Asha" and evs[0].metadata_["actor_verified"] is False
    assert evs[0].metadata_["task_id"] == task["id"] and evs[0].metadata_["analysis_id"] == task["analysis_id"]
    assert "Verified" not in json.dumps([e.metadata_ for e in evs])  # free-text notes are not copied into audit


def test_completed_task_cannot_reopen_and_terminal_states_are_final(aclient, task):
    patch(aclient, task["id"], "COMPLETED")
    for bad in ("OPEN", "IN_PROGRESS", "CANCELLED", "AWAITING_APPROVAL"):
        r = patch(aclient, task["id"], bad)
        assert r.status_code == 409 and r.json()["error"]["code"] == "INVALID_TASK_TRANSITION"
        assert r.json()["error"]["details"]["from"] == "COMPLETED"
    assert aclient.get(f"/api/tasks?analysis_id={task['analysis_id']}").json()["items"][0]["status"] == "COMPLETED"


def test_cancelled_is_terminal(aclient, task):
    assert patch(aclient, task["id"], "CANCELLED").status_code == 200
    assert patch(aclient, task["id"], "OPEN").status_code == 409


def test_same_status_is_idempotent_and_silent(aclient, adb, task, voice_invoice):
    n = adb.scalars(select(ActivityLog).where(ActivityLog.event_type == "TASK_STATUS_CHANGED")).all()
    assert patch(aclient, task["id"], "OPEN").status_code == 200
    assert len(adb.scalars(select(ActivityLog).where(ActivityLog.event_type == "TASK_STATUS_CHANGED")).all()) == len(n)


def test_completing_a_task_never_changes_the_ledger(aclient, adb, task, voice_invoice):
    before = ledger(adb, voice_invoice.id)
    patch(aclient, task["id"], "COMPLETED")
    assert ledger(adb, voice_invoice.id) == before == ("PARTIALLY_PAID", 2_500_000, 12_500_000)
    assert aclient.get(f"/api/invoices/{voice_invoice.id}").json()["payment_status"] == "PARTIALLY_PAID"


@pytest.mark.parametrize("body", [{"status": "DONE"}, {}, {"status": "OPEN", "extra": 1}, {"status": "OPEN", "note": "x" * 501}])
def test_invalid_updates(aclient, task, body):
    r = aclient.patch(f"/api/tasks/{task['id']}", json=body)
    assert r.status_code == 422 and r.json()["error"]["code"] == "VALIDATION_ERROR"


def test_unknown_task_404(aclient):
    r = patch(aclient, "nope", "COMPLETED")
    assert r.status_code == 404 and r.json()["error"]["code"] == "TASK_NOT_FOUND"


def test_awaiting_approval_transitions_for_manual_tasks(aclient, voice_invoice):
    t = aclient.post("/api/tasks", json={"invoice_id": voice_invoice.id, "title": "Manual", "task_type": "MANUAL_REVIEW",
                                         "status": "AWAITING_APPROVAL"}).json()
    assert t["analysis_id"] is None and t["review_id"] is None  # manual tasks have no AI links
    assert patch(aclient, t["id"], "COMPLETED").status_code == 409
    assert patch(aclient, t["id"], "OPEN").status_code == 200


def test_task_filters(aclient, task, voice_invoice, make_invoice):
    other = make_invoice()
    aclient.post("/api/tasks", json={"invoice_id": other.id, "title": "Other", "task_type": "MANUAL_REVIEW"})
    assert aclient.get("/api/tasks").json()["total"] == 2
    assert aclient.get(f"/api/tasks?invoice_id={voice_invoice.id}").json()["total"] == 1
    assert aclient.get(f"/api/tasks?invoice_id={other.id}").json()["total"] == 1
    assert aclient.get("/api/tasks?analysis_id=nope").json()["total"] == 0
    assert aclient.get("/api/tasks?status=OPEN").json()["total"] == 2
    assert aclient.get("/api/tasks?status=COMPLETED").json()["total"] == 0
    assert aclient.get("/api/tasks?status=BOGUS").status_code == 422
    page = aclient.get(f"/api/tasks?invoice_id={voice_invoice.id}&limit=1&offset=0").json()
    assert page["limit"] == 1 and len(page["items"]) == 1

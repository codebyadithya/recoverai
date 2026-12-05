"""Invoice -> Analysis -> Policy -> Human approval -> Resolution task -> Timeline, through the REAL
services and database. Only the external model gateway and Hey Koala are mocked."""
from sqlalchemy import select

from app.database.models import ActivityLog, Invoice, ResolutionTask
from tests.b5_helpers import make_analysis, review
from tests.conftest import USER_GRN_TEXT, analyze, make_ended_session


def test_full_journey_for_the_missing_grn_example(aclient, adb, fake_model, voice_invoice):
    before = adb.get(Invoice, voice_invoice.id)
    ledger_before = (before.payment_status, before.paid_amount_paise, before.amount_paise)

    # 1-5. real B3 session + transcript, real B4 analysis (mocked model returns a verifiable answer)
    sid = make_ended_session(aclient, voice_invoice.id)
    analysis = analyze(aclient, sid).json()
    res = analysis["result"]
    assert res["detected_blocker"] == "MISSING_GRN" and res["recorded_invoice_payment_status"] == "PARTIALLY_PAID"
    assert res["evidence"][0]["exact_quote"] in USER_GRN_TEXT

    # 6-7. deterministic policy: allowed only with human review; model flags are not the authority
    pol = aclient.get(f"/api/analyses/{analysis['analysis_id']}/policy").json()
    assert pol["policy"]["policy_status"] == "REQUIRES_REVIEW" and pol["review_state"] == "PENDING"
    assert pol["policy"]["proposed_task_type"] == "VERIFY_AND_SEND_DOCUMENT" and pol["task"] is None

    # 8-9. human approval creates the task
    approved = review(aclient, analysis["analysis_id"], comment="GRN confirmed missing; finance to locate it.",
                      reviewer_label="Asha")
    assert approved.status_code == 201
    task = approved.json()["task"]
    assert task["analysis_id"] == analysis["analysis_id"] and task["invoice_id"] == voice_invoice.id
    assert task["voice_session_id"] == sid and task["review_id"] == approved.json()["review_id"]

    # work is tracked to completion without touching money
    assert aclient.patch(f"/api/tasks/{task['id']}", json={"status": "IN_PROGRESS"}).status_code == 200
    assert aclient.patch(f"/api/tasks/{task['id']}", json={"status": "COMPLETED"}).status_code == 200

    # 10. the invoice timeline tells the whole story, with IDs to navigate
    tl = aclient.get(f"/api/invoices/{voice_invoice.id}/timeline?limit=100").json()["items"]
    order = [e["event_type"] for e in reversed(tl)]
    for earlier, later in (("VOICE_SESSION_CREATED", "VOICE_ANALYSIS_COMPLETED"),
                           ("VOICE_ANALYSIS_COMPLETED", "POLICY_EVALUATED"),
                           ("POLICY_EVALUATED", "RESOLUTION_TASK_CREATED"),
                           ("RESOLUTION_TASK_CREATED", "TASK_STATUS_CHANGED")):
        assert order.index(earlier) < order.index(later), (earlier, later, order)
    ids = {e["event_type"]: e["metadata"] for e in tl}
    assert ids["RESOLUTION_TASK_CREATED"]["task_id"] == task["id"]
    assert ids["VOICE_ANALYSIS_COMPLETED"]["analysis_id"] == analysis["analysis_id"]
    assert ids["REVIEW_APPROVED"]["review_id"] == approved.json()["review_id"]

    # 11. nothing financial moved and exactly one task exists
    adb.expire_all()
    after = adb.get(Invoice, voice_invoice.id)
    assert (after.payment_status, after.paid_amount_paise, after.amount_paise) == ledger_before
    assert after.blocker_type is None  # the analysis does not rewrite the invoice
    assert len(adb.scalars(select(ResolutionTask)).all()) == 1
    # model was called once for the whole journey; reviews/tasks/PATCH never call it
    assert fake_model.calls == 1


def test_reject_path_leaves_no_work_and_no_financial_change(aclient, adb, fake_model, voice_invoice):
    a = make_analysis(aclient, fake_model, voice_invoice.id)
    r = review(aclient, a["analysis_id"], "REJECT", rejection_reason="Customer already has the GRN.")
    assert r.status_code == 201 and r.json()["task"] is None
    adb.expire_all()
    assert adb.scalars(select(ResolutionTask)).all() == []
    kinds = [x.event_type for x in adb.scalars(select(ActivityLog).where(ActivityLog.invoice_id == voice_invoice.id))]
    assert "REVIEW_REJECTED" in kinds and "RESOLUTION_TASK_CREATED" not in kinds

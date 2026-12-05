import json

import pytest
from sqlalchemy import select

from app.database.models import ActivityLog, AnalysisReview, Invoice, ResolutionTask, VoiceAnalysis
from tests.b5_helpers import (
    APPROVAL_LINES, CLAIM_LINES, DISCOUNT_LINES, PROMISE_LINES, build_approval_pending, build_claim,
    build_discount, build_promise, make_analysis, review,
)
from tests.conftest import make_ended_session, new_key

LEDGER = ("PARTIALLY_PAID", 2_500_000, 12_500_000)


def ledger(db, invoice_id):
    db.expire_all()
    i = db.get(Invoice, invoice_id)
    return (i.payment_status, i.paid_amount_paise, i.amount_paise)


def tasks(db):
    db.expire_all()
    return db.scalars(select(ResolutionTask)).all()


def kinds(db, invoice_id):
    db.expire_all()
    return [a.event_type for a in db.scalars(select(ActivityLog).where(ActivityLog.invoice_id == invoice_id)
                                             .order_by(ActivityLog.created_at, ActivityLog.id))]


@pytest.fixture()
def grn(aclient, fake_model, voice_invoice):
    return make_analysis(aclient, fake_model, voice_invoice.id)  # default: MISSING_GRN, REQUIRES_REVIEW


# ------------------------------------------------------------------ policy view
def test_policy_view_is_read_only_and_live(aclient, adb, grn, voice_invoice):
    before = kinds(adb, voice_invoice.id)
    r = aclient.get(f"/api/analyses/{grn['analysis_id']}/policy")
    assert r.status_code == 200
    body = r.json()
    assert body["review_state"] == "PENDING" and body["reviews"] == [] and body["task"] is None
    assert body["allowed_next_decisions"] == ["APPROVE", "REJECT", "REQUEST_MANUAL_REVIEW"]
    pol = body["policy"]
    assert pol["policy_status"] == "REQUIRES_REVIEW" and pol["permitted"] and pol["human_review_required"]
    assert pol["proposed_task_type"] == "VERIFY_AND_SEND_DOCUMENT" and pol["policy_version"] == "1.0.0"
    assert pol["evaluated_at"].endswith("Z") and "SEND_DOCUMENT_EXTERNALLY" in pol["restricted_actions"]
    assert kinds(adb, voice_invoice.id) == before  # GET writes nothing
    assert aclient.get("/api/analyses/nope/policy").status_code == 404


# ------------------------------------------------------------------ approve -> exactly one task
def test_approval_creates_one_traceable_task_without_touching_the_ledger(aclient, adb, grn, voice_invoice):
    aid = grn["analysis_id"]
    no_comment = review(aclient, aid)
    assert no_comment.status_code == 422 and no_comment.json()["error"]["code"] == "REVIEW_COMMENT_REQUIRED"
    assert tasks(adb) == []

    r = review(aclient, aid, comment="GRN is missing on our side; verified need.", reviewer_label="Asha (unverified)")
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "APPROVED" and body["decision"] == "APPROVE" and body["reused"] is False
    assert body["reviewer_label"] == "Asha (unverified)" and body["reviewer_verified"] is False
    assert body["policy"]["policy_status"] == "REQUIRES_REVIEW" and body["decided_at"].endswith("Z")
    t = body["task"]
    assert t["task_type"] == "VERIFY_AND_SEND_DOCUMENT" and t["status"] == "OPEN" and t["due_at"] is None
    assert t["analysis_id"] == aid and t["review_id"] == body["review_id"]
    assert t["invoice_id"] == voice_invoice.id and t["voice_session_id"] == grn["voice_session_id"]
    assert t["title"].endswith("INV-9001") and "no action has been taken by the system" in t["description"]
    assert "UNVERIFIED" in t["description"]
    (row,) = tasks(adb)
    assert row.id == t["id"] and row.analysis_id == aid and row.review_id == body["review_id"]
    assert ledger(adb, voice_invoice.id) == LEDGER  # nothing financial changed
    assert aclient.get(f"/api/invoices/{voice_invoice.id}").json()["balance_due_paise"] == 10_000_000

    # discoverable by the frontend without guessing
    by_analysis = aclient.get(f"/api/tasks?analysis_id={aid}").json()
    by_invoice = aclient.get(f"/api/tasks?invoice_id={voice_invoice.id}").json()
    assert by_analysis["total"] == by_invoice["total"] == 1 and by_analysis["items"][0]["id"] == t["id"]
    view = aclient.get(f"/api/analyses/{aid}/policy").json()
    assert view["review_state"] == "APPROVED" and view["task"]["id"] == t["id"] and view["allowed_next_decisions"] == []
    assert view["policy"]["policy_status"] == "BLOCKED"  # now a task exists: no second one is permitted


def test_repeat_with_same_key_is_idempotent_and_new_key_is_refused(aclient, adb, grn):
    aid, key = grn["analysis_id"], new_key()
    first = review(aclient, aid, key=key, comment="approved after checking the record")
    again = review(aclient, aid, key=key, comment="approved after checking the record")
    assert first.status_code == 201 and again.status_code == 200
    assert again.json()["reused"] is True and again.json()["review_id"] == first.json()["review_id"]
    assert again.json()["task"]["id"] == first.json()["task"]["id"]
    second = review(aclient, aid, comment="approving again with another key")
    assert second.status_code == 409 and second.json()["error"]["code"] == "REVIEW_ALREADY_DECIDED"
    assert len(tasks(adb)) == 1
    assert len(adb.scalars(select(AnalysisReview)).all()) == 1


def test_idempotency_key_conflicts(aclient, fake_model, voice_invoice, grn):
    key = new_key()
    assert review(aclient, grn["analysis_id"], key=key, comment="approved after checking").status_code == 201
    r = review(aclient, grn["analysis_id"], "REJECT", key=key, rejection_reason="changed my mind")
    assert r.status_code == 409 and r.json()["error"]["code"] == "REVIEW_IDEMPOTENCY_CONFLICT"
    other = make_analysis(aclient, fake_model, voice_invoice.id)
    r = review(aclient, other["analysis_id"], key=key, comment="approved after checking")
    assert r.status_code == 409 and r.json()["error"]["code"] == "REVIEW_IDEMPOTENCY_CONFLICT"


# ------------------------------------------------------------------ reject / manual review
def test_reject_requires_reason_creates_no_task_and_is_final(aclient, adb, grn, voice_invoice):
    aid = grn["analysis_id"]
    assert review(aclient, aid, "REJECT").status_code == 422
    assert review(aclient, aid, "REJECT", rejection_reason="no").status_code == 422
    r = review(aclient, aid, "REJECT", rejection_reason="The GRN was already supplied last week.")
    assert r.status_code == 201 and r.json()["status"] == "REJECTED" and r.json()["task"] is None
    assert tasks(adb) == []
    stale = review(aclient, aid, comment="a stale approval attempt after rejection")
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "REVIEW_ALREADY_DECIDED"
    assert tasks(adb) == []
    assert ledger(adb, voice_invoice.id) == LEDGER


def test_manual_review_then_approval_keeps_history(aclient, adb, grn):
    aid = grn["analysis_id"]
    m = review(aclient, aid, "REQUEST_MANUAL_REVIEW", comment="Need the PO number first")
    assert m.status_code == 201 and m.json()["status"] == "MANUAL_REVIEW_REQUIRED" and m.json()["task"] is None
    assert aclient.get(f"/api/analyses/{aid}/policy").json()["allowed_next_decisions"] == ["APPROVE", "REJECT"]
    again = review(aclient, aid, "REQUEST_MANUAL_REVIEW")
    assert again.status_code == 409 and again.json()["error"]["code"] == "INVALID_REVIEW_TRANSITION"
    ok = review(aclient, aid, comment="PO confirmed with purchasing team")
    assert ok.status_code == 201 and ok.json()["task"] is not None
    history = adb.scalars(select(AnalysisReview).order_by(AnalysisReview.created_at)).all()
    assert [h.status for h in history] == ["MANUAL_REVIEW_REQUIRED", "APPROVED"]  # nothing overwritten
    assert len(tasks(adb)) == 1


@pytest.mark.parametrize("body,code", [
    ({"decision": "SHIP_IT"}, 422), ({}, 422), ({"decision": "APPROVE"}, 422),  # missing confirm
    ({"decision": "APPROVE", "confirm": False}, 422), ({"decision": "APPROVE", "confirm": True, "x": 1}, 422),
    ({"decision": "APPROVE", "confirm": True, "reviewer_label": "x" * 81}, 422),
])
def test_invalid_review_bodies(aclient, grn, body, code):
    r = aclient.post(f"/api/analyses/{grn['analysis_id']}/review", json=body, headers={"Idempotency-Key": new_key()})
    assert r.status_code == code and r.json()["error"]["code"] == "VALIDATION_ERROR"


def test_review_header_and_lookup_errors(aclient, grn):
    r = aclient.post(f"/api/analyses/{grn['analysis_id']}/review", json={"decision": "REJECT", "rejection_reason": "nope nope"})
    assert r.status_code == 422
    r = review(aclient, "no-such-analysis", "REJECT", rejection_reason="does not exist")
    assert r.status_code == 404 and r.json()["error"]["code"] == "ANALYSIS_NOT_FOUND"


def test_failed_analysis_cannot_be_reviewed(aclient, adb, fake_model, voice_invoice):
    from tests.conftest import analyze
    sid = make_ended_session(aclient, voice_invoice.id)
    fake_model.mode = "not_json"
    assert analyze(aclient, sid).status_code == 502
    failed = adb.scalars(select(VoiceAnalysis)).one()
    r = review(aclient, failed.id, comment="trying to approve a failed analysis")
    assert r.status_code == 409 and r.json()["error"]["code"] == "ANALYSIS_NOT_COMPLETED"
    assert tasks(adb) == []
    view = aclient.get(f"/api/analyses/{failed.id}/policy").json()
    assert view["policy"]["policy_status"] == "BLOCKED" and view["analysis_status"] == "FAILED"


def test_analysis_invoice_mismatch_is_rejected(aclient, adb, grn, make_invoice):
    other = make_invoice()
    a = adb.get(VoiceAnalysis, grn["analysis_id"])
    a.invoice_id = other.id  # corrupt relationship: session belongs to a different invoice
    adb.commit()
    r = review(aclient, grn["analysis_id"], comment="approving a mismatched analysis")
    assert r.status_code == 409 and r.json()["error"]["code"] == "ANALYSIS_CONTEXT_INVALID"
    assert tasks(adb) == []


# ------------------------------------------------------------------ policy blocks
def test_policy_blocks_approval_when_invoice_became_paid(aclient, adb, grn, voice_invoice):
    inv = adb.get(Invoice, voice_invoice.id)
    inv.payment_status, inv.paid_amount_paise = "PAID", inv.amount_paise  # finance verified payment meanwhile
    adb.commit()
    r = review(aclient, grn["analysis_id"], comment="approving despite the invoice being paid")
    assert r.status_code == 409 and r.json()["error"]["code"] == "POLICY_BLOCKED"
    assert "INVOICE_PAID" in r.json()["error"]["details"]["reasons"]
    assert tasks(adb) == [] and adb.scalars(select(AnalysisReview)).all() == []
    k = kinds(adb, voice_invoice.id)
    assert "POLICY_BLOCKED_ACTION" in k and "POLICY_EVALUATED" in k  # refusal is audited
    assert "RESOLUTION_TASK_CREATED" not in k
    # a human may still record that the recommendation is rejected
    assert review(aclient, grn["analysis_id"], "REJECT", rejection_reason="invoice already paid").status_code == 201


def test_cancelled_invoice_blocks_task_creation(aclient, adb, grn, voice_invoice):
    adb.get(Invoice, voice_invoice.id).payment_status = "CANCELLED"
    adb.commit()
    r = review(aclient, grn["analysis_id"], comment="approving despite cancellation")
    assert r.status_code == 409 and r.json()["error"]["code"] == "POLICY_BLOCKED" and tasks(adb) == []


def test_duplicate_active_task_type_blocks(aclient, adb, fake_model, voice_invoice):
    a1 = make_analysis(aclient, fake_model, voice_invoice.id, build_approval_pending, APPROVAL_LINES)
    a2 = make_analysis(aclient, fake_model, voice_invoice.id, build_approval_pending, APPROVAL_LINES)
    assert review(aclient, a1["analysis_id"]).status_code == 201
    r = review(aclient, a2["analysis_id"])
    assert r.status_code == 409 and "DUPLICATE_ACTIVE_TASK" in r.json()["error"]["details"]["reasons"]
    assert len(tasks(adb)) == 1


# ------------------------------------------------------------------ the mandated financial rules
def test_clean_analysis_needs_only_confirmation(aclient, adb, fake_model, voice_invoice):
    a = make_analysis(aclient, fake_model, voice_invoice.id, build_approval_pending, APPROVAL_LINES)
    assert aclient.get(f"/api/analyses/{a['analysis_id']}/policy").json()["policy"]["policy_status"] == "ALLOWED"
    r = review(aclient, a["analysis_id"])  # no comment needed for ALLOWED
    assert r.status_code == 201 and r.json()["task"]["task_type"] == "SCHEDULE_FOLLOW_UP"
    assert r.json()["policy"]["requires_human_confirmation"] is True


def test_payment_claim_creates_verification_task_and_never_marks_paid(aclient, adb, fake_model, voice_invoice):
    a = make_analysis(aclient, fake_model, voice_invoice.id, build_claim, CLAIM_LINES)
    assert a["result"]["customer_reported_payment_status"] == "CUSTOMER_CLAIMS_PAID"
    r = review(aclient, a["analysis_id"], comment="Customer claims bank transfer; finance to verify.")
    assert r.status_code == 201
    assert r.json()["task"]["task_type"] == "VERIFY_PAYMENT" and r.json()["task"]["priority"] == "HIGH"
    assert "MARK_INVOICE_PAID" in r.json()["policy"]["restricted_actions"]
    assert ledger(adb, voice_invoice.id) == LEDGER  # still partially paid, same paid amount
    assert aclient.get(f"/api/invoices/{voice_invoice.id}").json()["payment_status"] == "PARTIALLY_PAID"


def test_payment_promise_creates_followup_and_never_marks_paid(aclient, adb, fake_model, voice_invoice):
    a = make_analysis(aclient, fake_model, voice_invoice.id, build_promise, PROMISE_LINES)
    r = review(aclient, a["analysis_id"])
    assert r.status_code == 201
    t = r.json()["task"]
    assert t["task_type"] == "SCHEDULE_FOLLOW_UP" and t["priority"] == "LOW" and t["due_at"] is None
    assert "2026-12-10" in t["description"] and "a promise, not a payment" in t["description"]
    assert ledger(adb, voice_invoice.id) == LEDGER


def test_discount_request_cannot_be_approved_only_reviewed(aclient, adb, fake_model, voice_invoice):
    a = make_analysis(aclient, fake_model, voice_invoice.id, build_discount, DISCOUNT_LINES)
    pol = aclient.get(f"/api/analyses/{a['analysis_id']}/policy").json()["policy"]
    assert pol["policy_status"] == "REQUIRES_REVIEW" and pol["proposed_task_type"] == "MANUAL_REVIEW"
    assert "APPROVE_DISCOUNT" in pol["restricted_actions"]
    assert review(aclient, a["analysis_id"]).status_code == 422  # needs a written justification
    r = review(aclient, a["analysis_id"], comment="Escalating the discount request to the finance head.")
    assert r.status_code == 201
    t = r.json()["task"]
    assert t["task_type"] == "MANUAL_REVIEW"
    assert "APPROVE_DISCOUNT" in t["description"] and "discount approved" not in t["description"].lower()
    assert ledger(adb, voice_invoice.id) == LEDGER
    assert aclient.get(f"/api/invoices/{voice_invoice.id}").json()["amount_paise"] == 12_500_000


# ------------------------------------------------------------------ audit trail
def test_audit_trail_and_navigation_ids(aclient, adb, grn, voice_invoice):
    r = review(aclient, grn["analysis_id"], comment="SECRET-COMMENT-TEXT approved after verification",
               reviewer_label="Asha")
    task_id, review_id = r.json()["task"]["id"], r.json()["review_id"]
    tl = aclient.get(f"/api/invoices/{voice_invoice.id}/timeline?limit=100").json()["items"]
    by_type = {e["event_type"]: e for e in tl}
    for t in ("POLICY_EVALUATED", "REVIEW_APPROVED", "RESOLUTION_TASK_CREATED"):
        assert t in by_type, t
    created = by_type["RESOLUTION_TASK_CREATED"]["metadata"]
    assert created["task_id"] == task_id and created["review_id"] == review_id
    assert created["analysis_id"] == grn["analysis_id"] and created["voice_session_id"] == grn["voice_session_id"]
    pe = by_type["POLICY_EVALUATED"]["metadata"]
    assert pe["policy_version"] == "1.0.0" and pe["policy_status"] == "REQUIRES_REVIEW" and pe["reason_codes"]
    app_meta = by_type["REVIEW_APPROVED"]["metadata"]
    assert app_meta["actor_label"] == "Asha" and app_meta["actor_verified"] is False
    blob = json.dumps(tl)
    assert "SECRET-COMMENT-TEXT" not in blob and "goods receipt note" not in blob  # no comments/transcript
    assert all(e["created_at"].endswith("Z") for e in tl)


def test_reject_and_manual_review_events(aclient, adb, grn, voice_invoice):
    review(aclient, grn["analysis_id"], "REQUEST_MANUAL_REVIEW")
    review(aclient, grn["analysis_id"], "REJECT", rejection_reason="Not needed after all")
    k = kinds(adb, voice_invoice.id)
    assert "MANUAL_REVIEW_REQUIRED" in k and "REVIEW_REJECTED" in k and "RESOLUTION_TASK_CREATED" not in k


def test_replayed_approval_adds_no_duplicate_audit_events(aclient, adb, grn, voice_invoice):
    key = new_key()
    review(aclient, grn["analysis_id"], key=key, comment="approved after checking the record")
    n = len(kinds(adb, voice_invoice.id))
    review(aclient, grn["analysis_id"], key=key, comment="approved after checking the record")
    assert len(kinds(adb, voice_invoice.id)) == n
    assert kinds(adb, voice_invoice.id).count("RESOLUTION_TASK_CREATED") == 1

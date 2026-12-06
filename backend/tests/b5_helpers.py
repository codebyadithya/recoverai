"""Helpers for B5 tests. Analyses are produced through the REAL B4 flow (mocked model gateway)."""
from tests.conftest import analyze, make_ended_session, new_key, valid_result

CLAIM_LINES = [("agent", "Have you paid invoice INV-9001?"), ("user", "We paid this invoice yesterday by bank transfer.")]
PROMISE_LINES = [("agent", "When can you pay?"), ("user", "We will pay on 10 December.")]
DISCOUNT_LINES = [("agent", "Is there an issue?"), ("user", "Can you give us a ten percent discount on this invoice?")]
APPROVAL_LINES = [("agent", "Why is it pending?"), ("user", "Our finance director has not approved the payment run yet.")]


def quote(entries, text, speaker="user", idx=1):
    return [{"transcript_entry_id": entries[idx]["transcript_entry_id"], "speaker": speaker, "exact_quote": text}]


def build_claim(e):
    return valid_result(
        e, detected_blocker="CLAIMED_ALREADY_PAID", conversation_outcome="CLAIMED_ALREADY_PAID",
        customer_reported_payment_status="CUSTOMER_CLAIMS_PAID", recommended_action_type="CHECK_PAYMENT_LEDGER",
        evidence=quote(e, "We paid this invoice yesterday"), human_review_required=False, human_review_reason=None)


def build_promise(e, date="2026-12-10"):
    return valid_result(
        e, detected_blocker="PROMISE_TO_PAY", conversation_outcome="PROMISE_TO_PAY",
        customer_reported_payment_status="PROMISE_TO_PAY", promised_payment_date=date,
        recommended_action_type="SCHEDULE_FOLLOW_UP", human_review_required=False, human_review_reason=None,
        evidence=quote(e, "We will pay on 10 December."), missing_information=[])


def build_discount(e):
    return valid_result(
        e, detected_blocker="NO_COMMITMENT", conversation_outcome="DISCOUNT_REQUEST",
        customer_reported_payment_status="NOT_PAID", recommended_action_type="ESCALATE_TO_FINANCE",
        evidence=quote(e, "give us a ten percent discount"), human_review_required=False, human_review_reason=None)


def build_approval_pending(e):
    return valid_result(
        e, detected_blocker="APPROVAL_PENDING", conversation_outcome="APPROVAL_PENDING",
        customer_reported_payment_status="NOT_PAID", recommended_action_type="CHECK_APPROVAL_STATUS",
        confidence_score=0.9, human_review_required=False, human_review_reason=None, missing_information=[],
        evidence=quote(e, "has not approved the payment run yet"))


def make_analysis(client, fake_model, invoice_id, build=None, lines=None) -> dict:
    """Create an ENDED session + transcript and run the real B4 analysis. Returns the API body."""
    sid = make_ended_session(client, invoice_id, lines=lines)
    fake_model.mode = "ok"
    fake_model.build = build
    r = analyze(client, sid)
    assert r.status_code == 201, r.text
    return r.json()


def review(client, analysis_id, decision="APPROVE", key=None, **body):
    payload = {"decision": decision, **body}
    if decision == "APPROVE":
        payload.setdefault("confirm", True)
    return client.post(f"/api/analyses/{analysis_id}/review", json=payload,
                       headers={"Idempotency-Key": key or new_key()})

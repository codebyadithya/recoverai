from datetime import date

import pytest
from pydantic import ValidationError

from app.schemas.analysis import ModelAnalysisResult, analysis_json_schema
from app.services import analysis_validation as v
from tests.conftest import valid_result

ENTRIES = [
    {"transcript_entry_id": "e1", "speaker": "agent", "text": "Have you received invoice INV-1?"},
    {"transcript_entry_id": "e2", "speaker": "user",
     "text": "We have not received the   goods receipt note. We will pay on 10 December."},
]
END = date(2026, 12, 5)


def result(**over):
    base = valid_result([{"transcript_entry_id": "e2", "speaker": "user"}])
    base["evidence"][0]["exact_quote"] = "not received the goods receipt note"
    base.update(over)
    return base


def parse(**over):
    return ModelAnalysisResult.model_validate_json(__import__("json").dumps(result(**over)))


def test_valid_response_accepted():
    r = parse()
    v.validate_analysis_evidence(r, ENTRIES)
    v.check_consistency(r, END)


@pytest.mark.parametrize("over", [
    {"detected_blocker": "MADE_UP"}, {"conversation_outcome": "MADE_UP"},
    {"customer_reported_payment_status": "PAID"}, {"recommended_action_type": "SEND_EMAIL"},
    {"confidence_score": -0.01}, {"confidence_score": 1.01}, {"confidence_score": "0.9"},
    {"promised_payment_date": "10-12-2026"}, {"promised_payment_date": "2026-13-40"},
    {"promised_payment_date": 20261210},
    {"customer_explanation_summary": "x" * 601}, {"customer_explanation_summary": ""},
    {"recommended_action": "x" * 601}, {"missing_information": ["x"] * 9},
    {"human_review_required": "yes"}, {"surprise_field": 1},
    {"evidence": [{"transcript_entry_id": "e2", "speaker": "user", "exact_quote": "q", "extra": 1}]},
    {"evidence": [{"transcript_entry_id": "e2", "speaker": "user", "exact_quote": "q"}] * 6},
])
def test_schema_rejections(over):
    with pytest.raises(ValidationError):
        parse(**over)


def test_missing_required_field_rejected():
    data = result()
    del data["recommended_action"]
    with pytest.raises(ValidationError):
        ModelAnalysisResult.model_validate_json(__import__("json").dumps(data))


def test_nan_confidence_rejected():
    with pytest.raises(ValidationError):
        ModelAnalysisResult.model_validate_json(
            __import__("json").dumps(result()).replace("0.92", "NaN"))


@pytest.mark.parametrize("ev,fragment", [
    ({"transcript_entry_id": "nope", "speaker": "user", "exact_quote": "goods receipt note"}, "unknown"),
    ({"transcript_entry_id": "e2", "speaker": "agent", "exact_quote": "goods receipt note"}, "speaker"),
    ({"transcript_entry_id": "e2", "speaker": "user", "exact_quote": "we never got the invoice"}, "not found"),
    ({"transcript_entry_id": "e1", "speaker": "agent", "exact_quote": "goods receipt note"}, "not found"),
])
def test_bad_evidence_rejected(ev, fragment):
    with pytest.raises(v.AnalysisValidationError) as e:
        v.validate_analysis_evidence(parse(evidence=[ev]), ENTRIES)
    assert e.value.code == "ANALYSIS_EVIDENCE_INVALID" and fragment in e.value.issues[0]


def test_exact_quote_with_whitespace_normalisation_accepted():
    ev = {"transcript_entry_id": "e2", "speaker": "user", "exact_quote": "not received the goods receipt note."}
    v.validate_analysis_evidence(parse(evidence=[ev]), ENTRIES)  # entry text has 3 spaces


def test_case_changes_are_not_exact():
    ev = {"transcript_entry_id": "e2", "speaker": "user", "exact_quote": "NOT RECEIVED THE GOODS RECEIPT NOTE"}
    with pytest.raises(v.AnalysisValidationError):
        v.validate_analysis_evidence(parse(evidence=[ev]), ENTRIES)


@pytest.mark.parametrize("over", [
    dict(conversation_outcome="CLAIMED_ALREADY_PAID", detected_blocker="CLAIMED_ALREADY_PAID",
         customer_reported_payment_status="NOT_PAID"),
    dict(conversation_outcome="PROMISE_TO_PAY", detected_blocker="PROMISE_TO_PAY",
         customer_reported_payment_status="CUSTOMER_CLAIMS_PAID"),
    dict(detected_blocker="CLAIMED_ALREADY_PAID"),  # blocker vs outcome disagree
    dict(detected_blocker="PROMISE_TO_PAY"),
    dict(promised_payment_date="2026-12-10", customer_reported_payment_status="NOT_PAID"),
    dict(promised_payment_date="2026-12-01", customer_reported_payment_status="PROMISE_TO_PAY"),
    dict(promised_payment_date="2031-01-01", customer_reported_payment_status="PROMISE_TO_PAY"),
    dict(detected_blocker="UNDETERMINED", confidence_score=0.9),
])
def test_contradictions_rejected_not_repaired(over):
    with pytest.raises(v.AnalysisValidationError) as e:
        v.check_consistency(parse(**over), END)
    assert e.value.code == "MODEL_OUTPUT_VALIDATION_FAILED"


def test_valid_promise_accepted():
    r = parse(detected_blocker="PROMISE_TO_PAY", conversation_outcome="PROMISE_TO_PAY",
              customer_reported_payment_status="PROMISE_TO_PAY", promised_payment_date="2026-12-10",
              recommended_action_type="SCHEDULE_FOLLOW_UP")
    v.check_consistency(r, END)


def test_missing_evidence_downgraded_to_undetermined():
    r, notes = v.downgrade_if_unsupported(parse(evidence=[], promised_payment_date=None))
    assert r.detected_blocker.value == "UNDETERMINED" and r.conversation_outcome.value == "UNCLEAR"
    assert r.confidence_score <= 0.4 and r.human_review_required and notes
    assert r.recommended_action_type.value == "MANUAL_REVIEW"
    assert any("MISSING_GRN" in m for m in r.missing_information)
    v.check_consistency(r, END)  # downgraded result is self-consistent


def test_undetermined_without_evidence_not_downgraded_again():
    r = parse(detected_blocker="UNDETERMINED", conversation_outcome="UNCLEAR", evidence=[],
              customer_reported_payment_status="UNCLEAR", confidence_score=0.3,
              recommended_action_type="MANUAL_REVIEW")
    same, notes = v.downgrade_if_unsupported(r)
    assert same is r and notes == []


def review(r, **kw):
    kw.setdefault("threshold", 0.75); kw.setdefault("injection_suspected", False); kw.setdefault("evidence_incomplete", False)
    return v.compute_human_review(r, **kw)


def test_model_cannot_waive_mandatory_review():
    # model says no review, but a customer payment claim must always be reviewed
    r = parse(detected_blocker="CLAIMED_ALREADY_PAID", conversation_outcome="CLAIMED_ALREADY_PAID",
              customer_reported_payment_status="CUSTOMER_CLAIMS_PAID", human_review_required=False,
              human_review_reason=None, recommended_action_type="CHECK_PAYMENT_LEDGER")
    required, triggers, reason = review(r)
    assert required and "customer_claims_payment" in triggers and reason


@pytest.mark.parametrize("over,trigger", [
    (dict(confidence_score=0.5), "low_confidence"),
    (dict(detected_blocker="OTHER", conversation_outcome="OTHER", recommended_action_type="MANUAL_REVIEW"), "blocker_other"),
    (dict(detected_blocker="INVOICE_MISMATCH", conversation_outcome="INVOICE_DISPUTE",
          recommended_action_type="REVIEW_INVOICE_DISCREPANCY"), "invoice_dispute"),
    (dict(detected_blocker="QUANTITY_DISPUTE", conversation_outcome="INVOICE_DISPUTE",
          recommended_action_type="VERIFY_DELIVERY_RECORD"), "quantity_or_quality_dispute"),
    (dict(conversation_outcome="DISCOUNT_REQUEST", detected_blocker="NO_COMMITMENT",
          recommended_action_type="ESCALATE_TO_FINANCE"), "discount_or_concession_requested"),
    (dict(detected_blocker="WRONG_CONTACT", conversation_outcome="WRONG_CONTACT",
          recommended_action_type="CONTACT_CORRECT_PERSON"), "wrong_contact"),
    (dict(conversation_outcome="REQUESTED_HUMAN", detected_blocker="NO_COMMITMENT",
          recommended_action_type="SCHEDULE_FOLLOW_UP"), "human_requested"),
    (dict(detected_blocker="PROMISE_TO_PAY", conversation_outcome="PROMISE_TO_PAY",
          customer_reported_payment_status="PROMISE_TO_PAY", promised_payment_date=None,
          recommended_action_type="SCHEDULE_FOLLOW_UP"), "ambiguous_response"),
    (dict(), "external_document_handling"),
])
def test_review_triggers(over, trigger):
    required, triggers, _ = review(parse(human_review_required=False, human_review_reason=None, **over))
    assert required and trigger in triggers


def test_clean_high_confidence_followup_needs_no_review():
    r = parse(detected_blocker="APPROVAL_PENDING", conversation_outcome="APPROVAL_PENDING",
              recommended_action_type="CHECK_APPROVAL_STATUS", human_review_required=False,
              human_review_reason=None, confidence_score=0.9)
    assert review(r) == (False, [], None)


def test_injection_and_incomplete_evidence_force_review():
    r = parse(detected_blocker="APPROVAL_PENDING", conversation_outcome="APPROVAL_PENDING",
              recommended_action_type="CHECK_APPROVAL_STATUS", human_review_required=False,
              human_review_reason=None)
    assert "suspected_prompt_injection" in review(r, injection_suspected=True)[1]
    assert "evidence_incomplete" in review(r, evidence_incomplete=True)[1]


def test_weak_evidence_heuristic():
    ok = parse()
    assert v.evidence_weak_for_blocker(ok) is False
    weak = parse(evidence=[{"transcript_entry_id": "e2", "speaker": "user", "exact_quote": "We will pay"}])
    assert v.evidence_weak_for_blocker(weak) is True


def test_json_schema_matches_model_and_is_strict():
    s = analysis_json_schema()
    assert set(s["properties"]) == set(ModelAnalysisResult.model_fields)
    assert s["additionalProperties"] is False and set(s["required"]) == set(s["properties"])
    assert "UNDETERMINED" in s["properties"]["detected_blocker"]["enum"]
    assert "$ref" not in str(s) and "$defs" not in str(s)

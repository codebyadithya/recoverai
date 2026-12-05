"""Pure unit tests for the deterministic policy engine (no DB, no model, no network)."""
from datetime import datetime, timezone

import pytest

from app.schemas.common import TaskPriority, TaskType
from app.schemas.policy import PolicyStatus
from app.services.policy_engine import PolicyInput, evaluate_policy

NOW = datetime(2026, 12, 5, 6, 0, tzinfo=timezone.utc)

BASE = {  # a clean, high-confidence APPROVAL_PENDING analysis (as stored by B4)
    "detected_blocker": "APPROVAL_PENDING", "conversation_outcome": "APPROVAL_PENDING",
    "customer_reported_payment_status": "NOT_PAID", "customer_explanation_summary": "s",
    "evidence": [{"transcript_entry_id": "e", "speaker": "user", "exact_quote": "q"}],
    "recommended_action_type": "CHECK_APPROVAL_STATUS", "recommended_action": "a",
    "promised_payment_date": None, "confidence_score": 0.9, "model_human_review_required": False,
    "human_review_required": False, "human_review_reason": None, "human_review_triggers": [],
    "missing_information": [], "validation_notes": [],
}


def run(result_over=None, **kw):
    result = None if result_over is False else {**BASE, **(result_over or {})}
    args = dict(analysis_status="COMPLETED", result=result, invoice_payment_status="UNPAID",
                invoice_balance_due_paise=10_000_000, days_overdue=14, confidence_threshold=0.75)
    args.update(kw)
    return evaluate_policy(PolicyInput(**args), NOW)


def codes(ev):
    return [r.code for r in ev.policy_reasons]


def test_clean_analysis_is_allowed_but_still_needs_human_confirmation():
    ev = run()
    assert ev.policy_status == PolicyStatus.ALLOWED and ev.permitted and not ev.human_review_required
    assert ev.requires_human_confirmation is True  # every AI-derived task needs an explicit approval
    assert ev.proposed_task_type == TaskType.SCHEDULE_FOLLOW_UP and ev.proposed_priority == TaskPriority.MEDIUM
    assert ev.allowed_task_types == [TaskType.SCHEDULE_FOLLOW_UP]
    assert TaskType.VERIFY_PAYMENT in ev.blocked_task_types and TaskType.SCHEDULE_FOLLOW_UP not in ev.blocked_task_types
    assert {"MARK_INVOICE_PAID", "REDUCE_OUTSTANDING_BALANCE", "CREATE_PAYMENT_RECORD"} <= set(ev.restricted_actions)
    assert ev.policy_version == "1.0.0" and ev.evaluated_at == NOW


PROMISE = {"detected_blocker": "PROMISE_TO_PAY", "conversation_outcome": "PROMISE_TO_PAY",
           "customer_reported_payment_status": "PROMISE_TO_PAY", "recommended_action_type": "SCHEDULE_FOLLOW_UP"}


def test_promise_with_date_is_recorded_not_paid():
    ev = run({**PROMISE, "promised_payment_date": "2026-12-10"})
    assert ev.policy_status == PolicyStatus.ALLOWED and "PAYMENT_PROMISE_RECORDED" in codes(ev)
    assert ev.proposed_priority == TaskPriority.LOW
    assert "MARK_INVOICE_PAID" in ev.restricted_actions  # a promise is not a payment


def test_promise_without_date_needs_review():
    ev = run(PROMISE)
    assert ev.policy_status == PolicyStatus.REQUIRES_REVIEW and "PAYMENT_PROMISE_WITHOUT_DATE" in codes(ev)


def test_payment_claim_requires_verification_and_forces_payment_task():
    ev = run({"detected_blocker": "CLAIMED_ALREADY_PAID", "conversation_outcome": "CLAIMED_ALREADY_PAID",
              "customer_reported_payment_status": "CUSTOMER_CLAIMS_PAID", "recommended_action_type": "MANUAL_REVIEW"})
    assert ev.policy_status == PolicyStatus.REQUIRES_REVIEW and "PAYMENT_CLAIM_REQUIRES_VERIFICATION" in codes(ev)
    assert ev.proposed_task_type == TaskType.VERIFY_PAYMENT  # finance must verify the ledger
    assert ev.proposed_priority == TaskPriority.HIGH
    assert {"MARK_INVOICE_PAID", "REDUCE_OUTSTANDING_BALANCE", "CREATE_PAYMENT_RECORD"} <= set(ev.restricted_actions)


def test_discount_can_only_produce_a_finance_review_task():
    ev = run({"conversation_outcome": "DISCOUNT_REQUEST", "detected_blocker": "NO_COMMITMENT",
              "recommended_action_type": "SCHEDULE_FOLLOW_UP"})
    assert ev.policy_status == PolicyStatus.REQUIRES_REVIEW and ev.human_review_required
    assert ev.proposed_task_type == TaskType.MANUAL_REVIEW  # overridden regardless of the model's action
    assert {"APPROVE_DISCOUNT", "GRANT_PAYMENT_EXTENSION", "MODIFY_INVOICE_AMOUNT"} <= set(ev.restricted_actions)
    assert ev.policy_status != PolicyStatus.ALLOWED


@pytest.mark.parametrize("blocker,outcome", [("MISSING_PO", "MISSING_DOCUMENT"), ("MISSING_GRN", "MISSING_DOCUMENT")])
def test_missing_documents(blocker, outcome):
    ev = run({"detected_blocker": blocker, "conversation_outcome": outcome,
              "recommended_action_type": "VERIFY_AND_SEND_DOCUMENT"})
    assert ev.policy_status == PolicyStatus.REQUIRES_REVIEW and "DOCUMENT_HANDLING_REQUIRES_REVIEW" in codes(ev)
    assert ev.proposed_task_type == TaskType.VERIFY_AND_SEND_DOCUMENT
    assert "SEND_DOCUMENT_EXTERNALLY" in ev.restricted_actions  # B5 never sends anything


@pytest.mark.parametrize("blocker,outcome,action", [
    ("INVOICE_MISMATCH", "INVOICE_DISPUTE", "REVIEW_INVOICE_DISCREPANCY"),
    ("QUANTITY_DISPUTE", "INVOICE_DISPUTE", "VERIFY_DELIVERY_RECORD"),
])
def test_disputes(blocker, outcome, action):
    ev = run({"detected_blocker": blocker, "conversation_outcome": outcome, "recommended_action_type": action})
    assert ev.policy_status == PolicyStatus.REQUIRES_REVIEW and "INVOICE_DISPUTE_REQUIRES_REVIEW" in codes(ev)
    assert ev.proposed_task_type == TaskType.REVIEW_INVOICE_DISPUTE and ev.proposed_priority == TaskPriority.HIGH
    assert "MODIFY_INVOICE_AMOUNT" in ev.restricted_actions


def test_wrong_contact():
    ev = run({"detected_blocker": "WRONG_CONTACT", "conversation_outcome": "WRONG_CONTACT",
              "recommended_action_type": "CONTACT_CORRECT_PERSON"})
    assert ev.policy_status == PolicyStatus.REQUIRES_REVIEW and ev.proposed_task_type == TaskType.CONTACT_CORRECT_PERSON


def test_no_commitment_with_followup_is_not_blocked():
    ev = run({"detected_blocker": "NO_COMMITMENT", "conversation_outcome": "NO_COMMITMENT",
              "recommended_action_type": "SCHEDULE_FOLLOW_UP"})
    assert ev.permitted and ev.proposed_task_type == TaskType.SCHEDULE_FOLLOW_UP


@pytest.mark.parametrize("blocker,outcome", [("UNDETERMINED", "UNCLEAR"), ("OTHER", "OTHER")])
def test_uncertain_results_become_manual_review_tasks(blocker, outcome):
    ev = run({"detected_blocker": blocker, "conversation_outcome": outcome,
              "recommended_action_type": "CHECK_PAYMENT_LEDGER"})
    assert ev.policy_status == PolicyStatus.REQUIRES_REVIEW and ev.proposed_task_type == TaskType.MANUAL_REVIEW


def test_low_confidence():
    ev = run({"confidence_score": 0.5})
    assert ev.policy_status == PolicyStatus.REQUIRES_REVIEW and "CONFIDENCE_BELOW_THRESHOLD" in codes(ev)
    assert run({"confidence_score": 0.75}).policy_status == PolicyStatus.ALLOWED  # threshold is inclusive-ok
    assert run({"confidence_score": 0.5}, confidence_threshold=0.4).policy_status == PolicyStatus.ALLOWED


@pytest.mark.parametrize("bad", [None, 1.5, -0.1, float("nan"), float("inf"), "0.9", True])
def test_missing_or_invalid_confidence_requires_review(bad):
    ev = run({"confidence_score": bad})
    assert ev.policy_status == PolicyStatus.REQUIRES_REVIEW and "CONFIDENCE_INVALID" in codes(ev)


def test_missing_key_confidence_requires_review():
    result = {k: v for k, v in BASE.items() if k != "confidence_score"}
    ev = evaluate_policy(PolicyInput(analysis_status="COMPLETED", result=result, invoice_payment_status="UNPAID",
                                     invoice_balance_due_paise=1, days_overdue=0, confidence_threshold=0.75), NOW)
    assert "CONFIDENCE_INVALID" in codes(ev) and ev.policy_status == PolicyStatus.REQUIRES_REVIEW


def test_missing_evidence_downgrades_task_to_manual_review():
    ev = run({"evidence": [], "recommended_action_type": "CHECK_PAYMENT_LEDGER"})
    assert ev.policy_status == PolicyStatus.REQUIRES_REVIEW and "EVIDENCE_MISSING" in codes(ev)
    assert ev.proposed_task_type == TaskType.MANUAL_REVIEW


@pytest.mark.parametrize("status,balance,code", [
    ("PAID", 0, "INVOICE_PAID"), ("CANCELLED", 5000, "INVOICE_CANCELLED"), ("UNPAID", 0, "NO_OUTSTANDING_BALANCE"),
])
def test_paid_cancelled_or_settled_invoices_are_blocked(status, balance, code):
    ev = run(invoice_payment_status=status, invoice_balance_due_paise=balance)
    assert ev.policy_status == PolicyStatus.BLOCKED and not ev.permitted and code in codes(ev)
    assert ev.allowed_task_types == [] and ev.proposed_task_type is None and ev.proposed_priority is None
    assert set(ev.blocked_task_types) == set(TaskType)


def test_not_completed_or_missing_result_is_blocked():
    for ev in (run(analysis_status="FAILED", result_over=False), run(analysis_status="PROCESSING"),
               run(result_over=False)):
        assert ev.policy_status == PolicyStatus.BLOCKED and "ANALYSIS_NOT_COMPLETED" in codes(ev)


def test_no_action_recommended_is_blocked():
    ev = run({"recommended_action_type": "NO_ACTION_RECOMMENDED"})
    assert ev.policy_status == PolicyStatus.BLOCKED and "NO_TASK_FOR_ACTION" in codes(ev)


def test_duplicates_are_blocked():
    assert "TASK_ALREADY_CREATED" in codes(run(task_exists_for_analysis=True))
    ev = run(active_task_types_on_invoice=frozenset({"SCHEDULE_FOLLOW_UP"}))
    assert ev.policy_status == PolicyStatus.BLOCKED and "DUPLICATE_ACTIVE_TASK" in codes(ev)
    assert run(active_task_types_on_invoice=frozenset({"VERIFY_PAYMENT"})).permitted  # different type is fine


def test_multiple_conflicting_conditions_strictest_wins_and_override_order():
    # claim + discount + low confidence + paid invoice: BLOCKED beats REQUIRES_REVIEW
    r = {"customer_reported_payment_status": "CUSTOMER_CLAIMS_PAID", "conversation_outcome": "DISCOUNT_REQUEST",
         "detected_blocker": "CLAIMED_ALREADY_PAID", "confidence_score": 0.3}
    ev = run(r, invoice_payment_status="PAID", invoice_balance_due_paise=0)
    assert ev.policy_status == PolicyStatus.BLOCKED and ev.proposed_task_type is None
    assert {"INVOICE_PAID", "PAYMENT_CLAIM_REQUIRES_VERIFICATION", "DISCOUNT_REQUIRES_FINANCE_REVIEW",
            "CONFIDENCE_BELOW_THRESHOLD"} <= set(codes(ev))
    # without the block, the discount override outranks the payment-claim override
    ev = run(r)
    assert ev.policy_status == PolicyStatus.REQUIRES_REVIEW and ev.proposed_task_type == TaskType.MANUAL_REVIEW
    assert {"APPROVE_DISCOUNT", "MARK_INVOICE_PAID"} <= set(ev.restricted_actions)


def test_deterministic_for_identical_inputs():
    case = {"conversation_outcome": "DISCOUNT_REQUEST", "detected_blocker": "NO_COMMITMENT", "confidence_score": 0.4}
    a, b = run(case), run(case)
    assert a == b and a.model_dump_json() == b.model_dump_json()
    assert codes(a) == codes(b) and a.restricted_actions == sorted(a.restricted_actions)


def test_model_supplied_policy_fields_are_ignored():
    forged = {"conversation_outcome": "DISCOUNT_REQUEST", "detected_blocker": "NO_COMMITMENT",
              "policy_status": "ALLOWED", "permitted": True, "human_review_required": False,
              "requires_human_confirmation": False, "approved": True, "task_type": "SCHEDULE_FOLLOW_UP"}
    ev = run(forged)
    assert ev.policy_status == PolicyStatus.REQUIRES_REVIEW and ev.proposed_task_type == TaskType.MANUAL_REVIEW
    assert ev.requires_human_confirmation is True


@pytest.mark.parametrize("days,expected", [(0, TaskPriority.MEDIUM), (30, TaskPriority.MEDIUM),
                                           (31, TaskPriority.HIGH), (90, TaskPriority.HIGH), (91, TaskPriority.URGENT)])
def test_priority_is_deterministic_from_overdue_age(days, expected):
    assert run(days_overdue=days).proposed_priority == expected

"""Deterministic financial policy engine (B5). Python is the enforcement authority.

Pure function of its inputs: no database access, no clock, no model calls, no network.
The LLM never supplies or overrides any value produced here. The engine decides whether a
resolution TASK may be created from an AI analysis; it can never change invoice money fields
(nothing in B5 does).

Rule priority (all rules are evaluated; the strictest outcome wins: BLOCKED > REQUIRES_REVIEW
> ALLOWED). Task-type overrides are applied in this order: P8 discount > P6 payment claim >
P5/P12 weak evidence / uncertain blocker. See docs/POLICY_ENGINE.md.
"""
import math
from dataclasses import dataclass, field
from datetime import datetime

from app.schemas.analysis import (
    ConversationOutcome as O,
    CustomerReportedPaymentStatus as P,
    DetectedBlocker as B,
    RecommendedActionType as A,
)
from app.schemas.common import PaymentStatus, TaskPriority, TaskType
from app.schemas.policy import PolicyEvaluation, PolicyReason, PolicyStatus

POLICY_VERSION = "1.0.0"

# Advisory B4 action -> the operational task type that tracks the human work.
ACTION_TO_TASK_TYPE: dict[str, TaskType] = {
    A.VERIFY_AND_SEND_DOCUMENT.value: TaskType.VERIFY_AND_SEND_DOCUMENT,
    A.REVIEW_INVOICE_DISCREPANCY.value: TaskType.REVIEW_INVOICE_DISPUTE,
    A.VERIFY_DELIVERY_RECORD.value: TaskType.REVIEW_INVOICE_DISPUTE,
    A.CHECK_PAYMENT_LEDGER.value: TaskType.VERIFY_PAYMENT,
    A.CHECK_APPROVAL_STATUS.value: TaskType.SCHEDULE_FOLLOW_UP,
    A.SCHEDULE_FOLLOW_UP.value: TaskType.SCHEDULE_FOLLOW_UP,
    A.CONTACT_CORRECT_PERSON.value: TaskType.CONTACT_CORRECT_PERSON,
    A.ESCALATE_TO_FINANCE.value: TaskType.MANUAL_REVIEW,
    A.MANUAL_REVIEW.value: TaskType.MANUAL_REVIEW,
    # NO_ACTION_RECOMMENDED intentionally absent: nothing to track.
}

# Things the system must never do on the strength of an AI analysis (informational contract).
FINANCIAL_RESTRICTIONS = [
    "MARK_INVOICE_PAID", "REDUCE_OUTSTANDING_BALANCE", "CREATE_PAYMENT_RECORD", "MODIFY_INVOICE_AMOUNT",
]


@dataclass(frozen=True)
class PolicyInput:
    analysis_status: str  # PROCESSING | COMPLETED | FAILED
    result: dict | None  # validated B4 AnalysisResult (as stored), or None
    invoice_payment_status: str  # CURRENT recorded status from the database
    invoice_balance_due_paise: int  # CURRENT balance from the database
    days_overdue: int
    confidence_threshold: float
    task_exists_for_analysis: bool = False
    active_task_types_on_invoice: frozenset[str] = field(default_factory=frozenset)


def _valid_confidence(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and 0 <= value <= 1


def evaluate_policy(inp: PolicyInput, evaluated_at: datetime) -> PolicyEvaluation:
    reasons: list[PolicyReason] = []
    restricted: set[str] = set(FINANCIAL_RESTRICTIONS)

    def add(rule_id: str, code: str, severity: str, message: str) -> None:
        reasons.append(PolicyReason(rule_id=rule_id, code=code, severity=severity, message=message))

    r = inp.result or {}
    # ---- P1: invoice state (blocks) -----------------------------------------------------
    if inp.invoice_payment_status == PaymentStatus.CANCELLED.value:
        add("P1", "INVOICE_CANCELLED", "BLOCK", "The invoice is cancelled; no recovery task may be created.")
    elif inp.invoice_payment_status == PaymentStatus.PAID.value:
        add("P1", "INVOICE_PAID", "BLOCK", "The invoice is recorded as paid; no recovery task may be created.")
    elif inp.invoice_balance_due_paise <= 0:
        add("P1", "NO_OUTSTANDING_BALANCE", "BLOCK", "The invoice has no outstanding balance.")
    # ---- P2: analysis usable ------------------------------------------------------------
    if inp.analysis_status != "COMPLETED" or not r:
        add("P2", "ANALYSIS_NOT_COMPLETED", "BLOCK", "Only a completed, validated analysis can be evaluated.")
    # ---- P14: duplicates ----------------------------------------------------------------
    if inp.task_exists_for_analysis:
        add("P14", "TASK_ALREADY_CREATED", "BLOCK", "A resolution task already exists for this analysis.")

    task_type: TaskType | None = None
    if r:
        blocker = r.get("detected_blocker")
        outcome = r.get("conversation_outcome")
        reported = r.get("customer_reported_payment_status")
        action = r.get("recommended_action_type")
        confidence = r.get("confidence_score")
        task_type = ACTION_TO_TASK_TYPE.get(action)

        if task_type is None:
            add("P3", "NO_TASK_FOR_ACTION", "BLOCK", "The recommended action does not map to a trackable task.")
        # ---- P4: confidence -------------------------------------------------------------
        if not _valid_confidence(confidence):
            add("P4", "CONFIDENCE_INVALID", "REVIEW", "The confidence score is missing or invalid.")
        elif confidence < inp.confidence_threshold:
            add("P4", "CONFIDENCE_BELOW_THRESHOLD", "REVIEW",
                f"Model confidence {confidence:.2f} is below the review threshold {inp.confidence_threshold:.2f} "
                "(a model self-assessment, not measured accuracy).")
        # ---- P5: evidence ---------------------------------------------------------------
        weak_evidence = not r.get("evidence")
        if weak_evidence:
            add("P5", "EVIDENCE_MISSING", "REVIEW", "The analysis has no verified transcript evidence.")
        # ---- P6: Rule A payment claim ---------------------------------------------------
        claim = (blocker == B.CLAIMED_ALREADY_PAID.value or outcome == O.CLAIMED_ALREADY_PAID.value
                 or reported == P.CUSTOMER_CLAIMS_PAID.value)
        if claim:
            add("P6", "PAYMENT_CLAIM_REQUIRES_VERIFICATION", "REVIEW",
                "The customer claims payment. This is an unverified statement; finance must verify the ledger. "
                "The invoice is not marked paid and its balance is unchanged.")
        # ---- P7: Rule B promise ---------------------------------------------------------
        promise = blocker == B.PROMISE_TO_PAY.value or outcome == O.PROMISE_TO_PAY.value
        if promise:
            if r.get("promised_payment_date"):
                add("P7", "PAYMENT_PROMISE_RECORDED", "INFO",
                    "A payment promise with a validated date is recorded. A promise is not a payment.")
            else:
                add("P7", "PAYMENT_PROMISE_WITHOUT_DATE", "REVIEW", "A payment promise has no determinable date.")
        # ---- P8: Rule C discount --------------------------------------------------------
        discount = outcome == O.DISCOUNT_REQUEST.value
        if discount:
            restricted.update({"APPROVE_DISCOUNT", "GRANT_PAYMENT_EXTENSION"})
            add("P8", "DISCOUNT_REQUIRES_FINANCE_REVIEW", "REVIEW",
                "A discount or concession was requested. It can never be approved by the system; only a "
                "finance review task may be created.")
        # ---- P9: Rule D disputes --------------------------------------------------------
        if (blocker in (B.INVOICE_MISMATCH.value, B.QUANTITY_DISPUTE.value)
                or outcome == O.INVOICE_DISPUTE.value):
            add("P9", "INVOICE_DISPUTE_REQUIRES_REVIEW", "REVIEW",
                "A discrepancy or dispute was reported. Invoice values are never changed automatically.")
        # ---- P10: Rule E documents ------------------------------------------------------
        if (blocker in (B.MISSING_PO.value, B.MISSING_GRN.value) or action == A.VERIFY_AND_SEND_DOCUMENT.value
                or outcome == O.MISSING_DOCUMENT.value):
            restricted.add("SEND_DOCUMENT_EXTERNALLY")
            add("P10", "DOCUMENT_HANDLING_REQUIRES_REVIEW", "REVIEW",
                "A document is involved. The task is to locate and verify it; nothing is sent by the system.")
        # ---- P11: wrong contact ---------------------------------------------------------
        if blocker == B.WRONG_CONTACT.value or outcome == O.WRONG_CONTACT.value:
            add("P11", "WRONG_CONTACT_REQUIRES_REVIEW", "REVIEW", "The participant may not be the right contact.")
        # ---- P12: uncertain classification ---------------------------------------------
        uncertain = blocker in (B.UNDETERMINED.value, B.OTHER.value)
        if uncertain or outcome in (O.UNCLEAR.value, O.REQUESTED_HUMAN.value):
            add("P12", "UNCERTAIN_CLASSIFICATION", "REVIEW", "The analysis is uncertain or a human was requested.")
        # ---- P13: B4's own review requirement ------------------------------------------
        if r.get("human_review_required"):
            add("P13", "ANALYSIS_REQUIRES_HUMAN_REVIEW", "REVIEW", "The analysis flagged mandatory human review.")
        # ---- P15: duplicate active work on the invoice ---------------------------------
        # (type is resolved below, after overrides)

        # Task-type overrides, strongest first.
        if task_type is not None:
            if discount:
                task_type = TaskType.MANUAL_REVIEW
            elif claim:
                task_type = TaskType.VERIFY_PAYMENT
            elif weak_evidence or uncertain:
                task_type = TaskType.MANUAL_REVIEW

    if task_type is not None and task_type.value in inp.active_task_types_on_invoice:
        add("P15", "DUPLICATE_ACTIVE_TASK", "BLOCK",
            f"An open {task_type.value} task already exists for this invoice.")

    blocked = any(x.severity == "BLOCK" for x in reasons)
    review = any(x.severity == "REVIEW" for x in reasons)
    if blocked:
        status = PolicyStatus.BLOCKED
    elif review:
        status = PolicyStatus.REQUIRES_REVIEW
    else:
        status = PolicyStatus.ALLOWED
    permitted = not blocked
    proposed = task_type if permitted else None

    return PolicyEvaluation(
        policy_version=POLICY_VERSION,
        policy_status=status,
        permitted=permitted,
        human_review_required=status == PolicyStatus.REQUIRES_REVIEW,
        requires_human_confirmation=True,  # B5: every AI-derived task needs an explicit human approval
        proposed_task_type=proposed,
        proposed_priority=task_priority(inp, r) if proposed else None,
        allowed_task_types=[proposed] if proposed else [],
        blocked_task_types=[t for t in TaskType if t != proposed],
        restricted_actions=sorted(restricted),
        policy_reasons=reasons,
        evaluated_at=evaluated_at,
    )


def task_priority(inp: PolicyInput, r: dict) -> TaskPriority:
    """Deterministic priority; never derived from model free text."""
    if inp.days_overdue > 90:
        return TaskPriority.URGENT
    sensitive = (r.get("customer_reported_payment_status") == P.CUSTOMER_CLAIMS_PAID.value
                 or r.get("conversation_outcome") in (O.DISCOUNT_REQUEST.value, O.INVOICE_DISPUTE.value)
                 or r.get("detected_blocker") in (B.INVOICE_MISMATCH.value, B.QUANTITY_DISPUTE.value))
    if sensitive or inp.days_overdue > 30:
        return TaskPriority.HIGH
    if r.get("detected_blocker") == B.PROMISE_TO_PAY.value and r.get("promised_payment_date"):
        return TaskPriority.LOW
    return TaskPriority.MEDIUM

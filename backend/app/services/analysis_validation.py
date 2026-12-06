"""Deterministic validation of model output. The model is never trusted.

* validate_analysis_evidence: every quote must really exist in the referenced entry.
* check_consistency: contradictory results are REJECTED, never silently repaired.
* downgrade_if_unsupported: a blocker with no evidence becomes UNDETERMINED + human review.
* compute_human_review: mandatory backend rules the model cannot override.
"""
import re
import unicodedata
from datetime import date, timedelta

from app.core.exceptions import AppError
from app.schemas.analysis import (
    ConversationOutcome as O,
    CustomerReportedPaymentStatus as P,
    DetectedBlocker as B,
    ModelAnalysisResult,
    RecommendedActionType as A,
)


class AnalysisValidationError(AppError):
    def __init__(self, status_code: int, code: str, message: str, issues: list[str]):
        super().__init__(status_code, code, message, {"issues": issues})
        self.issues = issues


def _norm(text: str) -> str:
    """Canonical Unicode (NFC) + whitespace normalisation only. Kannada/Hindi text has several canonically
    equivalent encodings (e.g. nukta and vowel-sign sequences), so a faithful quote must not fail on that;
    case, punctuation and spelling must still match exactly (no paraphrase, translation or correction)."""
    return " ".join(unicodedata.normalize("NFC", text).split())


def validate_analysis_evidence(result: ModelAnalysisResult, entries: list[dict]) -> None:
    """entries: sanitised inference copies [{'transcript_entry_id','speaker','text'}]."""
    by_id = {e["transcript_entry_id"]: e for e in entries}
    issues: list[str] = []
    for i, ev in enumerate(result.evidence):
        entry = by_id.get(ev.transcript_entry_id)
        if entry is None:
            issues.append(f"evidence[{i}]: unknown transcript_entry_id")
        elif entry["speaker"] != ev.speaker:
            issues.append(f"evidence[{i}]: speaker does not match the referenced entry")
        elif not _norm(ev.exact_quote) or _norm(ev.exact_quote) not in _norm(entry["text"]):
            issues.append(f"evidence[{i}]: quote not found in the referenced entry")
    if issues:
        raise AnalysisValidationError(
            502, "ANALYSIS_EVIDENCE_INVALID", "Model evidence could not be verified against the transcript", issues
        )


def check_consistency(result: ModelAnalysisResult, session_end_date: date) -> None:
    issues: list[str] = []
    r = result
    if r.conversation_outcome == O.CLAIMED_ALREADY_PAID and r.customer_reported_payment_status != P.CUSTOMER_CLAIMS_PAID:
        issues.append("outcome CLAIMED_ALREADY_PAID requires customer_reported_payment_status CUSTOMER_CLAIMS_PAID")
    if r.conversation_outcome == O.PROMISE_TO_PAY and r.customer_reported_payment_status == P.CUSTOMER_CLAIMS_PAID:
        issues.append("outcome PROMISE_TO_PAY contradicts customer_reported_payment_status CUSTOMER_CLAIMS_PAID")
    if (r.detected_blocker == B.CLAIMED_ALREADY_PAID) != (r.conversation_outcome == O.CLAIMED_ALREADY_PAID):
        issues.append("detected_blocker and conversation_outcome disagree about a claimed payment")
    if (r.detected_blocker == B.PROMISE_TO_PAY) != (r.conversation_outcome == O.PROMISE_TO_PAY):
        issues.append("detected_blocker and conversation_outcome disagree about a payment promise")
    if r.promised_payment_date is not None:
        if r.customer_reported_payment_status != P.PROMISE_TO_PAY:
            issues.append("promised_payment_date requires customer_reported_payment_status PROMISE_TO_PAY")
        if r.promised_payment_date < session_end_date:
            issues.append("promised_payment_date is before the conversation date")
        if r.promised_payment_date > session_end_date + timedelta(days=366):
            issues.append("promised_payment_date is implausibly far in the future")
    if r.detected_blocker == B.UNDETERMINED and r.confidence_score > 0.6:
        issues.append("UNDETERMINED blocker is inconsistent with a high confidence_score")
    if issues:
        raise AnalysisValidationError(
            502, "MODEL_OUTPUT_VALIDATION_FAILED", "Model output is internally inconsistent", issues
        )


AGENT_SPEAKER = "agent"  # the SDK's Speaker type is exactly 'agent' | 'user' (@heykoalaai/client)


def _participant_evidence(result: ModelAnalysisResult) -> bool:
    return any(ev.speaker != AGENT_SPEAKER for ev in result.evidence)


def downgrade_if_unsupported(result: ModelAnalysisResult) -> tuple[ModelAnalysisResult, list[str]]:
    """A specific blocker is not trusted without PARTICIPANT evidence: with no evidence, or with evidence that
    is only the assistant's own lines (its interpretation, not a customer statement), it becomes UNDETERMINED
    and goes to manual review."""
    if result.detected_blocker == B.UNDETERMINED:
        return result, []
    original = result.detected_blocker.value
    if not result.evidence:
        note = f"Asserted blocker {original} had no supporting transcript evidence and was downgraded to UNDETERMINED."
        missing = f"Transcript evidence for the claimed blocker ({original})."
    elif not _participant_evidence(result):
        note = (f"Asserted blocker {original} was supported only by the assistant's own lines (an interpretation, "
                "not a statement by the participant) and was downgraded to UNDETERMINED.")
        missing = f"A clear statement or confirmation by the participant for the claimed blocker ({original})."
    else:
        return result, []
    downgraded = result.model_copy(update={
        "detected_blocker": B.UNDETERMINED,
        "conversation_outcome": O.UNCLEAR,
        "customer_reported_payment_status": P.UNCLEAR,
        "recommended_action_type": A.MANUAL_REVIEW,
        "recommended_action": "Review the conversation manually; the analysis could not support a specific blocker.",
        "promised_payment_date": None,
        "confidence_score": min(result.confidence_score, 0.4),
        "human_review_required": True,
        "missing_information": (result.missing_information + [missing])[:8],
    })
    return downgraded, [note]


_GRN = re.compile(r"\bgrn\b|goods?\s+receipt|goods?\s+received\s+note|receiving\s+note", re.I)
_PO = re.compile(r"\bpo\b|purchase\s+order", re.I)


def evidence_weak_for_blocker(result: ModelAnalysisResult) -> bool:
    pattern = {B.MISSING_GRN: _GRN, B.MISSING_PO: _PO}.get(result.detected_blocker)
    if pattern is None:
        return False
    return not any(pattern.search(ev.exact_quote) for ev in result.evidence)


def compute_human_review(
    result: ModelAnalysisResult, *, threshold: float, injection_suspected: bool,
    evidence_incomplete: bool,
) -> tuple[bool, list[str], str | None]:
    """Mandatory backend rules. The model's own request can add review but never remove it."""
    t: list[str] = []
    if result.human_review_required:
        t.append("model_requested_review")
    if result.confidence_score < threshold:
        t.append("low_confidence")
    if result.detected_blocker == B.UNDETERMINED:
        t.append("blocker_undetermined")
    if result.detected_blocker == B.OTHER:
        t.append("blocker_other")
    if (B.CLAIMED_ALREADY_PAID == result.detected_blocker or O.CLAIMED_ALREADY_PAID == result.conversation_outcome
            or P.CUSTOMER_CLAIMS_PAID == result.customer_reported_payment_status):
        t.append("customer_claims_payment")
    if result.conversation_outcome == O.INVOICE_DISPUTE or result.detected_blocker == B.INVOICE_MISMATCH:
        t.append("invoice_dispute")
    if result.detected_blocker == B.QUANTITY_DISPUTE:
        t.append("quantity_or_quality_dispute")
    if result.conversation_outcome == O.DISCOUNT_REQUEST:
        t.append("discount_or_concession_requested")
    if result.detected_blocker == B.WRONG_CONTACT or result.conversation_outcome == O.WRONG_CONTACT:
        t.append("wrong_contact")
    if result.conversation_outcome == O.REQUESTED_HUMAN:
        t.append("human_requested")
    if evidence_incomplete:
        t.append("evidence_incomplete")
    if (result.recommended_action_type == A.VERIFY_AND_SEND_DOCUMENT
            or result.detected_blocker in (B.MISSING_PO, B.MISSING_GRN)):
        t.append("external_document_handling")
    if result.recommended_action_type in (A.MANUAL_REVIEW, A.ESCALATE_TO_FINANCE):
        t.append("manual_or_escalated_action")
    if (result.conversation_outcome == O.UNCLEAR
            or result.customer_reported_payment_status == P.UNCLEAR
            or (result.detected_blocker == B.PROMISE_TO_PAY and result.promised_payment_date is None)):
        t.append("ambiguous_response")
    if injection_suspected:
        t.append("suspected_prompt_injection")
    required = bool(t)
    reason = result.human_review_reason
    if required and not reason:
        reason = "Human review required by RecoverAI rules: " + ", ".join(t).replace("_", " ") + "."
    return required, t, reason

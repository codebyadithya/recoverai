"""Human review workflow (B5): persisted decisions, policy re-evaluation and task creation.

Guarantees
* The backend ALWAYS reloads the analysis + invoice and re-runs the policy; nothing the client
  says about policy is trusted.
* Review row, task row and audit events are written in ONE transaction; any failure rolls all
  of it back (no "task created" event without a committed task).
* Duplicate protection is layered: Idempotency-Key (unique), partial UNIQUE indexes (one
  terminal decision per analysis; one task per analysis and per review) and app-level checks.
* Nothing here touches invoice payment fields.

Review state machine (derived from stored decisions; PENDING is never a stored row):
    PENDING -> APPROVED | REJECTED | MANUAL_REVIEW_REQUIRED
    MANUAL_REVIEW_REQUIRED -> APPROVED | REJECTED
    APPROVED, REJECTED are terminal (a changed mind needs a NEW analysis).

Reviewer identity: the API has no authentication yet, so `reviewer_label` is an UNVERIFIED
free-text label and `reviewer_verified` is always false. This is not production authorization.
"""
import logging
import re
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import AppError, NotFoundError
from app.database import repositories as repo
from app.database.models import (
    AnalysisReview, Invoice, ResolutionTask, VoiceAnalysis, VoiceSession,
)
from app.schemas.common import TaskStatus, TaskType
from app.schemas.policy import (
    PolicyEvaluation, PolicyStatus, PolicyView, ReviewDecision, ReviewRecord, ReviewRequest,
    ReviewResponse, ReviewStatus,
)
from app.schemas.task import TaskResponse
from app.services import invoice_service
from app.services.policy_engine import PolicyInput, evaluate_policy

logger = logging.getLogger("recoverai.review")

_KEY_RE = re.compile(r"^[A-Za-z0-9_.:\-]{8,128}$")
ACTIVE_TASK_STATUSES = (TaskStatus.OPEN.value, TaskStatus.IN_PROGRESS.value, TaskStatus.AWAITING_APPROVAL.value)
MIN_APPROVAL_COMMENT = 10

TASK_TITLES = {
    TaskType.VERIFY_AND_SEND_DOCUMENT: "Locate and verify requested document",
    TaskType.REVIEW_INVOICE_DISPUTE: "Investigate invoice discrepancy or delivery issue",
    TaskType.VERIFY_PAYMENT: "Verify customer-reported payment against the ledger",
    TaskType.SCHEDULE_FOLLOW_UP: "Schedule customer follow-up",
    TaskType.CONTACT_CORRECT_PERSON: "Find and contact the correct customer person",
    TaskType.MANUAL_REVIEW: "Finance manual review",
}

STATE_TRANSITIONS: dict[ReviewStatus, list[ReviewDecision]] = {
    ReviewStatus.PENDING: [ReviewDecision.APPROVE, ReviewDecision.REJECT, ReviewDecision.REQUEST_MANUAL_REVIEW],
    ReviewStatus.MANUAL_REVIEW_REQUIRED: [ReviewDecision.APPROVE, ReviewDecision.REJECT],
    ReviewStatus.APPROVED: [],
    ReviewStatus.REJECTED: [],
}
_DECISION_STATUS = {
    ReviewDecision.APPROVE: ReviewStatus.APPROVED,
    ReviewDecision.REJECT: ReviewStatus.REJECTED,
    ReviewDecision.REQUEST_MANUAL_REVIEW: ReviewStatus.MANUAL_REVIEW_REQUIRED,
}


# --------------------------------------------------------------------------- helpers
def review_state(reviews: list[AnalysisReview]) -> ReviewStatus:
    statuses = {r.status for r in reviews}
    if ReviewStatus.APPROVED.value in statuses:
        return ReviewStatus.APPROVED
    if ReviewStatus.REJECTED.value in statuses:
        return ReviewStatus.REJECTED
    if ReviewStatus.MANUAL_REVIEW_REQUIRED.value in statuses:
        return ReviewStatus.MANUAL_REVIEW_REQUIRED
    return ReviewStatus.PENDING


def _reviews_for(db: Session, analysis_id: str) -> list[AnalysisReview]:
    return list(db.scalars(
        select(AnalysisReview).where(AnalysisReview.analysis_id == analysis_id)
        .order_by(AnalysisReview.created_at, AnalysisReview.id)
    ))


def _task_for_analysis(db: Session, analysis_id: str) -> ResolutionTask | None:
    return db.scalar(select(ResolutionTask).where(ResolutionTask.analysis_id == analysis_id))


def _load(db: Session, analysis_id: str) -> tuple[VoiceAnalysis, Invoice, VoiceSession]:
    analysis = repo.get_analysis(db, analysis_id)
    if analysis is None:
        raise NotFoundError("Analysis not found", "ANALYSIS_NOT_FOUND")
    session = db.get(VoiceSession, analysis.voice_session_id)
    invoice = db.get(Invoice, analysis.invoice_id)
    if session is None or invoice is None or session.invoice_id != analysis.invoice_id:
        raise AppError(409, "ANALYSIS_CONTEXT_INVALID", "The analysis does not match its voice session and invoice")
    return analysis, invoice, session


def evaluate_for(db: Session, settings: Settings, analysis: VoiceAnalysis, invoice: Invoice,
                 today: date, now: datetime) -> PolicyEvaluation:
    """Fresh policy evaluation from CURRENT database state."""
    active_types = frozenset(db.scalars(
        select(ResolutionTask.task_type).where(
            ResolutionTask.invoice_id == invoice.id, ResolutionTask.status.in_(ACTIVE_TASK_STATUSES))
    ))
    inp = PolicyInput(
        analysis_status=analysis.status,
        result=analysis.result_json,
        invoice_payment_status=invoice.payment_status,
        invoice_balance_due_paise=invoice_service.balance_due(invoice),
        days_overdue=invoice_service.days_overdue(invoice, today),
        confidence_threshold=settings.analysis_confidence_threshold,
        task_exists_for_analysis=_task_for_analysis(db, analysis.id) is not None,
        active_task_types_on_invoice=active_types,
    )
    return evaluate_policy(inp, now)


def _record(r: AnalysisReview) -> ReviewRecord:
    return ReviewRecord(
        review_id=r.id, analysis_id=r.analysis_id, invoice_id=r.invoice_id,
        decision=r.decision, status=r.status, comment=r.comment, rejection_reason=r.rejection_reason,
        reviewer_label=r.reviewer_label, reviewer_verified=False, policy_version=r.policy_version,
        policy_status=r.policy_status, created_at=r.created_at, decided_at=r.decided_at,
    )


def _task_view(task: ResolutionTask | None) -> TaskResponse | None:
    return TaskResponse.model_validate(task) if task else None


def get_policy_view(db: Session, settings: Settings, analysis_id: str, today: date, now: datetime) -> PolicyView:
    """Read-only. Does not write anything (no audit event for a GET)."""
    analysis, invoice, _ = _load(db, analysis_id)
    reviews = _reviews_for(db, analysis.id)
    state = review_state(reviews)
    return PolicyView(
        analysis_id=analysis.id, invoice_id=invoice.id, analysis_status=analysis.status,
        review_state=state, allowed_next_decisions=STATE_TRANSITIONS[state],
        policy=evaluate_for(db, settings, analysis, invoice, today, now),
        reviews=[_record(r) for r in reviews], task=_task_view(_task_for_analysis(db, analysis.id)),
    )


def _task_content(invoice: Invoice, analysis: VoiceAnalysis, task_type: TaskType, policy: PolicyEvaluation) -> tuple[str, str]:
    r = analysis.result_json
    title = f"{TASK_TITLES[task_type]} - {invoice.invoice_number}"[:200]
    lines = [
        f"Created from AI analysis {analysis.id} after human approval. This task tracks work for a person to do; "
        "no action has been taken by the system.",
        f"Customer-reported payment status (UNVERIFIED statement, not a ledger fact): {r['customer_reported_payment_status']}.",
        f"Summary: {r['customer_explanation_summary']}",
        f"Advisory recommendation: {r['recommended_action']}",
    ]
    if r.get("promised_payment_date"):
        lines.append(f"Customer-stated promised payment date: {r['promised_payment_date']} (a promise, not a payment).")
    if policy.restricted_actions:
        lines.append("Not permitted by policy for this workflow: " + ", ".join(policy.restricted_actions) + ".")
    return title, "\n".join(lines)


def _activity_meta(analysis: VoiceAnalysis, review: AnalysisReview | None = None, **extra) -> dict:
    meta = {"analysis_id": analysis.id, "voice_session_id": analysis.voice_session_id}
    if review is not None:
        meta["review_id"] = review.id
    meta.update(extra)
    return meta


def _validate_key(key: str | None) -> str:
    if not key or not _KEY_RE.match(key):
        raise AppError(422, "VALIDATION_ERROR",
                       "Idempotency-Key header is required (8-128 chars: letters, digits, _ . : -)")
    return key


def _reuse(db: Session, review: AnalysisReview, payload: ReviewRequest, analysis_id: str) -> ReviewResponse:
    if review.analysis_id != analysis_id or review.decision != payload.decision.value:
        raise AppError(409, "REVIEW_IDEMPOTENCY_CONFLICT",
                       "This Idempotency-Key was already used for a different review request")
    return _response(db, review, reused=True)


def _response(db: Session, review: AnalysisReview, reused: bool) -> ReviewResponse:
    task = db.scalar(select(ResolutionTask).where(ResolutionTask.review_id == review.id))
    return ReviewResponse(**_record(review).model_dump(), reused=reused,
                          policy=PolicyEvaluation.model_validate(review.policy_snapshot), task=_task_view(task))


# --------------------------------------------------------------------------- main entry
def submit_review(db: Session, settings: Settings, analysis_id: str, payload: ReviewRequest,
                  idempotency_key: str | None, today: date, now: datetime) -> ReviewResponse:
    key = _validate_key(idempotency_key)
    analysis, invoice, session = _load(db, analysis_id)

    prior = db.scalar(select(AnalysisReview).where(AnalysisReview.idempotency_key == key))
    if prior is not None:
        return _reuse(db, prior, payload, analysis.id)

    if analysis.status != "COMPLETED" or not analysis.result_json:
        raise AppError(409, "ANALYSIS_NOT_COMPLETED", "Only a completed analysis can be reviewed",
                       {"analysis_status": analysis.status})

    reviews = _reviews_for(db, analysis.id)
    state = review_state(reviews)
    if payload.decision not in STATE_TRANSITIONS[state]:
        if state in (ReviewStatus.APPROVED, ReviewStatus.REJECTED):
            terminal = next(r for r in reviews if r.status == state.value)
            raise AppError(409, "REVIEW_ALREADY_DECIDED", "This analysis has already been decided",
                           {"review_id": terminal.id, "status": state.value})
        raise AppError(409, "INVALID_REVIEW_TRANSITION",
                       f"Decision {payload.decision.value} is not allowed while the review is {state.value}",
                       {"state": state.value, "allowed": [d.value for d in STATE_TRANSITIONS[state]]})

    policy = evaluate_for(db, settings, analysis, invoice, today, now)
    reason_codes = [x.code for x in policy.policy_reasons]

    if payload.decision == ReviewDecision.APPROVE:
        if policy.policy_status == PolicyStatus.BLOCKED:
            # Persist the refusal (separately from any business change) and reject.
            repo.add_activity(db, invoice.id, "POLICY_EVALUATED", "Policy evaluated for an approval attempt.",
                              _activity_meta(analysis, policy_status=policy.policy_status.value,
                                             policy_version=policy.policy_version, reason_codes=reason_codes))
            repo.add_activity(db, invoice.id, "POLICY_BLOCKED_ACTION", "Approval refused by policy.",
                              _activity_meta(analysis, policy_status="BLOCKED", reason_codes=reason_codes,
                                             actor_label=payload.reviewer_label, actor_verified=False))
            db.commit()
            raise AppError(409, "POLICY_BLOCKED", "Policy does not permit creating a task from this analysis",
                           {"policy_status": "BLOCKED", "reasons": reason_codes})
        if policy.policy_status == PolicyStatus.REQUIRES_REVIEW and len(payload.comment or "") < MIN_APPROVAL_COMMENT:
            raise AppError(422, "REVIEW_COMMENT_REQUIRED",
                           f"Approving an analysis that requires review needs a comment of at least {MIN_APPROVAL_COMMENT} characters",
                           {"policy_status": policy.policy_status.value, "reasons": reason_codes})

    status = _DECISION_STATUS[payload.decision]
    review = AnalysisReview(
        analysis_id=analysis.id, invoice_id=invoice.id, decision=payload.decision.value, status=status.value,
        idempotency_key=key, comment=payload.comment, rejection_reason=payload.rejection_reason,
        reviewer_label=payload.reviewer_label, policy_version=policy.policy_version,
        policy_status=policy.policy_status.value, policy_snapshot=policy.model_dump(mode="json"),
        created_at=now, decided_at=now,
    )
    try:
        db.add(review)
        db.flush()
        repo.add_activity(db, invoice.id, "POLICY_EVALUATED", "Policy evaluated for a review decision.",
                          _activity_meta(analysis, review, policy_status=policy.policy_status.value,
                                         policy_version=policy.policy_version, reason_codes=reason_codes))
        actor = {"actor_label": payload.reviewer_label, "actor_verified": False}
        task = None
        if payload.decision == ReviewDecision.APPROVE:
            task_type = policy.proposed_task_type
            title, description = _task_content(invoice, analysis, task_type, policy)
            task = repo.add_task(
                db, invoice_id=invoice.id, title=title, description=description, task_type=task_type.value,
                priority=policy.proposed_priority.value, status=TaskStatus.OPEN.value, assigned_to=None,
                due_at=None, requires_approval=False, analysis_id=analysis.id, review_id=review.id,
                voice_session_id=session.id,
            )
            repo.add_activity(db, invoice.id, "REVIEW_APPROVED", "Analysis recommendation approved by a reviewer.",
                              _activity_meta(analysis, review, policy_status=policy.policy_status.value,
                                             has_comment=bool(payload.comment), **actor))
            repo.add_activity(db, invoice.id, "RESOLUTION_TASK_CREATED", f"Resolution task created: {task.title}",
                              _activity_meta(analysis, review, task_id=task.id, task_type=task.task_type,
                                             priority=task.priority))
        elif payload.decision == ReviewDecision.REJECT:
            repo.add_activity(db, invoice.id, "REVIEW_REJECTED", "Analysis recommendation rejected by a reviewer.",
                              _activity_meta(analysis, review, policy_status=policy.policy_status.value, **actor))
        else:
            repo.add_activity(db, invoice.id, "MANUAL_REVIEW_REQUIRED", "Further manual review requested.",
                              _activity_meta(analysis, review, policy_status=policy.policy_status.value, **actor))
        db.commit()
    except IntegrityError:
        db.rollback()
        return _resolve_conflict(db, key, payload, analysis.id)
    except Exception:
        db.rollback()  # nothing from this request survives
        raise
    logger.info("Review %s recorded (decision=%s, analysis=%s)", review.id, payload.decision.value, analysis.id)
    return _response(db, review, reused=False)


def _resolve_conflict(db: Session, key: str, payload: ReviewRequest, analysis_id: str) -> ReviewResponse:
    """A unique constraint fired (concurrent request). Report the truth, create nothing."""
    prior = db.scalar(select(AnalysisReview).where(AnalysisReview.idempotency_key == key))
    if prior is not None:
        return _reuse(db, prior, payload, analysis_id)
    state_reviews = _reviews_for(db, analysis_id)
    state = review_state(state_reviews)
    if state in (ReviewStatus.APPROVED, ReviewStatus.REJECTED):
        terminal = next(r for r in state_reviews if r.status == state.value)
        raise AppError(409, "REVIEW_ALREADY_DECIDED", "This analysis has already been decided",
                       {"review_id": terminal.id, "status": state.value})
    if _task_for_analysis(db, analysis_id) is not None:
        raise AppError(409, "TASK_ALREADY_CREATED", "A task already exists for this analysis")
    raise AppError(409, "INVALID_REVIEW_TRANSITION", "The review state changed concurrently; reload and retry")

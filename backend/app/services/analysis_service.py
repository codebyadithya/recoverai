"""Orchestrates one invoice analysis: load -> sanitise -> persist PROCESSING -> ONE model call
-> validate -> persist COMPLETED/FAILED (+ activity) atomically.

SAFETY: this module never writes to invoice payment fields (payment_status, paid_amount_paise).
Model output is analysis data only and nothing it says is executed.
"""
import json
import logging
import re
from datetime import date, datetime, timedelta, timezone

import httpx
import openai
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import AppError, NotFoundError
from app.database import repositories as repo
from app.database.models import Invoice, VoiceAnalysis, VoiceSession, VoiceTranscriptEntry, utcnow
from app.schemas.analysis import (
    AnalysisError,
    AnalysisResponse,
    AnalysisResult,
    AnalysisResultView,
    AnalysisUsage,
    ModelAnalysisResult,
    analysis_json_schema,
)
from app.schemas.common import PaymentStatus
from app.services import analysis_prompt, analysis_validation as val, invoice_service, model_gateway_service as gw
from app.services import transcript_privacy as privacy

logger = logging.getLogger("recoverai.analysis")

_KEY_RE = re.compile(r"^[A-Za-z0-9_.:\-]{8,128}$")
_FENCE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL | re.IGNORECASE)

ERROR_MESSAGES = {
    "MODEL_AUTHENTICATION_FAILED": "The model gateway rejected the server credentials.",
    "MODEL_RATE_LIMITED": "The model gateway rate-limited the request.",
    "MODEL_PROVIDER_UNAVAILABLE": "The model gateway was unavailable.",
    "MODEL_TIMEOUT": "The model request timed out.",
    "MODEL_EMPTY_RESPONSE": "The model returned an empty response.",
    "MODEL_INVALID_JSON": "The model did not return valid JSON.",
    "MODEL_OUTPUT_VALIDATION_FAILED": "The model output failed validation.",
    "ANALYSIS_EVIDENCE_INVALID": "The model evidence could not be verified against the transcript.",
    "ANALYSIS_ABANDONED": "The analysis did not finish and was marked failed.",
}


def _validate_key(key: str | None) -> str:
    if not key or not _KEY_RE.match(key):
        raise AppError(422, "VALIDATION_ERROR",
                       "Idempotency-Key header is required (8-128 chars: letters, digits, _ . : -)")
    return key


def _stale(analysis: VoiceAnalysis, settings: Settings) -> bool:
    limit = timedelta(seconds=settings.forgex_model_timeout_seconds * 2 + 30)
    return utcnow() - analysis.created_at > limit


def _expire_if_stale(db: Session, analysis: VoiceAnalysis, settings: Settings) -> None:
    if analysis.status == "PROCESSING" and _stale(analysis, settings):
        analysis.status, analysis.error_code, analysis.completed_at = "FAILED", "ANALYSIS_ABANDONED", utcnow()
        db.commit()


# ---------------------------------------------------------------------------
def to_response(db: Session, analysis: VoiceAnalysis, reused: bool) -> AnalysisResponse:
    """Builds the API view. The recorded payment status is read LIVE from the invoice."""
    result = None
    if analysis.status == "COMPLETED" and analysis.result_json:
        invoice = db.get(Invoice, analysis.invoice_id)
        result = AnalysisResultView(
            **AnalysisResult.model_validate(analysis.result_json).model_dump(),
            recorded_invoice_payment_status=PaymentStatus(invoice.payment_status),
        )
    error = None
    if analysis.status == "FAILED":
        code = analysis.error_code or "ANALYSIS_FAILED"
        error = AnalysisError(code=code, message=ERROR_MESSAGES.get(code, "The analysis failed."))
    return AnalysisResponse(
        analysis_id=analysis.id, voice_session_id=analysis.voice_session_id, invoice_id=analysis.invoice_id,
        status=analysis.status, reused=reused, provider_gateway=analysis.provider_gateway,
        requested_model=analysis.requested_model, model=analysis.reported_model,
        provider_response_id=analysis.provider_response_id, prompt_version=analysis.prompt_version,
        schema_version=analysis.schema_version, result=result,
        usage=AnalysisUsage(input_tokens=analysis.input_tokens, output_tokens=analysis.output_tokens,
                            total_tokens=analysis.total_tokens, latency_ms=analysis.latency_ms),
        error=error, created_at=analysis.created_at, completed_at=analysis.completed_at,
    )


def _existing_for_key(db, settings, analysis: VoiceAnalysis, session_id: str) -> tuple[VoiceAnalysis, bool]:
    if analysis.voice_session_id != session_id:
        raise AppError(409, "ANALYSIS_IDEMPOTENCY_CONFLICT",
                       "This Idempotency-Key was already used for a different voice session")
    _expire_if_stale(db, analysis, settings)
    if analysis.status == "PROCESSING":
        raise AppError(409, "ANALYSIS_ALREADY_PROCESSING",
                       "An analysis with this Idempotency-Key is still processing",
                       {"analysis_id": analysis.id})
    return analysis, True


def _load_context(db: Session, session_id: str):
    session = db.get(VoiceSession, session_id)
    if session is None:
        raise NotFoundError("Voice session not found", "VOICE_SESSION_NOT_FOUND")
    return session


def _record_failure(db: Session, analysis: VoiceAnalysis, code: str, completion=None) -> None:
    analysis.status, analysis.error_code, analysis.completed_at = "FAILED", code, utcnow()
    if completion is not None:
        analysis.reported_model = completion.reported_model
        analysis.provider_response_id = completion.response_id
        analysis.input_tokens, analysis.output_tokens = completion.input_tokens, completion.output_tokens
        analysis.total_tokens, analysis.latency_ms = completion.total_tokens, completion.latency_ms
    repo.add_activity(
        db, analysis.invoice_id, "VOICE_ANALYSIS_FAILED", "Voice conversation analysis failed.",
        {"analysis_id": analysis.id, "voice_session_id": analysis.voice_session_id, "error_code": code},
    )
    db.commit()


def analyze_session(
    db: Session, settings: Settings, session_id: str, idempotency_key: str | None, today: date,
    client: openai.OpenAI | None = None,
) -> tuple[VoiceAnalysis, bool]:
    """Returns (analysis, reused). Raises AppError for every failure path."""
    key = _validate_key(idempotency_key)
    session = _load_context(db, session_id)

    existing = repo.get_analysis_by_key(db, key)
    if existing is not None:
        return _existing_for_key(db, settings, existing, session_id)

    if session.status != "ENDED":
        raise AppError(409, "VOICE_SESSION_NOT_ENDED",
                       "Only completed (ENDED) voice sessions can be analysed", {"status": session.status})
    invoice = db.get(Invoice, session.invoice_id)
    if invoice is None or invoice.id != session.invoice_id:
        raise AppError(409, "ANALYSIS_CONTEXT_INVALID", "The session's invoice could not be loaded")

    rows = db.scalars(
        select(VoiceTranscriptEntry).where(
            VoiceTranscriptEntry.voice_session_id == session.id, VoiceTranscriptEntry.is_final.is_(True)
        ).order_by(VoiceTranscriptEntry.sequence)
    ).all()
    if not rows:
        raise AppError(409, "TRANSCRIPT_NOT_AVAILABLE", "This session has no final transcript entries to analyse")
    if len(rows) > settings.forgex_model_max_transcript_entries:
        raise AppError(422, "TRANSCRIPT_TOO_LARGE", "Transcript has too many entries to analyse",
                       {"entries": len(rows), "max_entries": settings.forgex_model_max_transcript_entries})

    gw.require_configured(settings)

    raw_entries = [{"transcript_entry_id": r.id, "speaker": r.speaker, "text": r.text} for r in rows]
    entries, redactions = privacy.sanitise_entries(raw_entries)
    total_chars = sum(len(e["text"]) for e in entries)
    if total_chars > settings.forgex_model_max_transcript_chars:
        raise AppError(422, "TRANSCRIPT_TOO_LARGE", "Transcript is too long to analyse",
                       {"characters": total_chars, "max_characters": settings.forgex_model_max_transcript_chars})
    fingerprint = privacy.transcript_fingerprint(entries)

    other = repo.processing_analysis_for_session(db, session.id)
    if other is not None:
        _expire_if_stale(db, other, settings)
        if other.status == "PROCESSING":
            raise AppError(409, "ANALYSIS_ALREADY_PROCESSING",
                           "Another analysis of this session is still processing", {"analysis_id": other.id})

    analysis = VoiceAnalysis(
        invoice_id=invoice.id, voice_session_id=session.id, status="PROCESSING", idempotency_key=key,
        provider_gateway=gw.GATEWAY_ID, requested_model=settings.forgex_model_id,
        prompt_version=settings.voice_analysis_prompt_version,
        schema_version=settings.voice_analysis_schema_version, transcript_hash=fingerprint,
    )
    db.add(analysis)
    try:
        db.commit()  # PROCESSING is durable BEFORE the paid external call
    except IntegrityError:
        db.rollback()
        winner = repo.get_analysis_by_key(db, key)
        if winner is None:
            raise AppError(409, "ANALYSIS_ALREADY_PROCESSING", "A concurrent analysis is already running")
        return _existing_for_key(db, settings, winner, session_id)

    ended = session.ended_at or session.last_event_at or utcnow()
    session_end_date = invoice_service.business_date(ended, settings.business_timezone)
    invoice_ctx = {
        "invoice_number": invoice.invoice_number,
        "customer_name": invoice.customer_name,
        "invoice_date": invoice.invoice_date.isoformat(),
        "due_date": invoice.due_date.isoformat(),
        "invoice_amount_paise": invoice.amount_paise,
        "invoice_amount_inr": invoice_service.paise_to_inr_str(invoice.amount_paise),
        "paid_amount_paise": invoice.paid_amount_paise,
        "balance_due_paise": invoice_service.balance_due(invoice),
        "balance_due_inr": invoice_service.paise_to_inr_str(invoice_service.balance_due(invoice)),
        "recorded_payment_status": invoice.payment_status,
        "business_date": today.isoformat(),
        "days_overdue": invoice_service.days_overdue(invoice, today),
        "session_end_date": session_end_date.isoformat(),
        "business_timezone": settings.business_timezone,
    }
    conversation = {
        "session_id": session.id,
        "session_ended_at": ended.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        "transcript": entries,
    }

    completion = None
    try:
        completion = gw.complete_json(
            settings, system_prompt=analysis_prompt.system_prompt(),
            user_content=analysis_prompt.user_message(invoice_ctx, conversation),
            json_schema=analysis_json_schema(), client=client,
        )
    except gw.ModelGatewayError as err:
        _record_failure(db, analysis, err.code, getattr(err, "completion", None))
        if err.latency_ms is not None and analysis.latency_ms is None:
            analysis.latency_ms = err.latency_ms
            db.commit()
        raise AppError(err.status_code, err.code, err.message, {"analysis_id": analysis.id})

    def fail(code: str, status: int, message: str, issues: list[str] | None = None):
        _record_failure(db, analysis, code, completion)
        details = {"analysis_id": analysis.id}
        if issues:
            details["issues"] = issues
        raise AppError(status, code, message, details)

    text = completion.content.strip()
    fenced = _FENCE.match(text)
    text = fenced.group(1) if fenced else text
    try:
        json.loads(text)
    except ValueError:
        fail("MODEL_INVALID_JSON", 502, "The model did not return valid JSON")
    try:
        model_result = ModelAnalysisResult.model_validate_json(text)
    except ValidationError as exc:
        issues = [".".join(str(p) for p in e["loc"]) + ": " + e["type"] for e in exc.errors()][:12]
        fail("MODEL_OUTPUT_VALIDATION_FAILED", 502, "The model output failed schema validation", issues)

    try:
        val.validate_analysis_evidence(model_result, entries)
        val.check_consistency(model_result, session_end_date)
    except val.AnalysisValidationError as exc:
        fail(exc.code, exc.status_code, exc.message, exc.issues)

    model_result, notes = val.downgrade_if_unsupported(model_result)
    weak = val.evidence_weak_for_blocker(model_result)
    if weak:
        notes.append("Evidence quotes do not clearly mention the document named by the blocker.")
    injection = privacy.looks_like_prompt_injection(entries)
    if injection:
        notes.append("Transcript contains text that resembles an attempt to instruct the model.")
    required, triggers, reason = val.compute_human_review(
        model_result, threshold=settings.analysis_confidence_threshold,
        injection_suspected=injection, evidence_incomplete=bool(notes and (weak or not model_result.evidence)),
    )
    final = AnalysisResult(
        **{k: v for k, v in model_result.model_dump().items() if k not in ("human_review_required", "human_review_reason")},
        model_human_review_required=model_result.human_review_required,
        human_review_required=required, human_review_reason=reason,
        human_review_triggers=triggers, validation_notes=notes,
    )

    # Atomic completion: result, usage and activity commit together.
    analysis.result_json = json.loads(final.model_dump_json())
    analysis.status, analysis.completed_at = "COMPLETED", utcnow()
    analysis.reported_model, analysis.provider_response_id = completion.reported_model, completion.response_id
    analysis.input_tokens, analysis.output_tokens = completion.input_tokens, completion.output_tokens
    analysis.total_tokens, analysis.latency_ms = completion.total_tokens, completion.latency_ms
    repo.add_activity(
        db, invoice.id, "VOICE_ANALYSIS_COMPLETED", "Voice conversation analysed.",
        {"analysis_id": analysis.id, "voice_session_id": session.id,
         "blocker_type": final.detected_blocker.value,
         "recommended_action_type": final.recommended_action_type.value,
         "confidence_score": final.confidence_score, "human_review_required": final.human_review_required,
         "model": completion.reported_model or settings.forgex_model_id},
    )
    db.commit()
    logger.info("Analysis %s completed (blocker=%s, review=%s, redactions=%s)",
                analysis.id, final.detected_blocker.value, final.human_review_required, sum(redactions.values()))
    return analysis, False

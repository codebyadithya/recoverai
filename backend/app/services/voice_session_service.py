"""Voice session lifecycle: creation against Hey Koala, retrieval, transcript persistence."""
import logging
import re
import uuid

import httpx
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings, missing_voice_settings
from app.core.exceptions import AppError, NotFoundError
from app.database import repositories as repo
from app.database.models import (
    Invoice,
    VoiceSession,
    VoiceSessionStatus as S,
    VoiceTranscriptEntry,
    utcnow,
)
from app.schemas.voice import (
    TranscriptEntryResponse,
    TranscriptListResponse,
    TranscriptSubmit,
    TranscriptSubmitResponse,
    VoiceSessionCreateRequest,
    VoiceSessionCreateResponse,
)
from app.services import heykoala_client, invoice_service, language_profiles, voice_event_service
from app.services.heykoala_client import ProviderError, ProviderOutcome

logger = logging.getLogger("recoverai.voice")

# Static, sanitised messages: provider bodies are never copied into stored/returned text.
FAILURE_MESSAGES = {
    "HEYKOALA_AUTHENTICATION_FAILED": "The voice provider rejected the service credentials.",
    "HEYKOALA_REQUEST_REJECTED": "The voice provider rejected the session request.",
    "HEYKOALA_UNAVAILABLE": "The voice provider is currently unavailable.",
    "HEYKOALA_TIMEOUT": "The voice provider did not respond in time; the outcome is unknown.",
    "HEYKOALA_INVALID_RESPONSE": "The voice provider returned an unusable response.",
}
_VALID_IDEMPOTENCY = re.compile(r"^[A-Za-z0-9_.:\-]{8,128}$")
TRANSCRIPT_ACCEPTING = (S.READY, S.ACTIVE, S.ENDED)


def _require_config(settings: Settings) -> None:
    missing = missing_voice_settings(settings)
    if missing:
        raise AppError(
            503, "HEYKOALA_CONFIG_MISSING",
            "Voice integration is not configured on the server", {"missing_settings": missing},
        )


def check_invoice_eligible(invoice: Invoice) -> None:
    if not invoice_service.has_open_balance(invoice):
        raise AppError(
            409, "INVOICE_NOT_ELIGIBLE_FOR_VOICE",
            "Invoice has no outstanding balance (paid, cancelled or fully settled)",
            {"payment_status": invoice.payment_status},
        )


def invoice_metadata(invoice: Invoice, session_id: str) -> dict:
    """Provider metadata, built only from database values. No contact details."""
    return {
        "session_id": session_id,
        "invoice_id": invoice.id,
        "invoice_number": invoice.invoice_number,
        "customer_name": invoice.customer_name,
        "amount_inr": invoice_service.paise_to_inr_str(invoice.amount_paise),
        "balance_due_inr": invoice_service.paise_to_inr_str(invoice_service.balance_due(invoice)),
        "due_date": invoice.due_date.isoformat(),
    }


def _fail(db: Session, session: VoiceSession, status: str, code: str) -> None:
    session.status = status
    session.failure_code = code
    session.failure_message = FAILURE_MESSAGES[code]
    repo.add_activity(
        db, session.invoice_id, "VOICE_SESSION_FAILED",
        "Voice session could not be created.",
        {"voice_session_id": session.id, "failure_code": code, "status": status},
    )
    db.commit()


def create_session(
    db: Session,
    settings: Settings,
    payload: VoiceSessionCreateRequest,
    idempotency_key: str | None,
    transport: httpx.BaseTransport | None = None,
) -> VoiceSessionCreateResponse:
    if not idempotency_key or not _VALID_IDEMPOTENCY.match(idempotency_key):
        raise AppError(
            422, "VOICE_SESSION_INVALID",
            "Idempotency-Key header is required (8-128 chars: letters, digits, _ . : -)",
        )
    _require_config(settings)
    language_profiles.require_enabled(settings, payload.language_code)  # before anything is persisted

    invoice = repo.get_invoice(db, payload.invoice_id)
    if invoice is None:
        raise NotFoundError("Invoice not found", "INVOICE_NOT_FOUND")
    check_invoice_eligible(invoice)

    existing = db.scalar(select(VoiceSession).where(VoiceSession.client_request_id == idempotency_key))
    if existing is not None:
        raise _already_created(existing)

    session = VoiceSession(
        invoice_id=invoice.id,
        client_request_id=idempotency_key,
        participant_identity=f"recoverai-user-{uuid.uuid4()}",
        participant_name=payload.participant_name,
        language_code=payload.language_code,
        status=S.CREATING,
    )
    db.add(session)
    try:
        db.commit()  # committed BEFORE the provider call so the config callback can find it
    except IntegrityError:
        db.rollback()
        existing = db.scalar(select(VoiceSession).where(VoiceSession.client_request_id == idempotency_key))
        raise _already_created(existing) if existing else AppError(
            409, "VOICE_SESSION_ALREADY_CREATED", "A session with this Idempotency-Key already exists"
        )

    webhook_url = f"{settings.public_base_url}/api/voice/agent-config/{settings.heykoala_agent_config_secret.get_secret_value()}"
    body = heykoala_client.build_request_body(
        settings,
        participant_name=session.participant_name,
        participant_identity=session.participant_identity,
        webhook_url=webhook_url,
        metadata=invoice_metadata(invoice, session.id),
    )
    try:
        result = heykoala_client.create_web_call(settings, body, transport)
    except ProviderError as err:
        status = S.CREATION_UNKNOWN if err.outcome == ProviderOutcome.UNKNOWN else S.FAILED
        _fail(db, session, status, err.code)
        logger.warning("Voice session %s -> %s (%s)", session.id, status, err.code)
        raise AppError(
            err.http_status, err.code, FAILURE_MESSAGES[err.code],
            {"session_id": session.id, "status": status},
        )

    try:
        session.room_name = result.room_name
        session.agent_name = result.agent_name
        session.participant_name = result.participant_name
        if session.status == S.CREATING:
            session.status = S.READY
        repo.add_activity(
            db, invoice.id, "VOICE_SESSION_CREATED", "Voice session created.",
            {"voice_session_id": session.id, "provider": "HEYKOALA"},
        )
        db.flush()
        voice_event_service.reconcile_unmatched(db, session)
        db.commit()
    except IntegrityError:
        db.rollback()
        session = db.get(VoiceSession, session.id)
        _fail(db, session, S.FAILED, "HEYKOALA_INVALID_RESPONSE")
        raise AppError(502, "HEYKOALA_INVALID_RESPONSE", FAILURE_MESSAGES["HEYKOALA_INVALID_RESPONSE"])

    logger.info("Voice session %s created (status=%s)", session.id, session.status)
    return VoiceSessionCreateResponse(
        session_id=session.id,
        provider=session.provider,
        room_name=session.room_name,
        agent_name=session.agent_name,
        participant_identity=session.participant_identity,
        participant_name=session.participant_name,
        status=session.status,
        language_code=session.language_code,
        token=result.token,
        created_at=session.created_at,
    )


def _already_created(existing: VoiceSession) -> AppError:
    return AppError(
        409, "VOICE_SESSION_ALREADY_CREATED",
        "A session with this Idempotency-Key already exists. Use a new key for a new session.",
        {"session_id": existing.id, "status": existing.status},
    )


def get_session(db: Session, session_id: str) -> VoiceSession:
    session = db.get(VoiceSession, session_id)
    if session is None:
        raise NotFoundError("Voice session not found", "VOICE_SESSION_NOT_FOUND")
    return session


def submit_transcript(db: Session, session_id: str, payload: TranscriptSubmit) -> tuple[TranscriptSubmitResponse, bool]:
    """Returns (response, created)."""
    session = get_session(db, session_id)
    if not payload.is_final:
        return TranscriptSubmitResponse(result="IGNORED_NON_FINAL", entry=None), False
    if session.status not in TRANSCRIPT_ACCEPTING:
        raise AppError(
            409, "TRANSCRIPT_INVALID",
            "Session is not in a state that accepts transcript entries", {"status": session.status},
        )
    client_entry_id = str(payload.client_entry_id)

    def existing_entry():
        return db.scalar(
            select(VoiceTranscriptEntry).where(
                VoiceTranscriptEntry.voice_session_id == session.id,
                VoiceTranscriptEntry.client_entry_id == client_entry_id,
            )
        )

    if (found := existing_entry()) is not None:
        return TranscriptSubmitResponse(result="DUPLICATE", entry=TranscriptEntryResponse.model_validate(found)), False

    for _ in range(3):  # retry only on a sequence race
        next_seq = (db.scalar(
            select(func.coalesce(func.max(VoiceTranscriptEntry.sequence), 0)).where(
                VoiceTranscriptEntry.voice_session_id == session.id)
        ) or 0) + 1
        entry = VoiceTranscriptEntry(
            voice_session_id=session.id, client_entry_id=client_entry_id, sequence=next_seq,
            speaker=payload.speaker, text=payload.text, is_final=True, created_at=utcnow(),
            detected_language_code=payload.detected_language_code,
            language_probability=payload.language_probability,
        )
        try:
            with db.begin_nested():
                db.add(entry)
                db.flush()
            db.commit()
            # Deliberately no transcript text in logs.
            logger.info("Transcript entry stored (session=%s, seq=%s, chars=%s)", session.id, next_seq, len(payload.text))
            return TranscriptSubmitResponse(result="CREATED", entry=TranscriptEntryResponse.model_validate(entry)), True
        except IntegrityError:
            db.rollback()
            if (found := existing_entry()) is not None:
                return TranscriptSubmitResponse(result="DUPLICATE", entry=TranscriptEntryResponse.model_validate(found)), False
    raise AppError(409, "TRANSCRIPT_INVALID", "Could not store transcript entry; please retry")


def list_transcript(db: Session, session_id: str, limit: int, offset: int) -> TranscriptListResponse:
    session = get_session(db, session_id)
    base = VoiceTranscriptEntry.voice_session_id == session.id
    total = db.scalar(select(func.count()).select_from(VoiceTranscriptEntry).where(base)) or 0
    rows = db.scalars(
        select(VoiceTranscriptEntry).where(base)
        .order_by(VoiceTranscriptEntry.sequence).limit(limit).offset(offset)
    ).all()
    return TranscriptListResponse(
        session_id=session.id,
        items=[TranscriptEntryResponse.model_validate(r) for r in rows],
        total=total, limit=limit, offset=offset,
    )

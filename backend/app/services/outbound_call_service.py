"""Outbound PSTN calling via Hey Koala POST /call (B6). Separate from browser WebCall sessions.

Safety design (a real phone rings, so every shortcut here is a harm to a real person):
* Persist first: the OutboundCall (+ a linked VoiceSession for the existing event / transcript /
  analysis pipeline) is committed BEFORE the provider is contacted; idempotency_key is UNIQUE.
* One provider request per call record, NEVER retried. A timeout or any ambiguous outcome becomes
  OUTCOME_UNKNOWN and is never re-sent automatically.
* Fail-closed single-call guard per destination (earliest record wins; later ones abort before dispatch).
* ACCEPTED means "the provider said it initiated the call"; ROOM_ACTIVE means "a lifecycle event showed
  room activity". Neither proves anyone answered, so `answered_confirmed` is always False.
* A phone conversation never changes an invoice, never creates a task: it feeds the same
  event -> transcript -> B4 analysis -> B5 policy/human approval pipeline as browser sessions.
"""
import hmac
import logging
import re
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings, missing_outbound_settings
from app.core.exceptions import AppError, NotFoundError
from app.database import repositories as repo
from app.database.models import (
    OutboundCall, OutboundCallState as S, VoiceSession, VoiceSessionStatus as VS,
)
from app.schemas.outbound import (
    OutboundCallListResponse, OutboundCallRequest, OutboundCallResponse, OutboundCallView,
    ResolveUnknownRequest, mask_number,
)
from app.services import (
    agent_config_service, heykoala_client, invoice_service, language_profiles, voice_event_service,
    voice_session_service,
)
from app.services.heykoala_client import ProviderError, ProviderOutcome

logger = logging.getLogger("recoverai.outbound")

OUTBOUND_PROMPT_PATH = Path(__file__).resolve().parents[1] / "prompts" / "heykoala_outbound_agent.md"

_KEY_RE = re.compile(r"^[A-Za-z0-9_.:\-]{8,128}$")
FAILURE_MESSAGES = {
    **voice_session_service.FAILURE_MESSAGES,
    "HEYKOALA_CALL_NOT_PLACED": "The voice provider did not place the call.",
    "OUTBOUND_CALL_IN_PROGRESS": "Another call to this destination is already in progress.",
    "OPERATOR_RESOLVED_NOT_PLACED": "An operator confirmed that the call was not placed.",
}


# ----------------------------------------------------------------------------- auth helpers
def token_matches(supplied: str | None, expected) -> bool:
    """Constant-time. A missing/unconfigured token never matches."""
    if not supplied or expected is None:
        return False
    return hmac.compare_digest(supplied.encode("utf-8"), expected.get_secret_value().encode("utf-8"))


def require_dispatch_token(supplied: str | None, settings: Settings) -> None:
    if supplied is None or not supplied.strip():
        raise AppError(401, "CALL_TOKEN_REQUIRED", "The X-RecoverAI-Call-Token header is required")
    if not token_matches(supplied.strip(), settings.heykoala_outbound_dispatch_token):
        raise AppError(401, "CALL_TOKEN_INVALID", "The call authorization token is not valid")


def require_operator_token(supplied: str | None, settings: Settings) -> None:
    """Browser-operator authentication (F7). Separate from the server-side dispatch token."""
    if settings.recoverai_operator_token is None:
        raise AppError(503, "OPERATOR_AUTH_NOT_CONFIGURED", "Operator calling is not configured on this server")
    if supplied is None or not supplied.strip():
        raise AppError(401, "OPERATOR_TOKEN_REQUIRED", "Operator authentication is required to place a call")
    if not token_matches(supplied.strip(), settings.recoverai_operator_token):
        raise AppError(401, "OPERATOR_TOKEN_INVALID", "The operator token is not valid")


def readiness(settings: Settings) -> dict:
    """Safe facts for the call-confirmation screen. Never secrets, tokens or the allowlist."""
    missing = missing_outbound_settings(settings)
    operator = settings.recoverai_operator_token is not None
    complete = not missing
    return {
        "outbound_enabled": settings.heykoala_outbound_enabled,
        "provider_settings_complete": complete,
        "caller_id_configured": settings.heykoala_from_number is not None,
        "caller_id": settings.heykoala_from_number,
        "recording_disclosure_enabled": settings.heykoala_outbound_recording_disclosure,
        "operator_token_configured": operator,
        "ready": settings.heykoala_outbound_enabled and complete and operator,
    }


# ----------------------------------------------------------------------------- views
def to_view(call: OutboundCall) -> OutboundCallView:
    return OutboundCallView(
        outbound_call_id=call.id, invoice_id=call.invoice_id, voice_session_id=call.voice_session_id,
        state=call.state, destination_masked=mask_number(call.destination_number), room_name=call.room_name,
        participant_id=call.participant_id, sip_call_id=call.sip_call_id, dispatch_id=call.dispatch_id,
        failure_code=call.failure_code, failure_message=call.failure_message, dispatched_at=call.dispatched_at,
        callback_received_at=call.callback_received_at, completed_at=call.completed_at,
        created_at=call.created_at, updated_at=call.updated_at, answered_confirmed=False,
        language_code=call.language_code,
    )


def _response(call: OutboundCall, reused: bool) -> OutboundCallResponse:
    return OutboundCallResponse(**to_view(call).model_dump(), reused=reused)


def get_call(db: Session, call_id: str) -> OutboundCall:
    call = db.get(OutboundCall, call_id)
    if call is None:
        raise NotFoundError("Outbound call not found", "OUTBOUND_CALL_NOT_FOUND")
    return call


def list_calls(db: Session, limit: int, offset: int, invoice_id: str | None = None) -> OutboundCallListResponse:
    from sqlalchemy import func
    conds = [OutboundCall.invoice_id == invoice_id] if invoice_id else []
    total = db.scalar(select(func.count()).select_from(OutboundCall).where(*conds)) or 0
    rows = db.scalars(select(OutboundCall).where(*conds).order_by(OutboundCall.created_at.desc(), OutboundCall.id)
                      .limit(limit).offset(offset)).all()
    return OutboundCallListResponse(items=[to_view(r) for r in rows], total=total, limit=limit, offset=offset)


# ----------------------------------------------------------------------------- internals
def _audit(db: Session, call: OutboundCall, event_type: str, description: str, **extra) -> None:
    repo.add_activity(db, call.invoice_id, event_type, description, {
        "outbound_call_id": call.id, "voice_session_id": call.voice_session_id, "state": call.state,
        "destination_masked": mask_number(call.destination_number), **extra})


def _expire_stale(db: Session, settings: Settings, destination: str, now: datetime) -> None:
    """Free a destination whose live record never reached an end state within the TTL (e.g. provider
    events never arrived). EXPIRED is honest: the outcome is NOT confirmed."""
    cutoff = now - timedelta(minutes=settings.heykoala_outbound_active_call_ttl_minutes)
    stale = db.scalars(select(OutboundCall).where(
        OutboundCall.destination_number == destination, OutboundCall.state.in_(S.LIVE),
        OutboundCall.created_at <= cutoff)).all()
    for call in stale:
        call.state, call.completed_at = S.EXPIRED, now
        _audit(db, call, "OUTBOUND_CALL_EXPIRED", "No end-of-call event within the allowed time; record closed.")
    if stale:
        db.commit()


def _fail(db: Session, call: OutboundCall, state: str, code: str, now: datetime) -> None:
    call.state, call.failure_code, call.failure_message = state, code, FAILURE_MESSAGES.get(code, "The call did not complete.")
    call.completed_at = now if state == S.FAILED else call.completed_at
    session = db.get(VoiceSession, call.voice_session_id) if call.voice_session_id else None
    if session is not None and session.status in (VS.CREATING, VS.READY):
        session.status = VS.CREATION_UNKNOWN if state == S.OUTCOME_UNKNOWN else VS.FAILED
        session.failure_code, session.failure_message = code, call.failure_message
    _audit(db, call, "OUTBOUND_CALL_OUTCOME_UNKNOWN" if state == S.OUTCOME_UNKNOWN else "OUTBOUND_CALL_FAILED",
           "Outbound call outcome is unknown." if state == S.OUTCOME_UNKNOWN else "Outbound call failed.",
           failure_code=code)
    db.commit()


def _same_request(call: OutboundCall, payload: OutboundCallRequest) -> bool:
    return (call.invoice_id == payload.invoice_id and call.destination_number == payload.destination_number
            and (call.language_code or language_profiles.DEFAULT_LANGUAGE) == payload.language_code)


def _replay(call: OutboundCall, payload: OutboundCallRequest) -> OutboundCallResponse:
    if not _same_request(call, payload):
        raise AppError(409, "OUTBOUND_IDEMPOTENCY_CONFLICT",
                       "This Idempotency-Key was already used for a different call request")
    return _response(call, reused=True)  # never contacts the provider again


# ----------------------------------------------------------------------------- dispatch
def dispatch_call(db: Session, settings: Settings, payload: OutboundCallRequest, idempotency_key: str | None,
                  now: datetime, transport: httpx.BaseTransport | None = None) -> OutboundCallResponse:
    if not idempotency_key or not _KEY_RE.match(idempotency_key):
        raise AppError(422, "VALIDATION_ERROR",
                       "Idempotency-Key header is required (8-128 chars: letters, digits, _ . : -)")
    prior = db.scalar(select(OutboundCall).where(OutboundCall.idempotency_key == idempotency_key))
    if prior is not None:
        return _replay(prior, payload)

    if not settings.heykoala_outbound_enabled:
        raise AppError(403, "OUTBOUND_DISABLED", "Outbound calling is disabled on this server")
    missing = missing_outbound_settings(settings)
    if missing:
        raise AppError(503, "OUTBOUND_CONFIG_MISSING", "Outbound calling is not fully configured",
                       {"missing_settings": missing})
    if payload.destination_number not in settings.heykoala_outbound_allowed_numbers:
        raise AppError(403, "DESTINATION_NOT_ALLOWED", "The destination number is not on the allowlist")
    language_profiles.require_enabled(settings, payload.language_code)  # before anything is persisted

    invoice = repo.get_invoice(db, payload.invoice_id)
    if invoice is None:
        raise NotFoundError("Invoice not found", "INVOICE_NOT_FOUND")
    voice_session_service.check_invoice_eligible(invoice)  # 409 for paid / cancelled / zero balance

    _expire_stale(db, settings, payload.destination_number, now)

    session = VoiceSession(
        invoice_id=invoice.id, client_request_id=f"outbound:{idempotency_key}"[:128],
        participant_identity=f"recoverai-phone-{uuid.uuid4()}", participant_name="RecoverAI outbound call",
        language_code=payload.language_code, status=VS.CREATING, created_at=now, updated_at=now)
    db.add(session)
    call = OutboundCall(
        invoice_id=invoice.id, voice_session_id=None, idempotency_key=idempotency_key,
        destination_number=payload.destination_number, from_number=settings.heykoala_from_number,
        language_code=payload.language_code, state=S.CREATED, created_at=now, updated_at=now)
    try:
        db.flush()
        call.voice_session_id = session.id
        db.add(call)
        db.flush()
        _audit(db, call, "OUTBOUND_CALL_REQUESTED", "Outbound call requested.")
        db.commit()  # durable BEFORE the provider is contacted
    except IntegrityError:
        db.rollback()
        winner = db.scalar(select(OutboundCall).where(OutboundCall.idempotency_key == idempotency_key))
        if winner is not None:
            return _replay(winner, payload)  # same key raced: the other request owns the single dispatch
        # Otherwise the unique "one live record per destination" index fired: someone else holds the slot.
        raise AppError(409, "OUTBOUND_CALL_IN_PROGRESS", "A call to this destination is already in progress")

    call.state, call.dispatched_at = S.DISPATCHING, now
    db.commit()  # state is durable before the (single) provider request

    base = settings.public_base_url
    webhook = (f"{base}/api/outbound/agent-config/"
               f"{settings.heykoala_agent_config_secret.get_secret_value()}/{call.id}")
    body = heykoala_client.build_phone_call_body(settings, destination=call.destination_number, webhook_url=webhook)
    try:
        result, counters = heykoala_client.dispatch_phone_call(settings, body, transport)
    except ProviderError as err:
        state = S.OUTCOME_UNKNOWN if err.outcome == ProviderOutcome.UNKNOWN else S.FAILED
        _fail(db, call, state, err.code, now)
        logger.warning("Outbound call %s -> %s (%s)", call.id, state, err.code)
        raise AppError(err.http_status, err.code, FAILURE_MESSAGES.get(err.code, "The provider call failed."),
                       {"outbound_call_id": call.id, "state": state})

    call.provider_response = result.sanitised(**counters)
    if not result.success:
        _fail(db, call, S.FAILED, "HEYKOALA_CALL_NOT_PLACED", now)  # HTTP 200 but this call was not placed
        raise AppError(502, "OUTBOUND_CALL_FAILED", FAILURE_MESSAGES["HEYKOALA_CALL_NOT_PLACED"],
                       {"outbound_call_id": call.id, "state": S.FAILED})

    try:
        call.state = S.ACCEPTED
        call.participant_id, call.sip_call_id, call.dispatch_id = result.participant_id, result.sip_call_id, result.dispatch_id
        if call.room_name is None:
            call.room_name = result.room_name
        if session.room_name is None:
            session.room_name = call.room_name
        if session.status == VS.CREATING:
            session.status = VS.READY
        _audit(db, call, "OUTBOUND_CALL_ACCEPTED", "Outbound call accepted by the provider (not yet answered).")
        db.flush()
        voice_event_service.reconcile_unmatched(db, session)  # events that raced ahead of this response
        db.commit()
    except IntegrityError:
        db.rollback()  # e.g. duplicate room name: keep the call, drop the unusable room link
        call = db.get(OutboundCall, call.id)
        session = db.get(VoiceSession, call.voice_session_id)
        call.state, call.participant_id, call.sip_call_id, call.dispatch_id = (
            S.ACCEPTED, result.participant_id, result.sip_call_id, result.dispatch_id)
        call.provider_response = result.sanitised(**counters)
        session.status = VS.READY
        _audit(db, call, "OUTBOUND_CALL_ACCEPTED", "Outbound call accepted by the provider (not yet answered).")
        db.commit()
    logger.info("Outbound call %s accepted by provider (destination %s)", call.id, mask_number(call.destination_number))
    return _response(call, reused=False)


# ----------------------------------------------------------------------------- config callback
_SERVABLE = (S.DISPATCHING, S.ACCEPTED, S.ROOM_ACTIVE, S.OUTCOME_UNKNOWN)


def _digits(value: str) -> str:
    return re.sub(r"\D", "", value)


def handle_agent_config(db: Session, settings: Settings, call_id: str, payload, today: date, now: datetime) -> dict:
    """Per-call Hey Koala configuration callback. Correlation uses the call id in the URL path (the
    provider cannot carry our metadata on /call). Anything doubtful => {"allow": false}."""
    if not isinstance(payload, dict):
        raise AppError(422, "CALLBACK_INVALID_PAYLOAD", "Callback payload must be a JSON object")
    reject = dict(agent_config_service.REJECT)
    call = db.get(OutboundCall, call_id)
    if call is None or not settings.heykoala_outbound_enabled or call.state not in _SERVABLE:
        logger.warning("Outbound config callback rejected (unknown, disabled or non-servable call)")
        return reject
    phone = payload.get("phone_number")
    if isinstance(phone, str) and phone and _digits(phone) != _digits(call.destination_number):
        logger.warning("Outbound config callback rejected (destination mismatch, call=%s)", call.id)
        return reject
    room = payload.get("room_name")
    if call.room_name and isinstance(room, str) and room != call.room_name:
        logger.warning("Outbound config callback rejected (room mismatch, call=%s)", call.id)
        return reject
    invoice = repo.get_invoice(db, call.invoice_id)
    if invoice is None or not invoice_service.has_open_balance(invoice):
        return reject

    # The callback is provider-originated evidence that the call exists. (No SAVEPOINT: with Python's
    # sqlite3 driver releasing one commits.)
    call.callback_received_at = call.callback_received_at or now
    if call.room_name is None and isinstance(room, str) and room.strip() and len(room) <= 255:
        try:
            call.room_name = room.strip()
            session = db.get(VoiceSession, call.voice_session_id)
            if session is not None and session.room_name is None:
                session.room_name = call.room_name
            db.flush()
        except IntegrityError:  # room name already belongs to another record: do not bind it
            db.rollback()
            call = db.get(OutboundCall, call_id)
            call.callback_received_at = call.callback_received_at or now
    if call.state == S.OUTCOME_UNKNOWN:
        call.state = S.ACCEPTED
        call.failure_code = call.failure_message = None
        session = db.get(VoiceSession, call.voice_session_id)
        if session is not None and session.status == VS.CREATION_UNKNOWN:
            session.status, session.failure_code, session.failure_message = VS.READY, None, None
        _audit(db, call, "OUTBOUND_CALL_ACCEPTED", "Provider callback confirms the call exists.", evidence="CALLBACK")
    db.commit()
    # Language comes ONLY from the persisted call (stored before dispatch); /call carries no metadata.
    profile = language_profiles.resolve_for_callback(settings, call.language_code)
    if profile is None:
        logger.warning("Outbound config callback rejected (language not servable, call=%s)", call.id)
        db.commit()
        return reject
    config = agent_config_service.build_agent_config(
        settings, invoice, today, prompt_path=OUTBOUND_PROMPT_PATH, profile=profile, channel="outbound")
    session = db.get(VoiceSession, call.voice_session_id)
    if session is not None:
        agent_config_service.record_served_config(db, session, profile)
    return config


# ----------------------------------------------------------------------------- events
def sync_from_event(db: Session, session: VoiceSession, event) -> None:
    """Mirror a (B3-validated, deduplicated) lifecycle event onto the outbound call. Never regresses a
    terminal state. Called from voice_event_service._apply inside its transaction."""
    call = db.scalar(select(OutboundCall).where(OutboundCall.voice_session_id == session.id))
    if call is None:
        return
    et, when = event.event_type, (event.provider_occurred_at or event.received_at)
    if et in ("room_started", "participant_joined") and call.state in (S.DISPATCHING, S.ACCEPTED, S.OUTCOME_UNKNOWN):
        call.state = S.ROOM_ACTIVE
        _audit(db, call, "OUTBOUND_CALL_ROOM_ACTIVE",
               "Room activity observed for the outbound call (this does not confirm it was answered).")
    elif et == "room_finished" and call.state in (S.DISPATCHING, S.ACCEPTED, S.ROOM_ACTIVE, S.OUTCOME_UNKNOWN):
        call.state, call.completed_at = S.COMPLETED, when
        _audit(db, call, "OUTBOUND_CALL_COMPLETED", "Outbound call room finished.")


# ----------------------------------------------------------------------------- operator resolution
def resolve_unknown(db: Session, call_id: str, payload: ResolveUnknownRequest, now: datetime) -> OutboundCallResponse:
    """An authorised operator settles an OUTCOME_UNKNOWN call after checking with the provider."""
    call = get_call(db, call_id)
    if call.state != S.OUTCOME_UNKNOWN:
        raise AppError(409, "INVALID_OUTBOUND_TRANSITION", "Only OUTCOME_UNKNOWN calls can be resolved by an operator",
                       {"state": call.state})
    if payload.resolution == "NOT_PLACED":
        _fail(db, call, S.FAILED, "OPERATOR_RESOLVED_NOT_PLACED", now)
    else:
        call.state, call.completed_at = S.COMPLETED, now
        call.failure_code = call.failure_message = None
        session = db.get(VoiceSession, call.voice_session_id)
        if session is not None and session.status == VS.CREATION_UNKNOWN:
            session.status, session.failure_code, session.failure_message = VS.READY, None, None
        _audit(db, call, "OUTBOUND_CALL_COMPLETED", "An operator confirmed the call was placed.", evidence="OPERATOR")
        db.commit()
    return _response(call, reused=False)

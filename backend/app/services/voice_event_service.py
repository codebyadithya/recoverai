"""Hey Koala room lifecycle events: parsing, idempotent storage, session transitions.

!! INTEGRATION BLOCKER (unverified provider contract) !!
The official OpenAPI spec (v2.0.0) does not document the call-event webhook payload.
The only documented fact is that events carry a ``room_name`` field (see /recordings).
``parse_event_payload`` below therefore encodes ASSUMED field names for the event type,
participant identity, event id and timestamp. They are isolated in this one function
(and the constants below) so they can be corrected in a single place once the Hey Koala
mentor confirms the real payload. Until then this part is only mock-tested.
"""
import hashlib
import json
import logging
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.database import repositories as repo
from app.database.models import VoiceEvent, VoiceSession, VoiceSessionStatus as S, utcnow
from app.schemas.voice import VOICE_EVENT_TYPES

logger = logging.getLogger("recoverai.voice")

# ---- ASSUMED (UNVERIFIED) payload field names; room_name is the only documented one ----
F_ROOM = "room_name"  # documented
F_TYPE = "event_type"  # ASSUMPTION
F_IDENTITY = "participant_identity"  # ASSUMPTION
F_EVENT_ID = "event_id"  # ASSUMPTION
F_TIMESTAMP = "timestamp"  # ASSUMPTION (ISO 8601 with timezone)

_SENSITIVE_PARTS = ("token", "key", "secret", "authorization", "password", "credential")
_MAX_META_KEYS = 20
_MAX_META_STR = 200


class ParsedEvent:
    def __init__(self, room_name, event_type, identity, provider_event_id, occurred_at, dedup_key, metadata):
        self.room_name, self.event_type, self.identity = room_name, event_type, identity
        self.provider_event_id, self.occurred_at = provider_event_id, occurred_at
        self.dedup_key, self.metadata = dedup_key, metadata


def _scrub(value, depth=0):
    """Drop sensitive-looking keys, bound sizes; used before hashing and storing."""
    if isinstance(value, dict):
        if depth > 3:
            return None
        out = {}
        for k, v in list(value.items())[:_MAX_META_KEYS]:
            if any(part in str(k).lower() for part in _SENSITIVE_PARTS):
                continue
            out[str(k)[:60]] = _scrub(v, depth + 1)
        return out
    if isinstance(value, list):
        return [_scrub(v, depth + 1) for v in value[:20]]
    if isinstance(value, str):
        return value[:_MAX_META_STR]
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return str(value)[:_MAX_META_STR]


def _parse_ts(value) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        ts = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return ts.astimezone(timezone.utc) if ts.tzinfo else None  # naive -> unknown, not assumed UTC


def parse_event_payload(payload) -> ParsedEvent:
    if not isinstance(payload, dict):
        raise AppError(422, "CALLBACK_INVALID_PAYLOAD", "Event payload must be a JSON object")
    room = payload.get(F_ROOM)
    if not isinstance(room, str) or not room.strip() or len(room) > 255:
        raise AppError(422, "CALLBACK_INVALID_PAYLOAD", "Event payload is missing a valid room_name")
    event_type = payload.get(F_TYPE)
    if event_type not in VOICE_EVENT_TYPES:
        # Log key names only (never values) to help discover the real payload shape.
        logger.warning("Unrecognised voice event payload (keys=%s)", sorted(map(str, payload))[:15])
        raise AppError(422, "UNKNOWN_VOICE_EVENT", "Unsupported or missing event type",
                       {"supported": list(VOICE_EVENT_TYPES)})
    identity = payload.get(F_IDENTITY)
    identity = identity.strip()[:128] if isinstance(identity, str) and identity.strip() else None
    event_id = payload.get(F_EVENT_ID)
    event_id = str(event_id).strip()[:255] if isinstance(event_id, (str, int)) and str(event_id).strip() else None
    scrubbed = _scrub(payload)
    if event_id:
        dedup = f"id:{hashlib.sha256(event_id.encode()).hexdigest()}"
    else:
        # No documented event id: deterministic fingerprint of the whole scrubbed payload.
        canonical = json.dumps(scrubbed, sort_keys=True, separators=(",", ":"), default=str)
        dedup = f"fp:{hashlib.sha256(canonical.encode()).hexdigest()}"
    meta = {k: v for k, v in scrubbed.items() if k not in (F_ROOM, F_TYPE, F_IDENTITY)}
    return ParsedEvent(room.strip(), event_type, identity, event_id,
                       _parse_ts(payload.get(F_TIMESTAMP)), dedup, meta or None)


def _later(current: datetime | None, new: datetime) -> datetime:
    return new if current is None or new > current else current


def _apply(db: Session, session: VoiceSession, event: VoiceEvent) -> None:
    """Apply one event to its session. Safe for out-of-order delivery (never regresses ENDED)."""
    when = event.provider_occurred_at or event.received_at
    session.last_event_at = _later(session.last_event_at, when)
    mine = event.participant_identity == session.participant_identity
    et = event.event_type

    def activate():
        if session.status in (S.CREATING, S.READY):
            session.status = S.ACTIVE
            repo.add_activity(db, session.invoice_id, "VOICE_SESSION_STARTED", "Voice session started.",
                              {"voice_session_id": session.id})

    if et == "room_started":
        if session.started_at is None:
            session.started_at = when
        activate()
    elif et == "participant_joined":
        if mine:
            if session.participant_joined_at is None:
                session.participant_joined_at = when
            activate()
    elif et == "participant_left":
        if mine:
            session.participant_left_at = _later(session.participant_left_at, when)
    elif et == "room_finished":
        if session.ended_at is None:
            session.ended_at = when
        if session.status in (S.CREATING, S.READY, S.ACTIVE):
            session.status = S.ENDED
            repo.add_activity(db, session.invoice_id, "VOICE_SESSION_ENDED", "Voice session ended.",
                              {"voice_session_id": session.id})
    # Outbound PSTN calls reuse this session/event pipeline; mirror the event onto the call record.
    from app.services import outbound_call_service  # local import: avoids a module cycle
    outbound_call_service.sync_from_event(db, session, event)


def process_event(db: Session, payload) -> str:
    """Returns 'processed' | 'duplicate' | 'unmatched'. Caller has authenticated the request."""
    parsed = parse_event_payload(payload)
    session = db.scalar(select(VoiceSession).where(VoiceSession.room_name == parsed.room_name))
    event = VoiceEvent(
        voice_session_id=session.id if session else None,
        provider_event_id=parsed.provider_event_id,
        deduplication_key=parsed.dedup_key,
        room_name=parsed.room_name,
        event_type=parsed.event_type,
        participant_identity=parsed.identity,
        provider_occurred_at=parsed.occurred_at,
        received_at=utcnow(),
        payload_metadata=parsed.metadata,
    )
    # No SAVEPOINT here on purpose: with Python's sqlite3 driver, releasing a savepoint COMMITS,
    # which would mark the event processed before it is applied. The only pending change in this
    # transaction is the event row, so a plain rollback on conflict is exact.
    try:
        db.add(event)
        db.flush()
    except IntegrityError:
        db.rollback()
        logger.info("Duplicate voice event ignored (type=%s)", parsed.event_type)
        if session is not None:  # audit the ignored replay; it has no business effect
            repo.add_activity(db, session.invoice_id, "WEBHOOK_DUPLICATE_IGNORED",
                              "Duplicate provider event ignored.",
                              {"voice_session_id": session.id, "event_type": parsed.event_type})
            db.commit()
        return "duplicate"
    if session is None:
        db.commit()  # preserved; applied when the room is later matched
        logger.info("Voice event stored unmatched (type=%s)", parsed.event_type)
        return "unmatched"
    try:
        _apply(db, session, event)
        db.commit()
    except Exception as exc:
        # Nothing from this delivery survives (the event row is rolled back too), so a provider
        # retry is processed normally. A failure record is kept on a best-effort basis only.
        db.rollback()
        logger.error("Voice event processing failed (%s)", type(exc).__name__)
        try:
            repo.add_activity(db, session.invoice_id, "WEBHOOK_PROCESSING_FAILED",
                              "A provider event could not be processed.",
                              {"voice_session_id": session.id, "event_type": parsed.event_type,
                               "error_type": type(exc).__name__})
            db.commit()
        except Exception:
            db.rollback()
        raise
    return "processed"


def reconcile_unmatched(db: Session, session: VoiceSession) -> None:
    """Attach events that arrived before room_name was known, then apply them in order."""
    if not session.room_name:
        return
    pending = db.scalars(
        select(VoiceEvent)
        .where(VoiceEvent.room_name == session.room_name, VoiceEvent.voice_session_id.is_(None))
        .order_by(VoiceEvent.provider_occurred_at, VoiceEvent.received_at)
    ).all()
    for event in pending:
        event.voice_session_id = session.id
        _apply(db, session, event)

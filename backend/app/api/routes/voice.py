from datetime import date

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from sqlalchemy.orm import Session

from app.api.deps import get_business_today
from app.core.exceptions import AppError
from app.database.connection import get_db
from app.schemas.voice import (
    EventAck,
    TranscriptListResponse,
    TranscriptSubmit,
    TranscriptSubmitResponse,
    VoiceSessionCreateRequest,
    VoiceSessionCreateResponse,
    VoiceSessionResponse,
)
from app.core.exceptions import NotFoundError
from app.database import repositories as repo
from app.schemas.analysis import AnalysisResponse
from app.services import (
    agent_config_service, analysis_service, voice_event_service, voice_session_service,
)

router = APIRouter(prefix="/voice", tags=["voice"])

NO_STORE = {"Cache-Control": "no-store, max-age=0", "Pragma": "no-cache"}


@router.post("/sessions", response_model=VoiceSessionCreateResponse, status_code=201)
def create_voice_session(
    payload: VoiceSessionCreateRequest,
    request: Request,
    response: Response,
    idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
) -> VoiceSessionCreateResponse:
    """Create a real Hey Koala browser voice session. The response contains the ephemeral
    provider token, returned only here and never stored."""
    response.headers.update(NO_STORE)
    return voice_session_service.create_session(
        db, request.app.state.settings, payload, idempotency_key,
        getattr(request.app.state, "heykoala_transport", None),
    )


@router.get("/sessions/{session_id}", response_model=VoiceSessionResponse)
def get_voice_session(session_id: str, db: Session = Depends(get_db)) -> VoiceSessionResponse:
    return VoiceSessionResponse.model_validate(voice_session_service.get_session(db, session_id))


@router.post("/sessions/{session_id}/transcript", response_model=TranscriptSubmitResponse)
def submit_transcript(
    session_id: str, payload: TranscriptSubmit, response: Response, db: Session = Depends(get_db)
) -> TranscriptSubmitResponse:
    result, created = voice_session_service.submit_transcript(db, session_id, payload)
    if created:
        response.status_code = 201
    return result


@router.get("/sessions/{session_id}/transcript", response_model=TranscriptListResponse)
def get_transcript(
    session_id: str,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
) -> TranscriptListResponse:
    return voice_session_service.list_transcript(db, session_id, limit, offset)


@router.post("/sessions/{session_id}/analyze", response_model=AnalysisResponse)
def analyze_voice_session(
    session_id: str,
    request: Request,
    response: Response,
    idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    today: date = Depends(get_business_today),
) -> AnalysisResponse:
    """Analyse an ENDED session's final transcript against its invoice (one model call).
    Same Idempotency-Key => stored result returned (`reused: true`), no new model call."""
    analysis, reused = analysis_service.analyze_session(
        db, request.app.state.settings, session_id, idempotency_key, today,
        client=getattr(request.app.state, "model_client", None),
    )
    response.status_code = 200 if reused else 201
    return analysis_service.to_response(db, analysis, reused)


@router.get("/sessions/{session_id}/analysis", response_model=AnalysisResponse)
def get_session_analysis(session_id: str, db: Session = Depends(get_db)) -> AnalysisResponse:
    voice_session_service.get_session(db, session_id)
    analysis = repo.latest_analysis_for_session(db, session_id)
    if analysis is None:
        raise NotFoundError("No analysis exists for this session", "ANALYSIS_NOT_FOUND")
    return analysis_service.to_response(db, analysis, reused=True)


@router.post("/agent-config/{callback_secret}")
async def agent_config_callback(
    callback_secret: str,
    request: Request,
    db: Session = Depends(get_db),
    today: date = Depends(get_business_today),
) -> dict:
    """Called by the Hey Koala agent with {room_name, phone_number, metadata}."""
    settings = request.app.state.settings
    agent_config_service.authenticate(callback_secret, settings.heykoala_agent_config_secret)
    payload = await _json_body(request)
    return agent_config_service.handle_agent_config(db, settings, payload, today)


@router.post("/events/{event_secret}", response_model=EventAck)
async def voice_event_callback(
    event_secret: str, request: Request, db: Session = Depends(get_db)
) -> EventAck:
    """Room lifecycle webhook (room_started, room_finished, participant_joined, participant_left)."""
    agent_config_service.authenticate(event_secret, request.app.state.settings.heykoala_events_secret)
    payload = await _json_body(request)
    return EventAck(status=voice_event_service.process_event(db, payload))


async def _json_body(request: Request):
    try:
        return await request.json()
    except ValueError:
        raise AppError(422, "CALLBACK_INVALID_PAYLOAD", "Request body must be valid JSON")

"""Outbound PSTN calling (Hey Koala POST /call). Separate from /api/voice (browser WebCall).

Dispatch is protected by a server-side token (X-RecoverAI-Call-Token) that must never be given to
the browser. Reads are token-free but expose only masked destination numbers.
"""
from datetime import date, datetime

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from sqlalchemy.orm import Session

from app.api.deps import get_business_today, utc_now
from app.database.connection import get_db
from app.schemas.outbound import (
    OutboundCallListResponse, OutboundCallRequest, OutboundCallResponse, OutboundCallView,
    ResolveUnknownRequest,
)
from app.services import agent_config_service, outbound_call_service as svc

router = APIRouter(prefix="/outbound", tags=["outbound"])


def require_call_token(request: Request,
                       supplied: str | None = Header(None, alias="X-RecoverAI-Call-Token")) -> None:
    """Runs before body validation, so unauthenticated callers learn nothing about the contract."""
    svc.require_dispatch_token(supplied, request.app.state.settings)


def require_operator_token(request: Request,
                           supplied: str | None = Header(None, alias="X-RecoverAI-Operator-Token")) -> None:
    """Browser operator auth. Runs before body validation; the token is never logged or echoed."""
    svc.require_operator_token(supplied, request.app.state.settings)


def _dispatch(payload: OutboundCallRequest, request: Request, response: Response, idempotency_key, db, now):
    response.headers["Cache-Control"] = "no-store"
    result = svc.dispatch_call(db, request.app.state.settings, payload, idempotency_key, now,
                               getattr(request.app.state, "heykoala_transport", None))
    response.status_code = 200 if result.reused else 201
    return result


@router.post("/calls", response_model=OutboundCallResponse, dependencies=[Depends(require_call_token)])
def dispatch_outbound_call(
    payload: OutboundCallRequest, request: Request, response: Response,
    idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
    db: Session = Depends(get_db), now: datetime = Depends(utc_now),
) -> OutboundCallResponse:
    """Place ONE real phone call to an allowlisted number. The record is persisted before dispatch."""
    return _dispatch(payload, request, response, idempotency_key, db, now)


@router.post("/operator/calls", response_model=OutboundCallResponse, dependencies=[Depends(require_operator_token)])
def operator_dispatch_outbound_call(
    payload: OutboundCallRequest, request: Request, response: Response,
    idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
    db: Session = Depends(get_db), now: datetime = Depends(utc_now),
) -> OutboundCallResponse:
    """Browser-operator dispatch. After operator authentication this is exactly the same guarded workflow
    (enabled switch, config, allowlist, invoice eligibility, idempotency, persist-before-dispatch)."""
    return _dispatch(payload, request, response, idempotency_key, db, now)


@router.get("/readiness")
def outbound_readiness(request: Request) -> dict:
    """Safe configuration summary for the UI. No secrets, no allowlist contents."""
    return svc.readiness(request.app.state.settings)


@router.get("/calls", response_model=OutboundCallListResponse)
def list_outbound_calls(
    limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0),
    invoice_id: str | None = Query(None, max_length=64), db: Session = Depends(get_db),
) -> OutboundCallListResponse:
    return svc.list_calls(db, limit, offset, invoice_id)


@router.get("/calls/{outbound_call_id}", response_model=OutboundCallView)
def get_outbound_call(outbound_call_id: str, db: Session = Depends(get_db)) -> OutboundCallView:
    return svc.to_view(svc.get_call(db, outbound_call_id))


@router.post("/calls/{outbound_call_id}/resolve-unknown", response_model=OutboundCallResponse,
             dependencies=[Depends(require_call_token)])
def resolve_unknown_outcome(
    outbound_call_id: str, payload: ResolveUnknownRequest, db: Session = Depends(get_db),
    now: datetime = Depends(utc_now),
) -> OutboundCallResponse:
    """Operator settles an OUTCOME_UNKNOWN call after checking with the provider."""
    return svc.resolve_unknown(db, outbound_call_id, payload, now)


@router.post("/agent-config/{callback_secret}/{call_id}")
async def outbound_agent_config_callback(
    callback_secret: str, call_id: str, request: Request, db: Session = Depends(get_db),
    today: date = Depends(get_business_today), now: datetime = Depends(utc_now),
) -> dict:
    """Called by the Hey Koala agent with {room_name, phone_number, metadata} for ONE outbound call."""
    settings = request.app.state.settings
    agent_config_service.authenticate(callback_secret, settings.heykoala_agent_config_secret)
    try:
        payload = await request.json()
    except ValueError:
        from app.core.exceptions import AppError
        raise AppError(422, "CALLBACK_INVALID_PAYLOAD", "Request body must be valid JSON")
    return svc.handle_agent_config(db, settings, call_id, payload, today, now)

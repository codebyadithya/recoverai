"""Language capabilities (B7). The GET never calls the provider; verification is an explicit operator action."""
from datetime import datetime

from fastapi import APIRouter, Depends, Request

from app.api.deps import utc_now
from app.api.routes.outbound import require_call_token
from app.schemas.language import LanguagesResponse
from app.services import language_readiness_service as readiness

router = APIRouter(prefix="/voice/languages", tags=["voice"])


@router.get("", response_model=LanguagesResponse)
def list_languages(request: Request) -> LanguagesResponse:
    """Languages a UI may offer. Reads configuration + the last cached provider check only."""
    return readiness.build_response(request.app.state.settings, getattr(request.app.state, "language_capabilities", None))


@router.post("/verify", response_model=LanguagesResponse, dependencies=[Depends(require_call_token)])
def verify_languages(request: Request, now: datetime = Depends(utc_now)) -> LanguagesResponse:
    """Operator action (server-side token): re-check every language against the live provider catalogue."""
    app = request.app
    cache = getattr(app.state, "language_capabilities", None) or {}
    app.state.language_capabilities = readiness.verify_with_provider(
        app.state.settings, cache, getattr(app.state, "heykoala_transport", None), now)
    return readiness.build_response(app.state.settings, app.state.language_capabilities)

from datetime import date, datetime

from fastapi import APIRouter, Depends, Header, Request, Response
from sqlalchemy.orm import Session

from app.api.deps import get_business_today, utc_now
from app.core.exceptions import NotFoundError
from app.database import repositories as repo
from app.database.connection import get_db
from app.schemas.analysis import AnalysisResponse
from app.schemas.policy import PolicyView, ReviewRequest, ReviewResponse
from app.services import analysis_service, review_service

router = APIRouter(prefix="/analyses", tags=["analysis"])


@router.get("/{analysis_id}", response_model=AnalysisResponse)
def get_analysis(analysis_id: str, db: Session = Depends(get_db)) -> AnalysisResponse:
    """Returns the stored, validated analysis. Never re-runs the model."""
    analysis = repo.get_analysis(db, analysis_id)
    if analysis is None:
        raise NotFoundError("Analysis not found", "ANALYSIS_NOT_FOUND")
    return analysis_service.to_response(db, analysis, reused=True)


@router.get("/{analysis_id}/policy", response_model=PolicyView)
def get_policy(
    analysis_id: str, request: Request, db: Session = Depends(get_db),
    today: date = Depends(get_business_today), now: datetime = Depends(utc_now),
) -> PolicyView:
    """Live, read-only policy evaluation + review state + generated task. Writes nothing."""
    return review_service.get_policy_view(db, request.app.state.settings, analysis_id, today, now)


@router.post("/{analysis_id}/review", response_model=ReviewResponse)
def review_analysis(
    analysis_id: str, payload: ReviewRequest, request: Request, response: Response,
    idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
    db: Session = Depends(get_db), today: date = Depends(get_business_today),
    now: datetime = Depends(utc_now),
) -> ReviewResponse:
    """Persist a human decision. APPROVE re-runs policy server-side and creates exactly one task."""
    result = review_service.submit_review(
        db, request.app.state.settings, analysis_id, payload, idempotency_key, today, now)
    response.status_code = 200 if result.reused else 201
    return result

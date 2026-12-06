from datetime import date

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.api.deps import get_business_today
from app.database.connection import get_db
from app.schemas.dashboard import DashboardSummary
from app.services import dashboard_service

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/summary", response_model=DashboardSummary)
def dashboard_summary(
    request: Request,
    db: Session = Depends(get_db),
    today: date = Depends(get_business_today),
) -> DashboardSummary:
    return dashboard_service.build_summary(db, today, request.app.state.settings.business_timezone)

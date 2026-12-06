import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Response
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.schemas.health import HealthResponse

router = APIRouter(tags=["health"])
logger = logging.getLogger("recoverai.health")


@router.get("/health", response_model=HealthResponse)
def health(response: Response, db: Session = Depends(get_db)) -> HealthResponse:
    db_ok = True
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        db_ok = False
        logger.error("Health check database failure: %s", type(exc).__name__)
        response.status_code = 503
    return HealthResponse(
        status="ok" if db_ok else "degraded",
        service="recoverai-api",
        database="ok" if db_ok else "unavailable",
        timestamp_utc=datetime.now(timezone.utc),
    )

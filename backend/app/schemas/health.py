from datetime import datetime

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: str  # "ok" | "degraded"
    service: str
    database: str  # "ok" | "unavailable"
    timestamp_utc: datetime

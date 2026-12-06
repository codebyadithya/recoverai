from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.schemas.common import PageMeta


class TimelineEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    invoice_id: str
    event_type: str
    description: str
    metadata: dict | None = None
    created_at: datetime


class TimelineResponse(PageMeta):
    items: list[TimelineEvent]

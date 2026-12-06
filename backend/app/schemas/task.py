"""Resolution task schemas."""
from datetime import datetime, timezone

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.common import PageMeta, TaskPriority, TaskStatus, TaskType


class TaskCreate(BaseModel):
    invoice_id: str = Field(min_length=1)
    title: str = Field(min_length=1, max_length=200)
    description: str | None = None
    task_type: TaskType
    priority: TaskPriority = TaskPriority.MEDIUM
    status: TaskStatus = TaskStatus.OPEN
    assigned_to: str | None = Field(default=None, max_length=200)
    due_at: datetime | None = None
    requires_approval: bool = False

    @field_validator("title", mode="before")
    @classmethod
    def _strip_title(cls, v):
        return v.strip() if isinstance(v, str) else v

    @field_validator("due_at")
    @classmethod
    def _due_at_utc(cls, v: datetime | None):
        if v is None:
            return v
        if v.tzinfo is None:
            raise ValueError("due_at must include a timezone (e.g. 'Z' or '+05:30')")
        return v.astimezone(timezone.utc)


class TaskResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    invoice_id: str
    title: str
    description: str | None
    task_type: TaskType
    priority: TaskPriority
    status: TaskStatus
    assigned_to: str | None
    due_at: datetime | None
    requires_approval: bool
    # B5 traceability; null for manually created tasks
    analysis_id: str | None = None
    review_id: str | None = None
    voice_session_id: str | None = None
    created_at: datetime
    updated_at: datetime


class TaskListResponse(PageMeta):
    items: list[TaskResponse]

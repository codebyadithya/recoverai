"""Policy evaluation, review and task-update schemas (B5)."""
from datetime import datetime
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.common import TaskPriority, TaskStatus, TaskType
from app.schemas.task import TaskResponse


class PolicyStatus(str, Enum):
    ALLOWED = "ALLOWED"  # a task may be created after the (always required) human approval
    REQUIRES_REVIEW = "REQUIRES_REVIEW"  # approval additionally needs a written justification
    BLOCKED = "BLOCKED"  # no task may be created from this analysis


class ReviewDecision(str, Enum):
    APPROVE = "APPROVE"
    REJECT = "REJECT"
    REQUEST_MANUAL_REVIEW = "REQUEST_MANUAL_REVIEW"


class ReviewStatus(str, Enum):
    PENDING = "PENDING"  # derived: no decision stored yet (never a stored row)
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    MANUAL_REVIEW_REQUIRED = "MANUAL_REVIEW_REQUIRED"


class PolicyReason(BaseModel):
    rule_id: str
    code: str
    severity: Literal["BLOCK", "REVIEW", "INFO"]
    message: str


class PolicyEvaluation(BaseModel):
    """Deterministic for identical inputs (evaluated_at is supplied by the caller)."""

    policy_version: str
    policy_status: PolicyStatus
    permitted: bool
    human_review_required: bool
    requires_human_confirmation: bool
    proposed_task_type: TaskType | None
    proposed_priority: TaskPriority | None
    allowed_task_types: list[TaskType]
    blocked_task_types: list[TaskType]
    restricted_actions: list[str]
    policy_reasons: list[PolicyReason]
    evaluated_at: datetime


class ReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: ReviewDecision
    comment: str | None = Field(default=None, max_length=1000)
    rejection_reason: str | None = Field(default=None, max_length=1000)
    confirm: bool = False
    # UNAUTHENTICATED free-text label. Not proof of identity (the API has no authentication yet).
    reviewer_label: str | None = Field(default=None, max_length=80)

    @model_validator(mode="after")
    def _rules(self):
        if self.comment is not None:
            self.comment = self.comment.strip() or None
        if self.rejection_reason is not None:
            self.rejection_reason = self.rejection_reason.strip() or None
        if self.reviewer_label is not None:
            self.reviewer_label = self.reviewer_label.strip() or None
        if self.decision == ReviewDecision.REJECT and (not self.rejection_reason or len(self.rejection_reason) < 5):
            raise ValueError("rejection_reason (at least 5 characters) is required to reject")
        if self.decision == ReviewDecision.APPROVE and self.confirm is not True:
            raise ValueError("confirm must be true to approve")
        return self


class ReviewRecord(BaseModel):
    review_id: str
    analysis_id: str
    invoice_id: str
    decision: ReviewDecision
    status: ReviewStatus
    comment: str | None
    rejection_reason: str | None
    reviewer_label: str | None
    reviewer_verified: bool  # always False until authentication exists
    policy_version: str
    policy_status: PolicyStatus
    created_at: datetime
    decided_at: datetime


class ReviewResponse(ReviewRecord):
    reused: bool
    policy: PolicyEvaluation
    task: TaskResponse | None


class PolicyView(BaseModel):
    """Read-only, live policy evaluation. Never persisted by the GET."""

    analysis_id: str
    invoice_id: str
    analysis_status: str
    review_state: ReviewStatus
    allowed_next_decisions: list[ReviewDecision]
    policy: PolicyEvaluation
    reviews: list[ReviewRecord]
    task: TaskResponse | None


class TaskUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: TaskStatus
    note: str | None = Field(default=None, max_length=500)
    updated_by: str | None = Field(default=None, max_length=80)  # unverified label

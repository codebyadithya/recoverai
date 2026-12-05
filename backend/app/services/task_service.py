"""Task status updates with a documented, server-enforced state machine (B5).

Completing a task records that the OPERATIONAL work is done. It never changes invoice payment
fields and is not evidence that the customer paid.
"""
from sqlalchemy.orm import Session

from app.core.exceptions import AppError, NotFoundError
from app.database import repositories as repo
from app.database.models import ResolutionTask
from app.schemas.common import TaskStatus as S
from app.schemas.policy import TaskUpdate

# from-status -> statuses it may move to. COMPLETED and CANCELLED are terminal.
TASK_TRANSITIONS: dict[str, tuple[str, ...]] = {
    S.OPEN.value: (S.IN_PROGRESS.value, S.COMPLETED.value, S.CANCELLED.value),
    S.IN_PROGRESS.value: (S.OPEN.value, S.COMPLETED.value, S.CANCELLED.value),
    S.AWAITING_APPROVAL.value: (S.OPEN.value, S.CANCELLED.value),
    S.COMPLETED.value: (),
    S.CANCELLED.value: (),
}


def update_task_status(db: Session, task_id: str, payload: TaskUpdate) -> ResolutionTask:
    task = db.get(ResolutionTask, task_id)
    if task is None:
        raise NotFoundError("Task not found", "TASK_NOT_FOUND")
    new = payload.status.value
    if new == task.status:
        return task  # idempotent: no change, no audit event
    allowed = TASK_TRANSITIONS.get(task.status, ())
    if new not in allowed:
        raise AppError(
            409, "INVALID_TASK_TRANSITION",
            f"A task in status {task.status} cannot move to {new}",
            {"from": task.status, "to": new, "allowed": list(allowed)},
        )
    old = task.status
    task.status = new
    repo.add_activity(
        db, task.invoice_id, "TASK_STATUS_CHANGED", f"Task status changed from {old} to {new}.",
        {"task_id": task.id, "analysis_id": task.analysis_id, "from_status": old, "to_status": new,
         "actor_label": payload.updated_by, "actor_verified": False},
    )
    db.commit()
    return task

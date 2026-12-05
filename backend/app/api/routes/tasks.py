from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.schemas.common import TaskStatus
from app.database import repositories as repo
from app.database.connection import get_db
from app.schemas.policy import TaskUpdate
from app.schemas.task import TaskCreate, TaskListResponse, TaskResponse
from app.services import task_service

router = APIRouter(prefix="/tasks", tags=["tasks"])


@router.post("", response_model=TaskResponse, status_code=201)
def create_task(payload: TaskCreate, db: Session = Depends(get_db)) -> TaskResponse:
    invoice = repo.get_invoice(db, payload.invoice_id)
    if invoice is None:
        raise NotFoundError("Referenced invoice does not exist", "INVOICE_NOT_FOUND")
    task = repo.add_task(
        db,
        invoice_id=invoice.id,
        title=payload.title,
        description=payload.description,
        task_type=payload.task_type.value,
        priority=payload.priority.value,
        status=payload.status.value,
        assigned_to=payload.assigned_to,
        due_at=payload.due_at,
        requires_approval=payload.requires_approval,
    )
    # Metadata deliberately contains identifiers/enums only, no personal data.
    repo.add_activity(
        db,
        invoice.id,
        "TASK_CREATED",
        f"Resolution task created: {task.title}",
        {"task_id": task.id, "task_type": task.task_type, "priority": task.priority},
    )
    db.commit()
    return TaskResponse.model_validate(task)


@router.get("", response_model=TaskListResponse)
def list_tasks(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    invoice_id: str | None = Query(None, max_length=64),
    analysis_id: str | None = Query(None, max_length=64),
    status: TaskStatus | None = None,
    db: Session = Depends(get_db),
) -> TaskListResponse:
    items, total = repo.list_tasks(
        db, limit, offset, invoice_id=invoice_id, analysis_id=analysis_id,
        status=status.value if status else None)
    return TaskListResponse(
        items=[TaskResponse.model_validate(t) for t in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.patch("/{task_id}", response_model=TaskResponse)
def update_task(task_id: str, payload: TaskUpdate, db: Session = Depends(get_db)) -> TaskResponse:
    """Change a task's status along the documented transitions. Never touches invoice payment fields."""
    return TaskResponse.model_validate(task_service.update_task_status(db, task_id, payload))

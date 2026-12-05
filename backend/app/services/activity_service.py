"""Invoice activity timeline retrieval."""
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.database import repositories as repo
from app.schemas.activity import TimelineEvent, TimelineResponse

# Defence in depth: never expose metadata keys that look sensitive.
_SENSITIVE = ("email", "phone", "contact", "secret", "token", "password", "key")


def _safe_metadata(meta: dict | None) -> dict | None:
    if not meta:
        return meta
    return {k: v for k, v in meta.items() if not any(s in k.lower() for s in _SENSITIVE)}


def get_timeline(db: Session, invoice_id: str, limit: int, offset: int) -> TimelineResponse:
    if repo.get_invoice(db, invoice_id) is None:
        raise NotFoundError("Invoice not found", "INVOICE_NOT_FOUND")
    logs, total = repo.list_activity(db, invoice_id, limit, offset)
    items = [
        TimelineEvent(
            id=log.id,
            invoice_id=log.invoice_id,
            event_type=log.event_type,
            description=log.description,
            metadata=_safe_metadata(log.metadata_),
            created_at=log.created_at,
        )
        for log in logs
    ]
    return TimelineResponse(items=items, total=total, limit=limit, offset=offset)

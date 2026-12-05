from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.exceptions import AppError, NotFoundError
from app.database import repositories as repo
from app.database.connection import get_db
from app.schemas.invoice import InvoiceListResponse, InvoiceResponse, SeedResponse
from app.services.demo_seed import seed_demo_invoices

router = APIRouter(prefix="/invoices", tags=["invoices"])


@router.post("/seed", response_model=SeedResponse)
def seed_invoices(request: Request, db: Session = Depends(get_db)) -> SeedResponse:
    """Development/demo only. Protect or disable before any production deployment."""
    if not request.app.state.settings.demo_seed_enabled:
        raise AppError(403, "SEED_DISABLED", "Demo seeding is disabled")
    result = seed_demo_invoices(db)
    db.commit()
    return SeedResponse(**result)


@router.get("", response_model=InvoiceListResponse)
def list_invoices(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
) -> InvoiceListResponse:
    items, total = repo.list_invoices(db, limit, offset)
    return InvoiceListResponse(
        items=[InvoiceResponse.model_validate(i) for i in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{invoice_id}", response_model=InvoiceResponse)
def get_invoice(invoice_id: str, db: Session = Depends(get_db)) -> InvoiceResponse:
    invoice = repo.get_invoice(db, invoice_id)
    if invoice is None:
        raise NotFoundError("Invoice not found", "INVOICE_NOT_FOUND")
    return InvoiceResponse.model_validate(invoice)

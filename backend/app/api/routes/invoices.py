from datetime import date

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from sqlalchemy.orm import Session

from app.api.deps import get_business_today
from app.core.exceptions import AppError, NotFoundError
from app.database import repositories as repo
from app.database.connection import get_db
from app.schemas.activity import TimelineResponse
from app.schemas.invoice import (
    ImportResponse,
    InvoiceListResponse,
    InvoiceResponse,
    SeedResponse,
)
from app.services import activity_service, csv_import_service, invoice_service
from app.services.demo_seed import seed_demo_invoices

router = APIRouter(prefix="/invoices", tags=["invoices"])


@router.post("/seed", response_model=SeedResponse)
def seed_invoices(
    request: Request,
    db: Session = Depends(get_db),
    today: date = Depends(get_business_today),
) -> SeedResponse:
    """Development/demo only. Protect or disable before any production deployment."""
    if not request.app.state.settings.demo_seed_enabled:
        raise AppError(403, "SEED_DISABLED", "Demo seeding is disabled")
    result = seed_demo_invoices(db, today)
    db.commit()
    return SeedResponse(**result)


@router.post("/import", response_model=ImportResponse)
def import_invoices(
    file: UploadFile = File(..., description="CSV file (UTF-8), max 5 MB / 1000 rows"),
    db: Session = Depends(get_db),
) -> ImportResponse:
    """Import invoices from CSV. Valid rows are imported even if other rows fail."""
    try:
        raw = csv_import_service.read_limited(file.file)
        return csv_import_service.import_invoices_csv(db, file.filename, raw)
    finally:
        file.file.close()


@router.get("", response_model=InvoiceListResponse)
def list_invoices(
    search: str | None = Query(None, max_length=100, description="Matches invoice number, customer or contact name"),
    payment_status: str | None = None,
    workflow_status: str | None = None,
    blocker_type: str | None = None,
    source: str | None = None,
    overdue_only: bool = False,
    due_date_from: date | None = None,
    due_date_to: date | None = None,
    sort_by: str = "invoice_number",
    sort_order: str = "asc",
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    today: date = Depends(get_business_today),
) -> InvoiceListResponse:
    return invoice_service.list_invoices(
        db, today, limit=limit, offset=offset, search=search,
        payment_status=payment_status, workflow_status=workflow_status,
        blocker_type=blocker_type, source=source, overdue_only=overdue_only,
        due_date_from=due_date_from, due_date_to=due_date_to,
        sort_by=sort_by, sort_order=sort_order,
    )


@router.get("/{invoice_id}", response_model=InvoiceResponse)
def get_invoice(
    invoice_id: str,
    db: Session = Depends(get_db),
    today: date = Depends(get_business_today),
) -> InvoiceResponse:
    invoice = repo.get_invoice(db, invoice_id)
    if invoice is None:
        raise NotFoundError("Invoice not found", "INVOICE_NOT_FOUND")
    return invoice_service.to_response(invoice, today)


@router.get("/{invoice_id}/timeline", response_model=TimelineResponse)
def invoice_timeline(
    invoice_id: str,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
) -> TimelineResponse:
    return activity_service.get_timeline(db, invoice_id, limit, offset)

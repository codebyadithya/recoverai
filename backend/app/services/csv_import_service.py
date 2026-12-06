"""CSV invoice import: parsing, per-row validation, duplicate handling, persistence.

File-level problems raise AppError (nothing is imported). Row-level problems are
reported per row and never block other valid rows (partial import).
"""
import csv
import io
import logging
import re
from datetime import date
from decimal import Decimal, InvalidOperation

from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.database import repositories as repo
from app.schemas.common import InvoiceSource, PaymentStatus, WorkflowStatus
from app.schemas.invoice import ImportResponse, ImportRowResult, InvoiceCreate, RowError

logger = logging.getLogger("recoverai.csv_import")

MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 1000
REQUIRED = ["invoice_number", "customer_name", "amount_inr", "invoice_date", "due_date"]
OPTIONAL = ["contact_name", "contact_email", "contact_phone", "paid_amount_inr"]
KNOWN = set(REQUIRED + OPTIONAL)

_AMOUNT_RE = re.compile(r"^-?\d+(\.\d+)?$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_MAX_INTEGER_DIGITS = 13  # keeps paise comfortably inside SQLite's 64-bit integers


class FieldError(Exception):
    def __init__(self, field: str, message: str):
        self.field, self.message = field, message
        super().__init__(message)


def parse_inr_to_paise(text: str, field: str, *, allow_zero: bool) -> int:
    """Exact INR -> paise conversion with Decimal. Plain numbers only (no symbols/commas)."""
    value = text.strip()
    if not _AMOUNT_RE.match(value):
        raise FieldError(
            field, "must be a plain number such as 125000.00 (no currency symbols or separators)"
        )
    try:
        dec = Decimal(value)
    except InvalidOperation:
        raise FieldError(field, "is not a valid number")
    if dec.as_tuple().exponent < -2:
        raise FieldError(field, "must have at most two decimal places")
    if dec < 0:
        raise FieldError(field, "must not be negative")
    if dec == 0 and not allow_zero:
        raise FieldError(field, "must be greater than zero")
    if len(value.lstrip("-").split(".")[0]) > _MAX_INTEGER_DIGITS:
        raise FieldError(field, "is too large")
    return int(dec * 100)


def parse_iso_date(text: str, field: str) -> date:
    value = text.strip()
    if not value:
        raise FieldError(field, "is required")
    if not _DATE_RE.match(value):
        raise FieldError(field, "must be a date in YYYY-MM-DD format")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise FieldError(field, "is not a valid calendar date")


def read_limited(fileobj, max_bytes: int = MAX_BYTES) -> bytes:
    data = fileobj.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise AppError(413, "CSV_FILE_TOO_LARGE", f"CSV file exceeds the {max_bytes // (1024 * 1024)} MB limit")
    return data


def _parse_file(raw: bytes, filename: str | None):
    """Return (headers, [(physical_line, cells)]). Raises AppError for file-level problems."""
    if not filename or not filename.lower().endswith(".csv"):
        raise AppError(400, "INVALID_CSV_FILE", "Only .csv files are supported")
    if not raw.strip():
        raise AppError(400, "INVALID_CSV_FILE", "The CSV file is empty")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise AppError(400, "CSV_INVALID_ENCODING", "CSV file must be UTF-8 encoded")
    if "\x00" in text:
        raise AppError(400, "INVALID_CSV_FILE", "File does not look like a text CSV file")

    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    header: list[str] | None = None
    rows: list[tuple[int, list[str]]] = []
    try:
        while True:
            start = reader.line_num + 1
            try:
                cells = next(reader)
            except StopIteration:
                break
            if not any(c.strip() for c in cells):
                continue  # blank line
            if header is None:
                header = cells
                continue
            rows.append((start, cells))
            if len(rows) > MAX_ROWS:
                raise AppError(422, "CSV_TOO_MANY_ROWS", f"CSV has more than {MAX_ROWS} data rows")
    except csv.Error:
        raise AppError(400, "CSV_MALFORMED", "The CSV file is malformed and could not be parsed")
    if header is None:
        raise AppError(400, "INVALID_CSV_FILE", "The CSV file has no header row")
    return [h.strip().lower() for h in header], rows


def _validate_headers(headers: list[str]) -> list[str]:
    named = [h for h in headers if h]
    dupes = sorted({h for h in named if named.count(h) > 1})
    if dupes:
        raise AppError(422, "CSV_DUPLICATE_HEADERS", "CSV has duplicate column headers", {"duplicates": dupes})
    missing = [h for h in REQUIRED if h not in headers]
    if missing:
        raise AppError(422, "CSV_MISSING_HEADERS", "CSV is missing required columns", {"missing": missing})
    return [h for h in named if h not in KNOWN]


def _build_invoice(record: dict[str, str]) -> InvoiceCreate:
    """Validate one row into an InvoiceCreate; raises FieldError / ValidationError."""
    amount = parse_inr_to_paise(record["amount_inr"], "amount_inr", allow_zero=False)
    paid_text = record.get("paid_amount_inr", "").strip()
    paid = parse_inr_to_paise(paid_text, "paid_amount_inr", allow_zero=True) if paid_text else 0
    if paid > amount:
        raise FieldError("paid_amount_inr", "must not exceed amount_inr")
    if paid == 0:
        status = PaymentStatus.UNPAID
    elif paid == amount:
        status = PaymentStatus.PAID
    else:
        status = PaymentStatus.PARTIALLY_PAID
    return InvoiceCreate(
        invoice_number=record["invoice_number"],
        customer_name=record["customer_name"],
        contact_name=record.get("contact_name"),
        contact_email=record.get("contact_email"),
        contact_phone=record.get("contact_phone"),
        amount_paise=amount,
        paid_amount_paise=paid,
        currency="INR",
        invoice_date=parse_iso_date(record["invoice_date"], "invoice_date"),
        due_date=parse_iso_date(record["due_date"], "due_date"),
        payment_status=status,
        workflow_status=WorkflowStatus.NOT_STARTED,
        blocker_type=None,
        source=InvoiceSource.CSV,
    )


def _row_errors(record: dict[str, str]) -> list[RowError]:
    """Collect independent field errors so users can fix a row in one pass."""
    errors: list[RowError] = []
    for field, parse in (
        ("invoice_date", lambda: parse_iso_date(record["invoice_date"], "invoice_date")),
        ("due_date", lambda: parse_iso_date(record["due_date"], "due_date")),
        ("amount_inr", lambda: parse_inr_to_paise(record["amount_inr"], "amount_inr", allow_zero=False)),
    ):
        try:
            parse()
        except FieldError as e:
            errors.append(RowError(field=e.field, message=f"Invalid {field}: {e.message}"))
    paid_text = record.get("paid_amount_inr", "").strip()
    if paid_text:
        try:
            parse_inr_to_paise(paid_text, "paid_amount_inr", allow_zero=True)
        except FieldError as e:
            errors.append(RowError(field=e.field, message=f"Invalid paid_amount_inr: {e.message}"))
    return errors


def _validate_row(record: dict[str, str]):
    errors = _row_errors(record)
    if not errors:
        try:
            return _build_invoice(record), []
        except FieldError as e:
            errors.append(RowError(field=e.field, message=f"Invalid {e.field}: {e.message}"))
        except ValidationError as e:
            for err in e.errors():
                msg = err["msg"].removeprefix("Value error, ")
                # Model-level validators carry no field; infer it from the message.
                field = str(err["loc"][0]) if err["loc"] else (
                    "due_date" if msg.startswith("due_date") else None
                )
                errors.append(RowError(field=field, message=f"Invalid {field or 'row'}: {msg}"))
    return None, errors


def import_invoices_csv(db: Session, filename: str | None, raw: bytes) -> ImportResponse:
    headers, rows = _parse_file(raw, filename)
    ignored = _validate_headers(headers)

    # Normalised numbers for DB duplicate lookup (one query for the whole file).
    candidate_numbers = []
    for _, cells in rows:
        if "invoice_number" in headers:
            idx = headers.index("invoice_number")
            if idx < len(cells) and cells[idx].strip():
                candidate_numbers.append(cells[idx].strip().upper())
    existing = repo.existing_invoice_numbers(db, candidate_numbers)

    seen_rows: dict[str, int] = {}
    results: list[ImportRowResult] = []
    counts = {"CREATED": 0, "SKIPPED_EXISTING": 0, "SKIPPED_DUPLICATE_IN_FILE": 0, "REJECTED": 0}

    def add(row_no, number, status, message, errors=None):
        counts[status] += 1
        results.append(
            ImportRowResult(
                row_number=row_no, invoice_number=number, status=status,
                message=message, errors=errors or [],
            )
        )

    for row_no, cells in rows:
        if len(cells) > len(headers):
            add(row_no, None, "REJECTED", "Row has more values than the header has columns",
                [RowError(field=None, message="Too many columns")])
            continue
        cells = cells + [""] * (len(headers) - len(cells))
        record = {h: c for h, c in zip(headers, cells) if h in KNOWN}
        number = record["invoice_number"].strip().upper()

        if not number:
            add(row_no, None, "REJECTED", "Invalid invoice_number: is required",
                [RowError(field="invoice_number", message="Invalid invoice_number: is required")])
            continue
        if number in seen_rows:
            add(row_no, number, "SKIPPED_DUPLICATE_IN_FILE",
                f"Duplicate of invoice number first seen on row {seen_rows[number]}")
            continue
        seen_rows[number] = row_no
        if number in existing:
            add(row_no, number, "SKIPPED_EXISTING", "Invoice already exists; not overwritten")
            continue

        invoice, errors = _validate_row(record)
        if errors:
            add(row_no, number, "REJECTED", "; ".join(e.message for e in errors), errors)
            continue

        try:
            with db.begin_nested():  # savepoint: invoice + activity are atomic per row
                created = repo.add_invoice(
                    db,
                    invoice_number=invoice.invoice_number,
                    customer_name=invoice.customer_name,
                    contact_name=invoice.contact_name,
                    contact_email=invoice.contact_email,
                    contact_phone=invoice.contact_phone,
                    amount_paise=invoice.amount_paise,
                    paid_amount_paise=invoice.paid_amount_paise,
                    currency="INR",
                    invoice_date=invoice.invoice_date,
                    due_date=invoice.due_date,
                    payment_status=invoice.payment_status.value,
                    workflow_status=WorkflowStatus.NOT_STARTED.value,
                    blocker_type=None,
                    source=InvoiceSource.CSV.value,
                    is_demo=False,
                )
                repo.add_activity(
                    db, created.id, "INVOICE_IMPORTED",
                    f"Invoice {created.invoice_number} imported from CSV.",
                    {"source": "CSV", "invoice_number": created.invoice_number, "row_number": row_no},
                )
        except IntegrityError:
            # Unique constraint is the final guard (e.g. concurrent import).
            add(row_no, number, "SKIPPED_EXISTING", "Invoice already exists; not overwritten")
            continue
        add(row_no, number, "CREATED", "Invoice imported successfully")

    db.commit()
    logger.info(
        "CSV import finished: rows=%s created=%s skipped_existing=%s skipped_dup=%s rejected=%s",
        len(rows), counts["CREATED"], counts["SKIPPED_EXISTING"],
        counts["SKIPPED_DUPLICATE_IN_FILE"], counts["REJECTED"],
    )
    return ImportResponse(
        status="completed_with_errors" if counts["REJECTED"] else "completed",
        total_rows=len(rows),
        created_count=counts["CREATED"],
        skipped_existing_count=counts["SKIPPED_EXISTING"],
        skipped_duplicate_in_file_count=counts["SKIPPED_DUPLICATE_IN_FILE"],
        rejected_count=counts["REJECTED"],
        ignored_columns=ignored,
        results=results,
    )

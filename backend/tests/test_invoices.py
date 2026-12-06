from datetime import date, datetime, timezone

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.database.models import ActivityLog, Invoice
from app.schemas.invoice import InvoiceCreate


def test_empty_listing(client):
    r = client.get("/api/invoices")
    assert r.status_code == 200
    assert r.json() == {"items": [], "total": 0, "limit": 50, "offset": 0}


def test_seed_creates_eight_then_none(client, db):
    first = client.post("/api/invoices/seed")
    assert first.json() == {"inserted_count": 8, "skipped_count": 0, "total_count": 8}
    second = client.post("/api/invoices/seed")
    assert second.json() == {"inserted_count": 0, "skipped_count": 8, "total_count": 8}
    assert client.get("/api/invoices").json()["total"] == 8
    assert db.scalar(select(func.count()).select_from(ActivityLog)) == 8  # no duplicates on re-seed


def test_seed_does_not_overwrite_existing(client, db):
    db.add(
        Invoice(
            invoice_number="INV-1042", customer_name="Real Customer", amount_paise=5,
            invoice_date=date(2026, 1, 1), due_date=date(2026, 2, 1),
            payment_status="UNPAID", workflow_status="NOT_STARTED", source="MANUAL",
        )
    )
    db.commit()
    r = client.post("/api/invoices/seed")
    assert r.json() == {"inserted_count": 7, "skipped_count": 1, "total_count": 8}
    inv = db.scalar(select(Invoice).where(Invoice.invoice_number == "INV-1042"))
    assert inv.customer_name == "Real Customer" and inv.is_demo is False


def test_seed_disabled(settings):
    from fastapi.testclient import TestClient
    from app.main import create_app

    settings.demo_seed_enabled = False
    with TestClient(create_app(settings)) as c:
        r = c.post("/api/invoices/seed")
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "SEED_DISABLED"


def test_seed_data_properties(seeded):
    items = seeded.get("/api/invoices").json()["items"]
    by_no = {i["invoice_number"]: i for i in items}
    assert sorted(by_no) == [f"INV-{n}" for n in range(1042, 1050)]
    inv = by_no["INV-1042"]
    assert inv["amount_paise"] == 12500000
    assert inv["customer_name"] == "ABC Foods Pvt. Ltd."
    assert inv["currency"] == "INR"
    assert all(i["is_demo"] and i["source"] == "DEMO" for i in items)
    assert {"UNPAID", "PARTIALLY_PAID", "PAID"} <= {i["payment_status"] for i in items}
    assert len({i["workflow_status"] for i in items}) >= 4
    today = date.today().isoformat()
    unpaid_overdue = [i for i in items if i["payment_status"] == "UNPAID" and i["due_date"] < today]
    partial_overdue = [i for i in items if i["payment_status"] == "PARTIALLY_PAID" and i["due_date"] < today]
    not_due = [i for i in items if i["due_date"] > today]
    assert unpaid_overdue and partial_overdue and not_due
    assert all(i["amount_paise"] > 0 for i in items)


def test_pagination(seeded):
    page1 = seeded.get("/api/invoices?limit=3&offset=0").json()
    page2 = seeded.get("/api/invoices?limit=3&offset=3").json()
    assert page1["total"] == 8 and page1["limit"] == 3 and len(page1["items"]) == 3
    assert page2["offset"] == 3
    ids1 = {i["id"] for i in page1["items"]}
    assert ids1.isdisjoint(i["id"] for i in page2["items"])
    nums = [i["invoice_number"] for i in page1["items"] + page2["items"]]
    assert nums == sorted(nums)
    assert len(seeded.get("/api/invoices?offset=100").json()["items"]) == 0


@pytest.mark.parametrize("qs", ["limit=0", "limit=101", "offset=-1", "limit=abc"])
def test_pagination_validation(client, qs):
    r = client.get(f"/api/invoices?{qs}")
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "VALIDATION_ERROR"


def test_invoice_detail_and_404(seeded):
    first = seeded.get("/api/invoices").json()["items"][0]
    r = seeded.get(f"/api/invoices/{first['id']}")
    assert r.status_code == 200 and r.json() == first
    missing = seeded.get("/api/invoices/does-not-exist")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "INVOICE_NOT_FOUND"


def test_timestamps_are_utc(seeded):
    inv = seeded.get("/api/invoices").json()["items"][0]
    for key in ("created_at", "updated_at"):
        assert inv[key].endswith("Z")
        parsed = datetime.fromisoformat(inv[key].replace("Z", "+00:00"))
        assert parsed.utcoffset().total_seconds() == 0
        assert abs((datetime.now(timezone.utc) - parsed).total_seconds()) < 60
    assert len(inv["due_date"]) == 10  # date-only


def _valid(**over):
    base = dict(
        invoice_number="X-1", customer_name="Acme", amount_paise=100,
        invoice_date="2026-01-01", due_date="2026-02-01",
    )
    base.update(over)
    return base


@pytest.mark.parametrize("amount", [0, -5])
def test_amount_validation_schema(amount):
    with pytest.raises(ValidationError):
        InvoiceCreate(**_valid(amount_paise=amount))


def test_schema_other_validation():
    with pytest.raises(ValidationError):
        InvoiceCreate(**_valid(customer_name="   "))
    with pytest.raises(ValidationError):
        InvoiceCreate(**_valid(due_date="2025-01-01"))
    with pytest.raises(ValidationError):
        InvoiceCreate(**_valid(contact_email="not-an-email"))
    with pytest.raises(ValidationError):
        InvoiceCreate(**_valid(amount_paise=10.5))
    ok = InvoiceCreate(**_valid(contact_email="", contact_phone=None))
    assert ok.contact_email is None


def test_db_rejects_non_positive_amount(db):
    db.add(
        Invoice(
            invoice_number="BAD-1", customer_name="X", amount_paise=0,
            invoice_date=date(2026, 1, 1), due_date=date(2026, 2, 1),
            payment_status="UNPAID", workflow_status="NOT_STARTED", source="MANUAL",
        )
    )
    with pytest.raises(IntegrityError):
        db.commit()

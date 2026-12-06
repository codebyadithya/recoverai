from datetime import date, datetime, timezone

import pytest

from tests.conftest import TODAY, set_now


@pytest.fixture()
def data(fixed_client, make_invoice):
    make_invoice(invoice_number="INV-A1", customer_name="Alpha Foods", contact_name="Ravi Kumar",
                 amount_paise=500, due_date=date(2026, 11, 1), blocker_type="MISSING_PO",
                 workflow_status="ACTION_REQUIRED")
    make_invoice(invoice_number="INV-B2", customer_name="Beta Traders", contact_name="Sunita Rao",
                 amount_paise=300, due_date=date(2026, 12, 5))  # due today
    make_invoice(invoice_number="INV-C3", customer_name="Gamma_Works 100%", contact_name=None,
                 amount_paise=900, due_date=date(2026, 12, 20), source="CSV")
    make_invoice(invoice_number="INV-D4", customer_name="Alpha Steel", amount_paise=100,
                 due_date=date(2026, 10, 1), payment_status="PAID", paid_amount_paise=100)
    make_invoice(invoice_number="INV-E5", customer_name="Epsilon", amount_paise=700,
                 due_date=date(2026, 10, 15), payment_status="PARTIALLY_PAID", paid_amount_paise=200)
    return fixed_client


def nums(client, qs=""):
    r = client.get(f"/api/invoices?{qs}")
    assert r.status_code == 200, r.text
    return [i["invoice_number"] for i in r.json()["items"]]


def test_search_fields_and_case(data):
    assert nums(data, "search=inv-a1") == ["INV-A1"]
    assert nums(data, "search=ALPHA") == ["INV-A1", "INV-D4"]
    assert nums(data, "search=sunita") == ["INV-B2"]
    assert nums(data, "search=nomatch") == []


def test_search_escapes_wildcards(data):
    assert nums(data, "search=%25") == ["INV-C3"]  # literal '%' only
    assert nums(data, "search=_") == ["INV-C3"]  # literal '_' only


def test_filters(data):
    assert nums(data, "payment_status=PAID") == ["INV-D4"]
    assert nums(data, "workflow_status=ACTION_REQUIRED") == ["INV-A1"]
    assert nums(data, "blocker_type=MISSING_PO") == ["INV-A1"]
    assert nums(data, "source=CSV") == ["INV-C3"]


def test_overdue_only_excludes_today_paid(data):
    assert nums(data, "overdue_only=true") == ["INV-A1", "INV-E5"]
    assert len(nums(data, "overdue_only=false")) == 5


def test_date_range_inclusive(data):
    assert nums(data, "due_date_from=2026-12-05&due_date_to=2026-12-20") == ["INV-B2", "INV-C3"]
    assert nums(data, "due_date_from=2026-12-06") == ["INV-C3"]
    assert nums(data, "due_date_to=2026-10-01") == ["INV-D4"]


def test_combined_filters_and_total_reflects_filtering(data):
    r = data.get("/api/invoices?payment_status=UNPAID&overdue_only=true&limit=1&offset=0").json()
    assert r["total"] == 1 and [i["invoice_number"] for i in r["items"]] == ["INV-A1"]
    r = data.get("/api/invoices?search=alpha&payment_status=UNPAID").json()
    assert r["total"] == 1
    r = data.get("/api/invoices?search=alpha&limit=1").json()
    assert r["total"] == 2 and len(r["items"]) == 1


def test_sorting(data):
    assert nums(data, "sort_by=amount_paise&sort_order=desc") == ["INV-C3", "INV-E5", "INV-A1", "INV-B2", "INV-D4"]
    assert nums(data, "sort_by=amount_paise&sort_order=asc")[0] == "INV-D4"
    assert nums(data, "sort_by=due_date") == ["INV-D4", "INV-E5", "INV-A1", "INV-B2", "INV-C3"]
    assert nums(data, "sort_by=customer_name&sort_order=desc")[0] == "INV-C3"
    assert nums(data) == sorted(nums(data))  # default: invoice_number asc


@pytest.mark.parametrize(
    "qs", ["sort_by=password", "sort_by=id;DROP TABLE invoices", "sort_order=sideways",
           "payment_status=BOGUS", "workflow_status=x", "blocker_type=x", "source=x"],
)
def test_invalid_filter(data, qs):
    r = data.get(f"/api/invoices?{qs}")
    assert r.status_code == 422 and r.json()["error"]["code"] == "INVALID_FILTER"
    assert len(nums(data)) == 5  # table intact


def test_invalid_date_range(data):
    r = data.get("/api/invoices?due_date_from=2026-12-10&due_date_to=2026-12-01")
    assert r.status_code == 422 and r.json()["error"]["code"] == "INVALID_DATE_RANGE"
    assert data.get("/api/invoices?due_date_from=notadate").status_code == 422


def test_stable_pagination_with_ties(fixed_client, make_invoice):
    for i in range(7):
        make_invoice(invoice_number=f"TIE-{i}", due_date=date(2026, 11, 1))  # identical sort keys
    seen = []
    for off in range(0, 7, 3):
        seen += nums(fixed_client, f"sort_by=due_date&limit=3&offset={off}")
    assert seen == [f"TIE-{i}" for i in range(7)]
    assert len(set(seen)) == 7


def test_limit_caps_preserved(data):
    assert data.get("/api/invoices?limit=101").status_code == 422
    r = data.get("/api/invoices").json()
    assert (r["limit"], r["offset"]) == (50, 0)


def test_response_has_expanded_fields(data):
    item = data.get("/api/invoices?search=INV-E5").json()["items"][0]
    assert item["paid_amount_paise"] == 200 and item["balance_due_paise"] == 500
    assert item["days_overdue"] == 51 and item["is_overdue"] is True
    assert item["is_due_soon"] is False
    for k in ("id", "invoice_number", "currency", "blocker_type", "source", "is_demo", "created_at"):
        assert k in item

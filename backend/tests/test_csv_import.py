import pytest
from sqlalchemy import select

from app.database.models import ActivityLog, Invoice
from app.services.csv_import_service import parse_inr_to_paise, FieldError

HEADER = "invoice_number,customer_name,amount_inr,invoice_date,due_date,contact_name,contact_email,contact_phone,paid_amount_inr"
GOOD = (
    HEADER + "\n"
    "INV-2001,ABC Foods Pvt Ltd,125000.00,2026-11-01,2026-11-30,Rahul,test@example.com,+919876543210,25000.00\n"
    "INV-2002,Udupi Packaging Works,92000.00,2026-11-02,2026-11-25,Anil,anil@example.com,+919876543211,0\n"
    "INV-2003,Mangaluru Coastal Traders,185000.00,2026-10-10,2026-11-10,,,,185000.00\n"
)


def post(client, content, filename="invoices.csv"):
    data = content.encode("utf-8") if isinstance(content, str) else content
    return client.post("/api/invoices/import", files={"file": (filename, data, "text/csv")})


def by_row(body):
    return {r["row_number"]: r for r in body["results"]}


def test_valid_import(client, db):
    r = post(client, GOOD)
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "completed"
    assert (body["total_rows"], body["created_count"], body["rejected_count"]) == (3, 3, 0)
    assert [x["row_number"] for x in body["results"]] == [2, 3, 4]
    assert all(x["status"] == "CREATED" for x in body["results"])

    inv = {i.invoice_number: i for i in db.scalars(select(Invoice))}
    a = inv["INV-2001"]
    assert a.amount_paise == 12500000 and a.paid_amount_paise == 2500000
    assert a.payment_status == "PARTIALLY_PAID"
    assert inv["INV-2002"].payment_status == "UNPAID" and inv["INV-2002"].paid_amount_paise == 0
    assert inv["INV-2003"].payment_status == "PAID" and inv["INV-2003"].paid_amount_paise == 18500000
    for i in inv.values():
        assert i.source == "CSV" and i.is_demo is False
        assert i.workflow_status == "NOT_STARTED" and i.blocker_type is None
    assert inv["INV-2003"].contact_email is None and inv["INV-2003"].contact_phone is None
    assert inv["INV-2001"].contact_phone == "+919876543210"


def test_activity_created_only_for_imported(client, db):
    post(client, HEADER + "\nINV-1,A,10.00,2026-01-01,2026-02-01,,,,\nINV-2,B,0,2026-01-01,2026-02-01,,,,\n")
    logs = db.scalars(select(ActivityLog)).all()
    assert len(logs) == 1 and logs[0].event_type == "INVOICE_IMPORTED"
    assert "email" not in str(logs[0].metadata_) and "@" not in str(logs[0].metadata_)


def test_bom_supported(client):
    r = post(client, b"\xef\xbb\xbf" + GOOD.encode())
    assert r.status_code == 200 and r.json()["created_count"] == 3


def test_phone_leading_zero_preserved(client, db):
    post(client, HEADER + "\nINV-9,A,10.00,2026-01-01,2026-02-01,,,0098765 43210,\n")
    assert db.scalar(select(Invoice.contact_phone)) == "0098765 43210"


def test_header_whitespace_and_case_tolerated(client):
    text = " Invoice_Number , customer_name,AMOUNT_INR,invoice_date,due_date\nA1,X,10,2026-01-01,2026-02-01\n"
    assert post(client, text).json()["created_count"] == 1


def test_unknown_columns_reported_ignored(client, db):
    text = "invoice_number,customer_name,amount_inr,invoice_date,due_date,payment_status\nA1,X,10,2026-01-01,2026-02-01,PAID\n"
    body = post(client, text).json()
    assert body["ignored_columns"] == ["payment_status"]
    assert db.scalar(select(Invoice.payment_status)) == "UNPAID"  # status is derived, never imported


def test_missing_headers(client):
    r = post(client, "invoice_number,customer_name\nA,B\n")
    assert r.status_code == 422
    err = r.json()["error"]
    assert err["code"] == "CSV_MISSING_HEADERS"
    assert set(err["details"]["missing"]) == {"amount_inr", "invoice_date", "due_date"}


def test_duplicate_headers(client):
    r = post(client, HEADER + ",customer_name\n")
    assert r.status_code == 422 and r.json()["error"]["code"] == "CSV_DUPLICATE_HEADERS"


@pytest.mark.parametrize(
    "row,field",
    [
        ("A1,X,100,2026-13-01,2026-12-01", "invoice_date"),
        ("A1,X,100,2026-02-30,2026-12-01", "invoice_date"),
        ("A1,X,100,01/11/2026,2026-12-01", "invoice_date"),
        ("A1,X,100,2026-11-01,", "due_date"),
        ("A1,X,100,2026-11-01,2026-10-01", "due_date"),
        ("A1,   ,100,2026-11-01,2026-12-01", "customer_name"),
        ("A1,X,0,2026-11-01,2026-12-01", "amount_inr"),
        ("A1,X,-5,2026-11-01,2026-12-01", "amount_inr"),
        ("A1,X,10.999,2026-11-01,2026-12-01", "amount_inr"),
        ("A1,X,abc,2026-11-01,2026-12-01", "amount_inr"),
        ("A1,X,\"1,00,000\",2026-11-01,2026-12-01", "amount_inr"),
        ("A1,X,₹100,2026-11-01,2026-12-01", "amount_inr"),
    ],
)
def test_row_rejections(client, db, row, field):
    r = post(client, "invoice_number,customer_name,amount_inr,invoice_date,due_date\n" + row + "\n")
    assert r.status_code == 200
    res = r.json()["results"][0]
    assert res["status"] == "REJECTED" and res["row_number"] == 2
    assert field in [e["field"] for e in res["errors"]]
    assert db.scalar(select(Invoice)) is None


@pytest.mark.parametrize(
    "tail,field",
    [
        (",,,,-1", "paid_amount_inr"),
        (",,,,abc", "paid_amount_inr"),
        (",,,,101", "paid_amount_inr"),
        (",,,,10.123", "paid_amount_inr"),
        (",,bad-email,,", "contact_email"),
    ],
)
def test_optional_field_rejections(client, tail, field):
    # Columns: ...,due_date,contact_name,contact_email,contact_phone,paid_amount_inr
    row = "A1,X,100,2026-11-01,2026-12-01" + tail
    res = post(client, HEADER + "\n" + row + "\n").json()["results"][0]
    assert res["status"] == "REJECTED"
    assert field in [e["field"] for e in res["errors"]]


def test_partial_import_with_row_numbers(client, db):
    text = (
        "invoice_number,customer_name,amount_inr,invoice_date,due_date\n"
        "OK-1,A,10,2026-01-01,2026-02-01\n"
        "BAD-2,B,10,2026-99-01,2026-02-01\n"
        "OK-3,C,10,2026-01-01,2026-02-01\n"
    )
    body = post(client, text).json()
    assert body["status"] == "completed_with_errors"
    assert (body["created_count"], body["rejected_count"], body["total_rows"]) == (2, 1, 3)
    rows = by_row(body)
    assert rows[3]["status"] == "REJECTED" and rows[3]["invoice_number"] == "BAD-2"
    assert {i.invoice_number for i in db.scalars(select(Invoice))} == {"OK-1", "OK-3"}


def test_existing_invoice_skipped_not_overwritten(client, make_invoice, db):
    make_invoice(invoice_number="INV-2001", customer_name="Original", amount_paise=777)
    body = post(client, GOOD).json()
    assert body["skipped_existing_count"] == 1 and body["created_count"] == 2
    assert by_row(body)[2]["status"] == "SKIPPED_EXISTING"
    inv = db.scalar(select(Invoice).where(Invoice.invoice_number == "INV-2001"))
    assert inv.customer_name == "Original" and inv.amount_paise == 777
    assert db.scalars(select(ActivityLog).where(ActivityLog.invoice_id == inv.id)).first() is None


def test_existing_match_is_case_insensitive(client, make_invoice):
    make_invoice(invoice_number="inv-5")
    text = "invoice_number,customer_name,amount_inr,invoice_date,due_date\n  Inv-5 ,X,10,2026-01-01,2026-02-01\n"
    assert post(client, text).json()["skipped_existing_count"] == 1


def test_duplicates_inside_file(client, db):
    text = (
        "invoice_number,customer_name,amount_inr,invoice_date,due_date\n"
        "D-1,First,10,2026-01-01,2026-02-01\n"
        "d-1 ,Second,20,2026-01-01,2026-02-01\n"
    )
    body = post(client, text).json()
    rows = by_row(body)
    assert rows[2]["status"] == "CREATED"
    assert rows[3]["status"] == "SKIPPED_DUPLICATE_IN_FILE" and "row 2" in rows[3]["message"]
    assert body["skipped_duplicate_in_file_count"] == 1
    inv = db.scalars(select(Invoice)).all()
    assert len(inv) == 1 and inv[0].customer_name == "First" and inv[0].invoice_number == "D-1"


def test_reimport_idempotent(client, db):
    assert post(client, GOOD).json()["created_count"] == 3
    again = post(client, GOOD).json()
    assert again["created_count"] == 0 and again["skipped_existing_count"] == 3
    assert len(db.scalars(select(Invoice)).all()) == 3
    assert len(db.scalars(select(ActivityLog)).all()) == 3


def test_seeded_invoice_number_conflict_skipped(client):
    client.post("/api/invoices/seed")
    text = "invoice_number,customer_name,amount_inr,invoice_date,due_date\nINV-1042,Other,10,2026-01-01,2026-02-01\n"
    assert post(client, text).json()["skipped_existing_count"] == 1


def test_file_level_errors(client):
    assert post(client, GOOD, "data.txt").json()["error"]["code"] == "INVALID_CSV_FILE"
    assert post(client, GOOD, "data.txt").status_code == 400
    r = post(client, b"")
    assert r.status_code == 400 and r.json()["error"]["code"] == "INVALID_CSV_FILE"
    assert post(client, b"   \n\n").json()["error"]["code"] == "INVALID_CSV_FILE"
    r = post(client, b"\xff\xfe\x00bad\xff")
    assert r.status_code == 400 and r.json()["error"]["code"] == "CSV_INVALID_ENCODING"
    r = post(client, HEADER + '\nA,"unterminated,1,2,3\n')
    assert r.status_code == 400 and r.json()["error"]["code"] == "CSV_MALFORMED"
    r = post(client, b"a,b\x00c\n1,2\n")
    assert r.status_code == 400
    assert client.post("/api/invoices/import").status_code == 422


def test_header_only_file(client):
    body = post(client, HEADER + "\n").json()
    assert body["total_rows"] == 0 and body["status"] == "completed"


def test_oversized_file(client):
    big = HEADER + "\n" + ("x" * 1024 + "\n") * (5 * 1024 + 10)
    r = post(client, big)
    assert r.status_code == 413 and r.json()["error"]["code"] == "CSV_FILE_TOO_LARGE"


def test_too_many_rows(client, db):
    rows = "".join(f"R-{i},C,1,2026-01-01,2026-02-01\n" for i in range(1001))
    r = post(client, "invoice_number,customer_name,amount_inr,invoice_date,due_date\n" + rows)
    assert r.status_code == 422 and r.json()["error"]["code"] == "CSV_TOO_MANY_ROWS"
    assert db.scalar(select(Invoice)) is None
    ok = "".join(f"R-{i},C,1,2026-01-01,2026-02-01\n" for i in range(1000))
    assert post(client, "invoice_number,customer_name,amount_inr,invoice_date,due_date\n" + ok).json()["created_count"] == 1000


def test_row_with_too_many_columns(client):
    text = "invoice_number,customer_name,amount_inr,invoice_date,due_date\nA,B,1,2026-01-01,2026-02-01,extra\n"
    assert post(client, text).json()["results"][0]["status"] == "REJECTED"


def test_formula_like_values_stored_verbatim(client, db):
    text = "invoice_number,customer_name,amount_inr,invoice_date,due_date\nA1,=SUM(A1:A9),1,2026-01-01,2026-02-01\n"
    post(client, text)
    assert db.scalar(select(Invoice.customer_name)) == "=SUM(A1:A9)"


@pytest.mark.parametrize(
    "text,paise",
    [("125000.00", 12500000), ("0.01", 1), ("10", 1000), ("10.5", 1050), ("0.1", 10), ("19.99", 1999)],
)
def test_decimal_conversion_exact(text, paise):
    assert parse_inr_to_paise(text, "f", allow_zero=False) == paise


def test_decimal_conversion_rejects():
    for bad in ["1.234", "-1", "1e3", "NaN", "1,000", "$5", " ", "9" * 20]:
        with pytest.raises(FieldError):
            parse_inr_to_paise(bad, "f", allow_zero=False)

import time


CSV = "invoice_number,customer_name,amount_inr,invoice_date,due_date,contact_email\nTL-1,X,10,2026-01-01,2026-02-01,secret@example.com\n"


def inv_id(client, number):
    return next(i["id"] for i in client.get("/api/invoices?limit=100").json()["items"] if i["invoice_number"] == number)


def task(client, invoice_id, title):
    r = client.post("/api/tasks", json={"invoice_id": invoice_id, "title": title, "task_type": "MANUAL_REVIEW"})
    assert r.status_code == 201


def test_seeded_invoice_timeline(seeded):
    r = seeded.get(f"/api/invoices/{inv_id(seeded, 'INV-1042')}/timeline")
    body = r.json()
    assert r.status_code == 200 and body["total"] == 1 and body["limit"] == 50 and body["offset"] == 0
    ev = body["items"][0]
    assert ev["event_type"] == "INVOICE_SEEDED" and ev["created_at"].endswith("Z")
    assert set(ev) == {"id", "invoice_id", "event_type", "description", "metadata", "created_at"}
    assert ev["metadata"]["source"] == "DEMO"


def test_imported_invoice_timeline_hides_contact_data(client):
    client.post("/api/invoices/import", files={"file": ("a.csv", CSV.encode(), "text/csv")})
    body = client.get(f"/api/invoices/{inv_id(client, 'TL-1')}/timeline").json()
    assert [e["event_type"] for e in body["items"]] == ["INVOICE_IMPORTED"]
    assert "secret@example.com" not in str(body)


def test_task_event_visible_newest_first_and_pagination(seeded):
    iid = inv_id(seeded, "INV-1042")
    for n in range(3):
        task(seeded, iid, f"T{n}")
        time.sleep(0.002)
    full = seeded.get(f"/api/invoices/{iid}/timeline").json()
    assert full["total"] == 4
    types = [e["event_type"] for e in full["items"]]
    assert types == ["TASK_CREATED"] * 3 + ["INVOICE_SEEDED"]
    stamps = [e["created_at"] for e in full["items"]]
    assert stamps == sorted(stamps, reverse=True)
    assert full["items"][0]["description"].endswith("T2")
    p1 = seeded.get(f"/api/invoices/{iid}/timeline?limit=3&offset=0").json()
    p2 = seeded.get(f"/api/invoices/{iid}/timeline?limit=3&offset=3").json()
    assert len(p1["items"]) == 3 and len(p2["items"]) == 1 and p2["total"] == 4
    assert {e["id"] for e in p1["items"]}.isdisjoint(e["id"] for e in p2["items"])


def test_timeline_only_for_that_invoice(seeded):
    task(seeded, inv_id(seeded, "INV-1043"), "other")
    body = seeded.get(f"/api/invoices/{inv_id(seeded, 'INV-1042')}/timeline").json()
    assert body["total"] == 1


def test_unknown_invoice_404(client):
    r = client.get("/api/invoices/nope/timeline")
    assert r.status_code == 404 and r.json()["error"]["code"] == "INVOICE_NOT_FOUND"


def test_pagination_validation(seeded):
    assert seeded.get(f"/api/invoices/{inv_id(seeded, 'INV-1042')}/timeline?limit=0").status_code == 422

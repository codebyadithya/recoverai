from datetime import date, timedelta

from tests.conftest import TODAY


def off(days):
    return TODAY + timedelta(days=days)


def summary(client):
    r = client.get("/api/dashboard/summary")
    assert r.status_code == 200
    return r.json()


def test_empty_database(fixed_client):
    s = summary(fixed_client)
    assert s["as_of_date"] == "2026-12-05" and s["business_timezone"] == "Asia/Kolkata"
    assert s["total_invoice_count"] == 0 and s["total_outstanding_amount_paise"] == 0
    assert [b["bucket"] for b in s["ageing_buckets"]] == ["1-30", "31-60", "61-90", "90+"]
    assert all(b["invoice_count"] == 0 and b["outstanding_amount_paise"] == 0 for b in s["ageing_buckets"])


def test_exact_metrics(fixed_client, make_invoice, db):
    make_invoice(amount_paise=1000, due_date=off(-1))                                            # overdue, 1000
    make_invoice(amount_paise=2000, due_date=off(-30), blocker_type="MISSING_PO")                # bucket 1-30 edge, 2000
    make_invoice(amount_paise=3000, due_date=off(-31), payment_status="PARTIALLY_PAID",
                 paid_amount_paise=1000, blocker_type="OTHER")                                   # 31-60, bal 2000
    make_invoice(amount_paise=4000, due_date=off(-61))                                           # 61-90, 4000
    make_invoice(amount_paise=5000, due_date=off(-90))                                           # 61-90 edge, 5000
    make_invoice(amount_paise=6000, due_date=off(-91))                                           # 90+, 6000
    make_invoice(amount_paise=700, due_date=TODAY)                                               # due today: due soon, not overdue
    make_invoice(amount_paise=800, due_date=off(7))                                              # due soon edge
    make_invoice(amount_paise=900, due_date=off(8))                                              # future, not soon
    make_invoice(amount_paise=10000, due_date=off(-50), payment_status="PAID", paid_amount_paise=10000,
                 blocker_type="OTHER")                                                           # paid: excluded everywhere
    make_invoice(amount_paise=20000, due_date=off(-50), payment_status="CANCELLED", paid_amount_paise=500,
                 blocker_type="OTHER")                                                           # cancelled: excluded
    s = summary(fixed_client)

    assert s["total_invoice_count"] == 11 and s["active_invoice_count"] == 10
    assert (s["unpaid_invoice_count"], s["partially_paid_invoice_count"],
            s["paid_invoice_count"], s["cancelled_invoice_count"]) == (8, 1, 1, 1)
    assert s["total_invoiced_amount_paise"] == 1000 + 2000 + 3000 + 4000 + 5000 + 6000 + 700 + 800 + 900 + 10000
    assert s["total_paid_amount_paise"] == 1000 + 10000          # cancelled's 500 excluded
    assert s["total_outstanding_amount_paise"] == 1000 + 2000 + 2000 + 4000 + 5000 + 6000 + 700 + 800 + 900
    assert s["total_overdue_amount_paise"] == 1000 + 2000 + 2000 + 4000 + 5000 + 6000
    assert s["overdue_invoice_count"] == 6
    assert s["due_soon_invoice_count"] == 2
    assert s["unresolved_blocker_count"] == 2                   # MISSING_PO + partially paid OTHER
    b = {x["bucket"]: (x["invoice_count"], x["outstanding_amount_paise"]) for x in s["ageing_buckets"]}
    assert b == {"1-30": (2, 3000), "31-60": (1, 2000), "61-90": (2, 9000), "90+": (1, 6000)}
    assert sum(v[1] for v in b.values()) == s["total_overdue_amount_paise"]
    assert sum(v[0] for v in b.values()) == s["overdue_invoice_count"]


def test_consistent_with_invoice_balances(fixed_client, make_invoice):
    make_invoice(amount_paise=1234567, due_date=off(-5), payment_status="PARTIALLY_PAID", paid_amount_paise=234567)
    make_invoice(amount_paise=999, due_date=off(2))
    items = fixed_client.get("/api/invoices").json()["items"]
    expected = sum(i["balance_due_paise"] for i in items)
    assert summary(fixed_client)["total_outstanding_amount_paise"] == expected == 1000000 + 999
    assert all(isinstance(v, int) for k, v in summary(fixed_client).items()
               if k.endswith("_paise") or k.endswith("_count"))


def test_open_task_count(fixed_client, make_invoice):
    inv = make_invoice()
    for status in ("OPEN", "IN_PROGRESS", "AWAITING_APPROVAL", "COMPLETED", "CANCELLED"):
        r = fixed_client.post("/api/tasks", json={"invoice_id": inv.id, "title": status,
                                                  "task_type": "MANUAL_REVIEW", "status": status})
        assert r.status_code == 201
    assert summary(fixed_client)["open_task_count"] == 3


def test_seeded_demo_summary(fixed_client):
    fixed_client.post("/api/invoices/seed")
    s = summary(fixed_client)
    assert s["total_invoice_count"] == 8 and s["paid_invoice_count"] == 1
    # outstanding = total unpaid balances + partial balance (4,200,000 - 1,500,000)
    unpaid = 12500000 + 8750000 + 21000000 + 6525000 + 9800000 + 15250000
    assert s["total_outstanding_amount_paise"] == unpaid + 2700000
    assert s["total_paid_amount_paise"] == 3300000 + 1500000
    assert s["due_soon_invoice_count"] == 0  # INV-1048 is due in 12 days


def test_summary_runs_few_queries(fixed_client, make_invoice):
    from sqlalchemy import event
    make_invoice()
    engine = fixed_client.app.state.engine
    stmts = []
    event.listen(engine, "before_cursor_execute", lambda *a: stmts.append(a[2]))
    summary(fixed_client)
    assert len(stmts) <= 3

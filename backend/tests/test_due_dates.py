from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.services import invoice_service as svc
from tests.conftest import set_now

TODAY = date(2026, 12, 5)


def inv(due, status="UNPAID", amount=1000, paid=0):
    return SimpleNamespace(due_date=due, payment_status=status, amount_paise=amount, paid_amount_paise=paid)


def test_due_yesterday_today_tomorrow():
    y, t, n = (inv(TODAY + timedelta(days=d)) for d in (-1, 0, 1))
    assert svc.is_overdue(y, TODAY) and svc.days_overdue(y, TODAY) == 1
    assert not svc.is_overdue(t, TODAY) and svc.days_overdue(t, TODAY) == 0
    assert not svc.is_overdue(n, TODAY) and svc.days_overdue(n, TODAY) == 0
    assert svc.is_due_soon(t, TODAY) and svc.is_due_soon(n, TODAY)
    assert not svc.is_due_soon(y, TODAY)


def test_more_than_30_days_overdue():
    assert svc.days_overdue(inv(TODAY - timedelta(days=45)), TODAY) == 45


def test_paid_cancelled_zero_balance_not_overdue():
    past = TODAY - timedelta(days=10)
    assert svc.days_overdue(inv(past, "PAID", 1000, 1000), TODAY) == 0
    assert svc.days_overdue(inv(past, "CANCELLED"), TODAY) == 0
    assert svc.days_overdue(inv(past, "UNPAID", 1000, 1000), TODAY) == 0  # zero balance
    assert not svc.is_due_soon(inv(TODAY, "CANCELLED"), TODAY)


def test_partially_paid_overdue():
    i = inv(TODAY - timedelta(days=3), "PARTIALLY_PAID", 1000, 400)
    assert svc.is_overdue(i, TODAY) and svc.balance_due(i) == 600


def test_due_soon_window_is_seven_days_inclusive():
    assert svc.is_due_soon(inv(TODAY + timedelta(days=7)), TODAY)
    assert not svc.is_due_soon(inv(TODAY + timedelta(days=8)), TODAY)


def test_business_date_uses_kolkata():
    # 18:29 UTC = 23:59 IST (Dec 4); 18:30 UTC = 00:00 IST (Dec 5)
    assert svc.business_date(datetime(2026, 12, 4, 18, 29, tzinfo=timezone.utc), "Asia/Kolkata") == date(2026, 12, 4)
    assert svc.business_date(datetime(2026, 12, 4, 18, 30, tzinfo=timezone.utc), "Asia/Kolkata") == date(2026, 12, 5)
    assert svc.business_date(datetime(2026, 12, 4, 18, 30, tzinfo=timezone.utc), "UTC") == date(2026, 12, 4)
    with pytest.raises(ValueError):
        svc.business_date(datetime(2026, 12, 4, 18, 30), "UTC")


def test_api_overdue_flips_at_ist_midnight(client, make_invoice):
    i = make_invoice(due_date=date(2026, 12, 4))
    set_now(client, datetime(2026, 12, 4, 18, 29, tzinfo=timezone.utc))  # still Dec 4 in IST
    d = client.get(f"/api/invoices/{i.id}").json()
    assert d["days_overdue"] == 0 and d["is_overdue"] is False
    set_now(client, datetime(2026, 12, 4, 18, 30, tzinfo=timezone.utc))  # Dec 5 in IST
    d = client.get(f"/api/invoices/{i.id}").json()
    assert d["days_overdue"] == 1 and d["is_overdue"] is True
    assert d["due_date"] == "2026-12-04"  # date-only field untouched


def test_seed_uses_business_date(client):
    set_now(client, datetime(2026, 12, 4, 18, 30, tzinfo=timezone.utc))
    client.post("/api/invoices/seed")
    inv1042 = next(i for i in client.get("/api/invoices").json()["items"] if i["invoice_number"] == "INV-1042")
    assert inv1042["due_date"] == "2026-11-05"  # business date 2026-12-05 minus 30

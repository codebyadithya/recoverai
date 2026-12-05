import pytest
from pydantic import ValidationError

from app.schemas.invoice import InvoiceCreate


def make(**over):
    base = dict(invoice_number=" inv-1 ", customer_name="A", amount_paise=100,
                invoice_date="2026-01-01", due_date="2026-02-01")
    base.update(over)
    return InvoiceCreate(**base)


def test_invoice_number_normalised():
    assert make().invoice_number == "INV-1"


@pytest.mark.parametrize(
    "kw",
    [dict(paid_amount_paise=-1), dict(paid_amount_paise=101, payment_status="PAID"),
     dict(paid_amount_paise=5), dict(payment_status="PAID", paid_amount_paise=50),
     dict(payment_status="PARTIALLY_PAID"), dict(payment_status="PARTIALLY_PAID", paid_amount_paise=100)],
)
def test_payment_invariants_rejected(kw):
    with pytest.raises(ValidationError):
        make(**kw)


def test_valid_states():
    assert make(payment_status="PAID", paid_amount_paise=100)
    assert make(payment_status="PARTIALLY_PAID", paid_amount_paise=1)
    assert make(payment_status="CANCELLED", paid_amount_paise=30)

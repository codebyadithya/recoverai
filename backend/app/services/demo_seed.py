"""Synthetic demo invoices. Development/demo data only; all entities are fictional."""
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.database import repositories as repo
from app.schemas.common import InvoiceSource, PaymentStatus, WorkflowStatus

U, P, PAID = PaymentStatus.UNPAID, PaymentStatus.PARTIALLY_PAID, PaymentStatus.PAID
NS, IP, AR, AC, CL = (
    WorkflowStatus.NOT_STARTED,
    WorkflowStatus.IN_PROGRESS,
    WorkflowStatus.ACTION_REQUIRED,
    WorkflowStatus.AWAITING_CUSTOMER,
    WorkflowStatus.CLOSED,
)

# (number, customer, contact, email, phone, amount_paise, issued_days_ago,
#  due_offset_days (negative = overdue), payment_status, workflow_status, paid_amount_paise)
DEMO_INVOICES = [
    ("INV-1042", "ABC Foods Pvt. Ltd.", "Ravi Kulkarni", "accounts@abcfoods.example", "+91 90000 00001", 12500000, 75, -30, U, NS, 0),
    ("INV-1043", "Mangaluru Coastal Traders", "Meena Shetty", "payables@coastaltraders.example", "+91 90000 00002", 8750000, 60, -21, U, NS, 0),
    ("INV-1044", "Udupi Packaging Works", "Suresh Bhat", "finance@udupipack.example", "+91 90000 00003", 4200000, 90, -45, P, IP, 1500000),
    ("INV-1045", "Western Foods Distribution", "Anita Desai", "ap@westernfoods.example", "+91 90000 00004", 21000000, 50, -15, U, AR, 0),
    ("INV-1046", "Coastal Industrial Supplies", "Prakash Naik", "accounts@coastalindustrial.example", "+91 90000 00005", 6525000, 100, -60, U, AC, 0),
    ("INV-1047", "Sahyadri Components", "Lakshmi Hegde", "billing@sahyadri.example", "+91 90000 00006", 3300000, 40, -10, PAID, CL, 3300000),
    ("INV-1048", "Malnad Paper Products", "Kiran Rao", "ap@malnadpaper.example", "+91 90000 00007", 9800000, 18, 12, U, NS, 0),
    ("INV-1049", "Konkan Logistics Materials", "Divya Pai", "accounts@konkanlogistics.example", "+91 90000 00008", 15250000, 38, -8, U, NS, 0),
]


def seed_demo_invoices(db: Session, today: date | None = None) -> dict[str, int]:
    """Insert missing demo invoices. Never overwrites existing rows. Caller commits."""
    today = today or date.today()
    existing = repo.existing_invoice_numbers(db, [row[0] for row in DEMO_INVOICES])
    inserted = 0
    for number, customer, contact, email, phone, amount, issued_ago, due_off, pay, wf, paid in DEMO_INVOICES:
        if number in existing:
            continue
        invoice = repo.add_invoice(
            db,
            invoice_number=number,
            customer_name=customer,
            contact_name=contact,
            contact_email=email,
            contact_phone=phone,
            amount_paise=amount,
            paid_amount_paise=paid,
            currency="INR",
            invoice_date=today - timedelta(days=issued_ago),
            due_date=today + timedelta(days=due_off),
            payment_status=pay.value,
            workflow_status=wf.value,
            blocker_type=None,
            source=InvoiceSource.DEMO.value,
            is_demo=True,
        )
        repo.add_activity(
            db,
            invoice.id,
            "INVOICE_SEEDED",
            f"Demo invoice {number} created.",
            {"source": "DEMO", "invoice_number": number},
        )
        inserted += 1
    return {
        "inserted_count": inserted,
        "skipped_count": len(DEMO_INVOICES) - inserted,
        "total_count": len(DEMO_INVOICES),
    }

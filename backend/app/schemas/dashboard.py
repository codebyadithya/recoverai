from datetime import date

from pydantic import BaseModel


class AgeingBucket(BaseModel):
    bucket: str  # "1-30" | "31-60" | "61-90" | "90+"
    min_days_overdue: int
    max_days_overdue: int | None  # null = open-ended
    invoice_count: int
    outstanding_amount_paise: int


class DashboardSummary(BaseModel):
    as_of_date: date
    business_timezone: str
    total_invoice_count: int
    active_invoice_count: int
    unpaid_invoice_count: int
    partially_paid_invoice_count: int
    paid_invoice_count: int
    cancelled_invoice_count: int
    total_invoiced_amount_paise: int
    total_paid_amount_paise: int
    total_outstanding_amount_paise: int
    total_overdue_amount_paise: int
    overdue_invoice_count: int
    due_soon_invoice_count: int
    open_task_count: int
    unresolved_blocker_count: int
    ageing_buckets: list[AgeingBucket]

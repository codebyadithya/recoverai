"""Dashboard summary: every figure comes from SQL aggregates (integer paise)."""
from datetime import date

from sqlalchemy.orm import Session

from app.database import repositories as repo
from app.schemas.dashboard import AgeingBucket, DashboardSummary


def build_summary(db: Session, today: date, timezone_name: str) -> DashboardSummary:
    agg = repo.invoice_aggregates(db, today)
    buckets = [
        AgeingBucket(
            bucket=name,
            min_days_overdue=lo,
            max_days_overdue=hi,
            invoice_count=agg[f"b_{name}_count"],
            outstanding_amount_paise=agg[f"b_{name}_amount"],
        )
        for name, (lo, hi) in repo.AGEING_BUCKETS.items()
    ]
    fields = {k: v for k, v in agg.items() if not k.startswith("b_")}
    return DashboardSummary(
        as_of_date=today,
        business_timezone=timezone_name,
        open_task_count=repo.open_task_count(db),
        ageing_buckets=buckets,
        **fields,
    )

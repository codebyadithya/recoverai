"""Shared request dependencies."""
from datetime import date, datetime, timezone

from fastapi import Request

from app.services.invoice_service import business_date


def utc_now(request: Request) -> datetime:
    """Current UTC time; tests may replace app.state.clock with a fixed clock."""
    clock = getattr(request.app.state, "clock", None)
    return clock() if clock else datetime.now(timezone.utc)


def get_business_today(request: Request) -> date:
    return business_date(utc_now(request), request.app.state.settings.business_timezone)

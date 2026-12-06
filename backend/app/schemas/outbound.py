"""Outbound (PSTN) call schemas (B6)."""
import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.common import PageMeta

LanguageCode = Literal["en-IN", "kn-IN", "hi-IN"]
E164 = re.compile(r"^\+[1-9][0-9]{7,14}$")
OutboundState = Literal["CREATED", "DISPATCHING", "ACCEPTED", "ROOM_ACTIVE", "COMPLETED", "FAILED", "OUTCOME_UNKNOWN", "EXPIRED"]


def mask_number(number: str | None) -> str | None:
    """+919876543210 -> +91*******3210. Phone numbers are never returned or logged in full."""
    if not number:
        return number
    return number[:3] + "*" * max(len(number) - 7, 1) + number[-4:]


class OutboundCallRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    invoice_id: str = Field(min_length=1, max_length=64)
    destination_number: str
    confirm: bool = False
    language_code: LanguageCode = "en-IN"  # fixed for the whole call; stored before dispatch

    @field_validator("destination_number")
    @classmethod
    def _e164(cls, v: str) -> str:
        v = v.strip()
        if not E164.match(v):
            raise ValueError("destination_number must be E.164, e.g. +911234567890")
        return v

    @model_validator(mode="after")
    def _confirmed(self):
        if self.confirm is not True:
            raise ValueError("confirm must be true to place a real phone call")
        return self


class OutboundCallView(BaseModel):
    outbound_call_id: str
    invoice_id: str
    voice_session_id: str | None
    state: OutboundState
    language_code: str | None  # null on calls created before B7 (English)
    destination_masked: str
    room_name: str | None
    participant_id: str | None
    sip_call_id: str | None
    dispatch_id: str | None
    failure_code: str | None
    failure_message: str | None
    dispatched_at: datetime | None
    callback_received_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime
    # Honest reading aid: ACCEPTED / ROOM_ACTIVE never prove that anyone answered.
    answered_confirmed: bool = False


class OutboundCallResponse(OutboundCallView):
    reused: bool


class OutboundCallListResponse(PageMeta):
    items: list[OutboundCallView]


class ResolveUnknownRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resolution: Literal["NOT_PLACED", "PLACED"]
    confirm: bool = False

    @model_validator(mode="after")
    def _confirmed(self):
        if self.confirm is not True:
            raise ValueError("confirm must be true")
        return self

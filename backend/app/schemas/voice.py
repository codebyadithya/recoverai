"""Voice session, transcript and callback schemas."""
import re
import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.common import PageMeta

DEFAULT_PARTICIPANT_NAME = "RecoverAI Demo Participant"
MAX_TRANSCRIPT_CHARS = 4000
_SPEAKER_RE = re.compile(r"^[A-Za-z0-9_.:\- ]{1,50}$")

VoiceStatus = Literal["CREATING", "READY", "ACTIVE", "ENDED", "FAILED", "CREATION_UNKNOWN"]
LanguageCode = Literal["en-IN", "kn-IN", "hi-IN"]
VOICE_EVENT_TYPES = ("room_started", "room_finished", "participant_joined", "participant_left")


class VoiceSessionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    invoice_id: str = Field(min_length=1, max_length=64, description="Invoice UUID (not the invoice number)")
    participant_name: str = Field(default=DEFAULT_PARTICIPANT_NAME, min_length=1, max_length=100)
    # Fixed for the whole session. English stays the default so existing clients keep working.
    language_code: LanguageCode = "en-IN"

    @field_validator("participant_name", mode="before")
    @classmethod
    def _clean_name(cls, v):
        if isinstance(v, str):
            v = " ".join(v.split())
        return v or DEFAULT_PARTICIPANT_NAME


class VoiceSessionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    session_id: str = Field(validation_alias="id")
    invoice_id: str
    provider: str
    room_name: str | None
    agent_name: str | None
    participant_identity: str
    participant_name: str
    status: VoiceStatus
    language_code: str | None  # null on sessions created before B7 (English)
    started_at: datetime | None
    ended_at: datetime | None
    participant_joined_at: datetime | None
    participant_left_at: datetime | None
    created_at: datetime
    updated_at: datetime
    failure_code: str | None
    failure_message: str | None


class VoiceSessionCreateResponse(BaseModel):
    """Returned once, at creation. `token` is an ephemeral provider credential: never stored."""

    session_id: str
    provider: str
    room_name: str
    agent_name: str
    participant_identity: str
    participant_name: str
    status: VoiceStatus
    language_code: str
    token: str
    created_at: datetime


class TranscriptSubmit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_entry_id: uuid.UUID
    speaker: str
    text: str
    is_final: bool
    # Optional, stored only if the client has them from a real provider event. Never invented.
    detected_language_code: str | None = Field(default=None, max_length=10)
    language_probability: float | None = Field(default=None, ge=0, le=1, allow_inf_nan=False)

    @field_validator("detected_language_code")
    @classmethod
    def _lang(cls, v: str | None):
        if v is not None and not re.fullmatch(r"[a-z]{2,3}(-[A-Z]{2})?|unknown", v):
            raise ValueError("detected_language_code must look like 'kn-IN' or 'unknown'")
        return v

    @field_validator("speaker")
    @classmethod
    def _speaker(cls, v: str) -> str:
        v = v.strip()
        if not _SPEAKER_RE.match(v):
            raise ValueError("speaker must be 1-50 characters: letters, digits, space, _ . : -")
        return v

    @field_validator("text")
    @classmethod
    def _text(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("text must not be empty")
        if len(v) > MAX_TRANSCRIPT_CHARS:
            raise ValueError(f"text must be at most {MAX_TRANSCRIPT_CHARS} characters")
        return v


class TranscriptEntryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    client_entry_id: str
    sequence: int
    speaker: str
    text: str
    is_final: bool
    detected_language_code: str | None = None
    language_probability: float | None = None
    created_at: datetime


class TranscriptSubmitResponse(BaseModel):
    result: Literal["CREATED", "DUPLICATE", "IGNORED_NON_FINAL"]
    entry: TranscriptEntryResponse | None


class TranscriptListResponse(PageMeta):
    session_id: str
    items: list[TranscriptEntryResponse]


class EventAck(BaseModel):
    status: Literal["processed", "duplicate", "unmatched"]

"""Language capability / readiness schemas (B7). Non-secret information only."""
from datetime import datetime

from pydantic import BaseModel


class ProviderCheck(BaseModel):
    checked_at: datetime | None  # null = never verified against the provider
    ok: bool | None  # null = unknown
    problems: list[str]
    last_error: str | None = None  # a failed re-check never erases the last known result


class LanguageInfo(BaseModel):
    language_code: str
    display_name: str
    native_name: str
    enabled: bool
    selectable: bool  # what a UI may offer: enabled + fully configured + not known-broken
    validation_status: str  # DISABLED | INCOMPLETE | CONFIGURED | PROVIDER_VERIFIED | PROVIDER_MISMATCH | LIVE_VERIFIED
    stt_model: str
    tts_model: str
    provider_check: ProviderCheck


class LanguagesResponse(BaseModel):
    default_language: str
    languages: list[LanguageInfo]

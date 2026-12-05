"""Application settings loaded from environment variables / backend/.env."""
import re
from pathlib import Path
from zoneinfo import ZoneInfo
from typing import Annotated

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# backend/.env, resolved from this file so it works regardless of the CWD.
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_FILE, env_file_encoding="utf-8", extra="ignore"
    )

    app_name: str = "RecoverAI API"
    app_env: str = "development"
    database_url: str = "sqlite:///./recoverai.db"
    log_level: str = "INFO"
    # Comma-separated in the environment; never a wildcard (credentials allowed).
    cors_origins: Annotated[list[str], NoDecode] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]
    demo_seed_enabled: bool = True
    business_timezone: str = "Asia/Kolkata"

    # --- Hey Koala (voice) ---------------------------------------------------
    # Provider credentials/secrets are SecretStr so they never appear in repr/logs.
    heykoala_api_key: SecretStr | None = None
    heykoala_web_call_url: str = "https://worker.heykoala.ai/webCall"
    public_base_url: str | None = None  # public HTTPS origin reachable by Hey Koala
    heykoala_web_call_timeout_seconds: float = 30.0
    heykoala_agent_config_secret: SecretStr | None = None
    heykoala_events_secret: SecretStr | None = None
    supplier_name: str | None = None  # spoken supplier identity; never invented
    heykoala_first_message: str = (
        "Hello, I am RecoverAI's AI assistant. I am an automated assistant, not a person, "
        "and I would like to talk briefly about invoice {{invoice_number}}. "
        "Is now a good time?"
    )

    # --- ForgeX model gateway (OpenRouter-compatible, routed via Amazon Bedrock) -----
    # Server-side only. The key is NOT an AWS credential and must never reach the frontend.
    forgex_model_api_key: SecretStr | None = None
    forgex_model_base_url: str = "https://openrouter.ai/api/v1"
    forgex_model_id: str = "anthropic/claude-haiku-5.5"
    forgex_model_timeout_seconds: float = 60.0
    forgex_model_temperature: float = 0.1
    forgex_model_max_output_tokens: int = 1600
    forgex_model_max_transcript_chars: int = 30000
    forgex_model_max_transcript_entries: int = 100
    voice_analysis_prompt_version: str = "1.0.0"
    voice_analysis_schema_version: str = "1.0.0"
    analysis_confidence_threshold: float = 0.75  # below this, human review is mandatory

    heykoala_model_type: str = "standard"
    heykoala_stt_provider: str = "sarvam"
    heykoala_stt_model: str = "saaras:v3"
    heykoala_stt_language: str = "en-IN"
    heykoala_llm_provider: str = "inference"
    heykoala_llm_model: str = "gemini-3.1-flash-lite"
    heykoala_llm_temperature: float = 0.4
    heykoala_tts_provider: str = "sarvam"
    heykoala_tts_model: str = "bulbul:v3"
    heykoala_tts_language: str = "en-IN"
    heykoala_tts_speaker: str = "shubh"
    heykoala_noise_cancellation: bool = True
    heykoala_noise_cancellation_provider: str = "krisp_viva"  # krisp | krisp_viva | hush
    heykoala_noise_cancellation_level: float = 75

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value):
        if isinstance(value, str):
            return [o.strip() for o in value.split(",") if o.strip()]
        return value

    @field_validator("business_timezone")
    @classmethod
    def _valid_tz(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except Exception as exc:  # unknown key / missing tz database
            raise ValueError(f"Unknown business timezone: {value}") from exc
        return value

    @field_validator("forgex_model_base_url")
    @classmethod
    def _model_base_url(cls, value: str) -> str:
        if not value.startswith("https://"):
            raise ValueError("FORGEX_MODEL_BASE_URL must be https://")
        return value.rstrip("/")

    @field_validator("forgex_model_id")
    @classmethod
    def _model_id(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("FORGEX_MODEL_ID must not be empty")
        return value.strip()

    @field_validator("forgex_model_timeout_seconds")
    @classmethod
    def _model_timeout(cls, value: float) -> float:
        if not 5 <= value <= 300:
            raise ValueError("FORGEX_MODEL_TIMEOUT_SECONDS must be between 5 and 300")
        return value

    @field_validator("forgex_model_temperature")
    @classmethod
    def _model_temperature(cls, value: float) -> float:
        if not 0 <= value <= 2:
            raise ValueError("FORGEX_MODEL_TEMPERATURE must be between 0 and 2")
        return value

    @field_validator("forgex_model_max_output_tokens")
    @classmethod
    def _model_max_tokens(cls, value: int) -> int:
        if not 100 <= value <= 8000:
            raise ValueError("FORGEX_MODEL_MAX_OUTPUT_TOKENS must be between 100 and 8000")
        return value

    @field_validator("forgex_model_max_transcript_chars", "forgex_model_max_transcript_entries")
    @classmethod
    def _positive(cls, value: int) -> int:
        if value < 1:
            raise ValueError("transcript limits must be positive")
        return value

    @field_validator("analysis_confidence_threshold")
    @classmethod
    def _threshold(cls, value: float) -> float:
        if not 0 <= value <= 1:
            raise ValueError("ANALYSIS_CONFIDENCE_THRESHOLD must be between 0 and 1")
        return value

    @field_validator("heykoala_api_key", "heykoala_agent_config_secret", "heykoala_events_secret", "forgex_model_api_key", mode="before")
    @classmethod
    def _blank_secret_is_none(cls, value):
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("heykoala_agent_config_secret", "heykoala_events_secret")
    @classmethod
    def _callback_secret_strength(cls, value: SecretStr | None):
        # Used as a URL path segment: require URL-safe characters and enough entropy.
        if value is not None and not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", value.get_secret_value()):
            raise ValueError("callback secrets must be 32-128 URL-safe characters [A-Za-z0-9_-]")
        return value

    @field_validator("public_base_url", mode="before")
    @classmethod
    def _public_base_url(cls, value):
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        value = value.strip().rstrip("/")
        if not value.startswith("https://") or len(value) <= len("https://"):
            raise ValueError("PUBLIC_BASE_URL must be an https:// URL")
        return value

    @field_validator("heykoala_web_call_url")
    @classmethod
    def _web_call_url(cls, value: str) -> str:
        if not value.startswith("https://"):
            raise ValueError("HEYKOALA_WEB_CALL_URL must be https://")
        return value

    @field_validator("heykoala_web_call_timeout_seconds")
    @classmethod
    def _timeout(cls, value: float) -> float:
        if not 1 <= value <= 120:
            raise ValueError("HEYKOALA_WEB_CALL_TIMEOUT_SECONDS must be between 1 and 120")
        return value

    @field_validator("heykoala_llm_temperature")
    @classmethod
    def _temperature(cls, value: float) -> float:
        if not 0 <= value <= 2:
            raise ValueError("HEYKOALA_LLM_TEMPERATURE must be between 0 and 2")
        return value

    @field_validator("heykoala_noise_cancellation_provider")
    @classmethod
    def _nc_provider(cls, value: str) -> str:
        # Allowed values per the Hey Koala OpenAPI spec (WebCallRequest).
        if value not in ("krisp", "krisp_viva", "hush"):
            raise ValueError("HEYKOALA_NOISE_CANCELLATION_PROVIDER must be krisp, krisp_viva or hush")
        return value

    @field_validator("heykoala_noise_cancellation_level")
    @classmethod
    def _nc_level(cls, value: float) -> float:
        if not 0 <= value <= 100:
            raise ValueError("HEYKOALA_NOISE_CANCELLATION_LEVEL must be between 0 and 100")
        return value

    @field_validator(
        "heykoala_model_type", "heykoala_stt_provider", "heykoala_stt_model", "heykoala_stt_language",
        "heykoala_llm_provider", "heykoala_llm_model", "heykoala_tts_provider", "heykoala_tts_model",
        "heykoala_tts_language", "heykoala_tts_speaker",
    )
    @classmethod
    def _non_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("voice configuration values must not be empty")
        return value.strip()

    @field_validator("cors_origins")
    @classmethod
    def _no_wildcard(cls, value: list[str]) -> list[str]:
        if "*" in value:
            raise ValueError("Wildcard CORS origin is not allowed")
        return value


def missing_voice_settings(settings: Settings) -> list[str]:
    """Names (never values) of settings required before a voice session can be created."""
    missing = []
    if settings.heykoala_api_key is None:
        missing.append("HEYKOALA_API_KEY")
    if settings.public_base_url is None:
        missing.append("PUBLIC_BASE_URL")
    if settings.heykoala_agent_config_secret is None:
        missing.append("HEYKOALA_AGENT_CONFIG_SECRET")
    if settings.heykoala_events_secret is None:
        missing.append("HEYKOALA_EVENTS_SECRET")
    return missing


def get_settings() -> Settings:
    return Settings()

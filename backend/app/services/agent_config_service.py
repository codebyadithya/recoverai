"""Hey Koala agent-configuration callback.

Verified (OpenAPI v2.0.0, WebCallRequest.webhook_url): the agent POSTs
``{room_name, phone_number, metadata}`` and expects the agent config JSON, or
``{"allow": false}`` to reject. The config RESPONSE schema below follows the ForgeX
organiser guide (the OpenAPI spec does not define it); it has not yet been confirmed
against a live provider session.
"""
import hmac
import logging
import re
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.voice_reliability import REFERENCE_VAD, vad_config
from app.core.exceptions import AppError
from app.database import repositories as repo
from app.database.models import VoiceSession, VoiceSessionStatus as S
from app.services import invoice_service, language_profiles

logger = logging.getLogger("recoverai.voice")

PROMPT_PATH = Path(__file__).resolve().parents[1] / "prompts" / "heykoala_agent.md"
SYNTHETIC_OUTBOUND_PROMPT_PATH = Path(__file__).resolve().parents[1] / "prompts" / "heykoala_outbound_demo_agent.md"
CALL_EVENTS = ["room_started", "room_finished", "participant_joined", "participant_left"]
VAD_CONFIG = REFERENCE_VAD.model_dump()  # pre-B8 reference values; the live value comes from settings
REJECT = {"allow": False}
_SERVABLE = (S.CREATING, S.READY, S.ACTIVE)  # CREATING: agent can call before /webCall returns
_PLACEHOLDER = re.compile(r"\{\{(\w+)\}\}")


def secrets_match(supplied: str, expected) -> bool:
    """Constant-time comparison; an unconfigured secret never matches."""
    if expected is None:
        return False
    return hmac.compare_digest(supplied.encode("utf-8"), expected.get_secret_value().encode("utf-8"))


def authenticate(supplied: str, expected) -> None:
    if not secrets_match(supplied, expected):
        # 404 so the callback path is not distinguishable from a nonexistent route.
        raise AppError(404, "CALLBACK_AUTHENTICATION_FAILED", "Not found")


def _clean_value(value: str, limit: int = 120) -> str:
    """Make untrusted text (e.g. a CSV customer name) safe to embed in a prompt line."""
    value = re.sub(r"[\x00-\x1f\x7f]+", " ", str(value))
    value = value.replace("{{", "").replace("}}", "")
    return " ".join(value.split())[:limit]


def render(template: str, values: dict[str, str]) -> str:
    """Single-pass placeholder substitution: substituted text is never re-scanned."""
    return _PLACEHOLDER.sub(lambda m: values.get(m.group(1), m.group(0)), template)


def build_values(settings: Settings, invoice, today, profile: "language_profiles.LanguageProfile | None" = None) -> dict[str, str]:
    profile = profile or language_profiles.build_profile(settings, language_profiles.DEFAULT_LANGUAGE)
    balance = invoice_service.balance_due(invoice)
    overdue = invoice_service.days_overdue(invoice, today)
    if overdue > 0:
        timing = f"{overdue} day(s) past the due date"
    elif invoice.due_date == today:
        timing = "due today"
    else:
        timing = f"due in {(invoice.due_date - today).days} day(s)"
    configured = _clean_value(settings.supplier_name) if settings.supplier_name else None
    return {
        "supplier": configured or "the supplier",
        # What the agent SPEAKS when no supplier name is configured: in the conversation language.
        "supplier_spoken": configured or profile.supplier_fallback,
        "language_instructions": profile.language_instructions,
        "invoice_number": _clean_value(invoice.invoice_number),
        "customer_name": _clean_value(invoice.customer_name),
        "amount": invoice_service.paise_to_inr_spoken(invoice.amount_paise),
        "balance_due": invoice_service.paise_to_inr_spoken(balance),
        "due_date": invoice.due_date.strftime("%d %B %Y"),
        "timing": timing,
    }


def build_agent_config(settings: Settings, invoice, today, *, prompt_path: Path | None = None,
                       first_message: str | None = None, profile: "language_profiles.LanguageProfile | None" = None,
                       channel: str = "browser") -> dict:
    """Agent configuration. With no profile this is the English behaviour that existed before B7; the
    browser and outbound callbacks pass the session's/call's persisted language profile and their channel."""
    profile = profile or language_profiles.build_profile(settings, language_profiles.DEFAULT_LANGUAGE)
    values = build_values(settings, invoice, today, profile)

    # CALLTEST invoices are demonstrations, never genuine receivables.
    synthetic_demo = (
        channel == "outbound"
        and invoice.invoice_number.startswith("CALLTEST-")
    )

    if synthetic_demo:
        values.update({
            "amount": "not applicable for this synthetic demonstration",
            "balance_due": "not applicable for this synthetic demonstration",
            "due_date": "not applicable for this synthetic demonstration",
            "timing": "synthetic demonstration; no payment is due",
        })

    base = settings.public_base_url
    if first_message is None:
        if synthetic_demo:
            first_message = (
                "Hello, this is RecoverAI's automated AI assistant. "
                "This is a pre-arranged product demonstration using synthetic invoice data. "
                "No real payment is due or requested. "
                "May I continue with a brief demonstration?"
            )
        elif channel == "outbound":
            first_message = profile.first_message_outbound or settings.heykoala_outbound_first_message
        else:
            first_message = profile.first_message_browser or settings.heykoala_first_message
    active_prompt_path = (
        SYNTHETIC_OUTBOUND_PROMPT_PATH
        if synthetic_demo
        else (prompt_path or PROMPT_PATH)
    )
    return {
        "system_prompt": render(active_prompt_path.read_text(encoding="utf-8"), values),
        "model_type": settings.heykoala_model_type,
        "first_message": render(first_message, values),
        "uninterruptible_greeting": False,
        "stt_config": profile.stt_config(),
        "llm_config": {
            "provider": settings.heykoala_llm_provider,
            "config": {"model": settings.heykoala_llm_model, "temperature": settings.heykoala_llm_temperature},
        },
        "tts_config": profile.tts_config(),
        "tools": [],
        "mcp_servers": "",
        "vad_config": vad_config(settings),
        "call_event_webhook": {
            "webhook_url": f"{base}/api/voice/events/{settings.heykoala_events_secret.get_secret_value()}",
            "call_events": list(CALL_EVENTS),
        },
    }


def handle_agent_config(db: Session, settings: Settings, payload, today) -> dict:
    """Return agent config for a known, servable session, else {"allow": false}.

    The callback metadata is used ONLY to find the session; all invoice facts come from the DB.
    """
    if not isinstance(payload, dict):
        raise AppError(422, "CALLBACK_INVALID_PAYLOAD", "Callback payload must be a JSON object")
    metadata = payload.get("metadata")
    session_id = metadata.get("session_id") if isinstance(metadata, dict) else None
    if not isinstance(session_id, str) or not session_id:
        logger.warning("Agent config callback without a session reference")
        return dict(REJECT)
    session: VoiceSession | None = db.get(VoiceSession, session_id)
    if session is None or session.status not in _SERVABLE:
        logger.warning("Agent config callback rejected (unknown or non-servable session)")
        return dict(REJECT)
    room = payload.get("room_name")
    if session.room_name and isinstance(room, str) and room != session.room_name:
        logger.warning("Agent config callback rejected (room mismatch, session=%s)", session.id)
        return dict(REJECT)
    invoice = repo.get_invoice(db, session.invoice_id)
    if invoice is None or not invoice_service.has_open_balance(invoice):
        return dict(REJECT)
    # Language comes ONLY from the persisted session (never from callback metadata). An unknown or
    # disabled language is denied rather than silently replaced by another one.
    profile = language_profiles.resolve_for_callback(settings, session.language_code)
    if profile is None:
        logger.warning("Agent config callback rejected (language not servable, session=%s)", session.id)
        return dict(REJECT)
    config = build_agent_config(settings, invoice, today, profile=profile, channel="browser")
    record_served_config(db, session, profile)
    return config


def record_served_config(db: Session, session: VoiceSession, profile) -> None:
    """Remember which speech configuration HeyKoala was actually given for this session."""
    session.served_stt_provider, session.served_stt_model = profile.stt_provider, profile.stt_model
    session.served_tts_model, session.served_tts_speaker = profile.tts_model, profile.tts_speaker
    db.commit()

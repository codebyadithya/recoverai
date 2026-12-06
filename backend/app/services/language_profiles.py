"""Centralised language profiles for voice conversations (B7).

One typed definition feeds the browser WebCall callback, the outbound PSTN callback, the readiness API
and the prompts, so language ids, models and voices are never scattered through the code.

STT/TTS are Sarvam models hosted BY HeyKoala; RecoverAI only returns HeyKoala's documented
`stt_config` / `tts_config` shape (STT field `language`; TTS field `target_language_code`). Models are the
shared HEYKOALA_STT_MODEL / HEYKOALA_TTS_MODEL settings and speakers are per language (HEYKOALA_TTS_SPEAKER_*,
falling back to HEYKOALA_TTS_SPEAKER), so everything stays adjustable without code changes.

The conversation language is FIXED for the whole session/call (explicit selection). Automatic language
switching is deliberately not implemented: STT can detect a language, but nothing here proves HeyKoala switches
the spoken TTS language mid-call.
"""
from dataclasses import dataclass, field

from app.core.config import Settings
from app.core.exceptions import AppError

LANGUAGE_CODES = ("en-IN", "kn-IN", "hi-IN")
DEFAULT_LANGUAGE = "en-IN"


class LanguageError(Exception):
    """Unknown language code. Callers must deny/reject, never silently default."""


@dataclass(frozen=True)
class LanguageProfile:
    language_code: str
    display_name: str
    native_name: str
    enabled: bool
    stt_provider: str
    stt_model: str
    stt_language: str
    tts_provider: str
    tts_model: str
    tts_language: str
    tts_speaker: str
    system_prompt_language: str
    validation_status: str  # DISABLED | INCOMPLETE | CONFIGURED | LIVE_VERIFIED (provider checks are layered on top)
    # Not part of the provider contract: conversation copy for this language.
    supplier_fallback: str = field(default="the supplier", compare=False)
    language_instructions: str = field(default="", compare=False)
    first_message_browser: str | None = field(default=None, compare=False)  # None => use configured setting
    first_message_outbound: str | None = field(default=None, compare=False)

    def is_complete(self) -> bool:
        return all([self.stt_provider, self.stt_model, self.stt_language, self.tts_provider, self.tts_model,
                    self.tts_language, self.tts_speaker])

    def stt_config(self) -> dict:
        return {"provider": self.stt_provider, "config": {"model": self.stt_model, "language": self.stt_language}}

    def tts_config(self) -> dict:
        return {"provider": self.tts_provider,
                "config": {"model": self.tts_model, "target_language_code": self.tts_language,
                           "speaker": self.tts_speaker}}


_BASE_RULES = (
    "Keep invoice numbers, company and customer names, payment references and every amount and date exactly "
    "as given in the verified invoice context; you may SAY numbers and dates naturally in the conversation "
    "language but must never change a value. Business intent and every safety rule in this prompt are identical "
    "in every language. The language of this conversation is fixed: do not switch languages on your own."
)
_WRONG_LANGUAGE = (
    "If the participant answers in a different language, do not switch. Politely say, in {lang}, that this "
    "conversation is in {lang}, and ask whether they can continue in {lang}. If they cannot, say that the "
    "supplier's team will follow up in their preferred language, and end the call politely."
)

# Conversation copy. Kannada and Hindi wording needs review by a native speaker before production use.
_STATIC = {
    "en-IN": dict(
        display_name="English", native_name="English", prompt_language="English",
        supplier_fallback="the supplier",
        instructions="Speak in clear, professional Indian English. " + _BASE_RULES,
        first_browser=None, first_outbound=None,
    ),
    "kn-IN": dict(
        display_name="Kannada", native_name="ಕನ್ನಡ", prompt_language="Kannada",
        supplier_fallback="ಸರಬರಾಜುದಾರರು",
        instructions=(
            "Conduct the ENTIRE conversation in natural, polite Kannada, writing everything you say in Kannada "
            "script (ಕನ್ನಡ). Use respectful forms of address. Explain finance terms (invoice, purchase order, "
            "goods receipt note, approval, balance) in simple Kannada, or keep the English term when that is how "
            "people normally say it; do not translate word-for-word. " + _BASE_RULES + " "
            + _WRONG_LANGUAGE.format(lang="Kannada")),
        first_browser=("ನಮಸ್ಕಾರ, ನಾನು RecoverAI ಯ AI ಸಹಾಯಕ. ನಾನು ಮನುಷ್ಯನಲ್ಲ, ಸ್ವಯಂಚಾಲಿತ ಸಹಾಯಕ. "
                       "ಇನ್‌ವಾಯ್ಸ್ {{invoice_number}} ಬಗ್ಗೆ ಸ್ವಲ್ಪ ಮಾತನಾಡಬಹುದೇ?"),
        first_outbound=("ನಮಸ್ಕಾರ, ನಾನು RecoverAI ಯ AI ಸಹಾಯಕ, {{supplier_spoken}} ಪರವಾಗಿ ಕರೆ ಮಾಡುತ್ತಿದ್ದೇನೆ. "
                        "ನಾನು ಮನುಷ್ಯನಲ್ಲ, ಸ್ವಯಂಚಾಲಿತ ಸಹಾಯಕ. ಇನ್‌ವಾಯ್ಸ್ {{invoice_number}} ಬಗ್ಗೆ ಸ್ವಲ್ಪ ಮಾತನಾಡಬಹುದೇ?"),
    ),
    "hi-IN": dict(
        display_name="Hindi", native_name="हिन्दी", prompt_language="Hindi",
        supplier_fallback="आपूर्तिकर्ता",
        instructions=(
            "Conduct the ENTIRE conversation in natural, respectful Hindi, writing everything you say in "
            "Devanagari script (हिन्दी). Use polite forms of address (आप). Explain finance terms (invoice, "
            "purchase order, goods receipt note, approval, balance) in simple Hindi, or keep the English term "
            "when that is how people normally say it; do not translate word-for-word. " + _BASE_RULES + " "
            + _WRONG_LANGUAGE.format(lang="Hindi")),
        first_browser=("नमस्ते, मैं RecoverAI का AI सहायक हूँ। मैं इंसान नहीं, एक स्वचालित सहायक हूँ। "
                       "क्या हम इनवॉइस {{invoice_number}} के बारे में थोड़ी बात कर सकते हैं?"),
        first_outbound=("नमस्ते, मैं RecoverAI का AI सहायक हूँ और {{supplier_spoken}} की ओर से कॉल कर रहा हूँ। "
                        "मैं इंसान नहीं, एक स्वचालित सहायक हूँ। क्या हम इनवॉइस {{invoice_number}} के बारे में "
                        "थोड़ी बात कर सकते हैं?"),
    ),
}


def _speaker_for(settings: Settings, code: str) -> str:
    specific = {"en-IN": settings.heykoala_tts_speaker_en_in, "kn-IN": settings.heykoala_tts_speaker_kn_in,
                "hi-IN": settings.heykoala_tts_speaker_hi_in}[code]
    return specific or settings.heykoala_tts_speaker


def build_profile(settings: Settings, code: str) -> LanguageProfile:
    if code not in LANGUAGE_CODES:
        raise LanguageError(f"unsupported language code: {code!r}")
    meta = _STATIC[code]
    enabled = code in settings.heykoala_enabled_languages
    profile = LanguageProfile(
        language_code=code, display_name=meta["display_name"], native_name=meta["native_name"], enabled=enabled,
        stt_provider=settings.heykoala_stt_provider, stt_model=settings.heykoala_stt_model, stt_language=code,
        tts_provider=settings.heykoala_tts_provider, tts_model=settings.heykoala_tts_model, tts_language=code,
        tts_speaker=_speaker_for(settings, code), system_prompt_language=meta["prompt_language"],
        validation_status="CONFIGURED",
        supplier_fallback=meta["supplier_fallback"], language_instructions=meta["instructions"],
        first_message_browser=meta["first_browser"], first_message_outbound=meta["first_outbound"],
    )
    status = ("LIVE_VERIFIED" if code in settings.heykoala_live_verified_languages
              else "CONFIGURED" if profile.is_complete() else "INCOMPLETE")
    if not enabled:
        status = "DISABLED"
    return LanguageProfile(**{**profile.__dict__, "validation_status": status})


def all_profiles(settings: Settings) -> list[LanguageProfile]:
    return [build_profile(settings, c) for c in LANGUAGE_CODES]


def resolve_for_callback(settings: Settings, stored_code: str | None) -> LanguageProfile | None:
    """Profile for a persisted session/call, or None => the callback must DENY.

    NULL (rows created before B7) means English, the only behaviour that existed. An unknown code or a
    language that is disabled/incomplete is never silently replaced by another language.
    """
    code = stored_code or DEFAULT_LANGUAGE
    try:
        profile = build_profile(settings, code)
    except LanguageError:
        return None
    return profile if profile.enabled and profile.is_complete() else None


def selectable_codes(settings: Settings) -> list[str]:
    return [p.language_code for p in all_profiles(settings) if p.enabled and p.is_complete()]


def require_enabled(settings: Settings, code: str) -> LanguageProfile:
    """Gate for new sessions/calls: only enabled, fully configured languages may be selected."""
    try:
        profile = build_profile(settings, code)
    except LanguageError:
        raise AppError(422, "LANGUAGE_NOT_SUPPORTED", f"Unsupported language: {code}",
                       {"supported": list(LANGUAGE_CODES)})
    if not (profile.enabled and profile.is_complete()):
        raise AppError(422, "LANGUAGE_NOT_ENABLED", f"Language {code} is not enabled on this server",
                       {"enabled_languages": selectable_codes(settings)})
    return profile

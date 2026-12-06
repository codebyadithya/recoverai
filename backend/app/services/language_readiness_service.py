"""Language readiness: static configuration status + (cached) provider verification.

`evaluate` is a pure function over a provider discovery result so it is fully testable offline. Real
provider calls happen only in `verify_with_provider` (operator action / diagnostic script), and results are
cached in memory on app.state, so normal page loads never fan out to HeyKoala.
"""
import re
from datetime import datetime

from app.core.config import Settings
from app.schemas.language import LanguageInfo, LanguagesResponse, ProviderCheck
from app.services import heykoala_client, language_profiles
from app.services.language_profiles import LanguageProfile

# Voice ids look like "<name>_<language>_<style>" on language-specific catalogues (e.g. chaitra_kn_conversation).
_VOICE_ID = re.compile(r"^[a-z0-9]+_([a-z]{2,4})_[a-z0-9_]+$")
_KNOWN_TAGS = {"en", "hi", "kn", "mr", "pa", "ta", "te", "bn", "gu", "ml", "od", "as", "ur", "ne", "enhi"}
_STYLE_PREFERENCE = ("customer", "conversation", "conversational")
MODEL_PREFERENCE = {"stt": ("saaras:v4", "saaras:v3"), "tts": ("bulbul:v4-flash", "bulbul:v3")}


def voice_language_tag(voice_id: str) -> str | None:
    m = _VOICE_ID.match(voice_id or "")
    return m.group(1) if m and m.group(1) in _KNOWN_TAGS else None


def _tag_matches(tag: str, code: str) -> bool:
    short = code.split("-")[0]
    return tag == short or (tag == "enhi" and short in ("en", "hi"))


def evaluate(profile: LanguageProfile, discovery: dict) -> list[str]:
    """Problems (empty list = the effective configuration is valid for this language)."""
    problems: list[str] = []
    if profile.stt_provider != "sarvam" or profile.tts_provider != "sarvam":
        return ["PROVIDER_NOT_SARVAM: only Sarvam configurations can be verified by this check"]
    stt = discovery["stt_models"].get(profile.stt_model)
    if stt is None:
        problems.append(f"STT_MODEL_UNAVAILABLE: {profile.stt_model}")
    elif profile.stt_language not in stt:
        problems.append(f"STT_LANGUAGE_UNSUPPORTED: {profile.stt_model} does not list {profile.stt_language}")
    tts = discovery["tts_models"].get(profile.tts_model)
    if tts is None:
        problems.append(f"TTS_MODEL_UNAVAILABLE: {profile.tts_model}")
    elif profile.tts_language not in tts:
        problems.append(f"TTS_LANGUAGE_UNSUPPORTED: {profile.tts_model} does not list {profile.tts_language}")
    voices = discovery["voices"].get(profile.tts_model)
    if voices is not None:
        if profile.tts_speaker not in voices:
            problems.append(f"TTS_VOICE_NOT_IN_CATALOGUE: '{profile.tts_speaker}' is not a {profile.tts_model} voice")
        else:
            tag = voice_language_tag(profile.tts_speaker)
            if tag is not None and not _tag_matches(tag, profile.tts_language):
                problems.append(f"TTS_VOICE_LANGUAGE_MISMATCH: '{profile.tts_speaker}' is a '{tag}' voice, "
                                f"not {profile.tts_language}")
    return problems


def recommend(settings: Settings, discovery: dict) -> dict:
    """Best verified choice from what the provider actually lists (never invented)."""
    codes = language_profiles.LANGUAGE_CODES

    def pick(kind: str, models: dict) -> str | None:
        for m in MODEL_PREFERENCE[kind]:
            if m in models and all(c in models[m] for c in codes):
                return m
        return None

    stt, tts = pick("stt", discovery["stt_models"]), pick("tts", discovery["tts_models"])
    speakers: dict[str, list[str]] = {}
    if tts and tts in discovery["voices"]:
        for code in codes:
            tagged = [v for v in discovery["voices"][tts] if (t := voice_language_tag(v)) and _tag_matches(t, code)]
            short = code.split("-")[0]
            # exact language match first (bilingual 'enhi' voices after), then conversational styles, then id
            tagged.sort(key=lambda v: (voice_language_tag(v) != short,
                                       min((i for i, k in enumerate(_STYLE_PREFERENCE) if k in v), default=9), v))
            speakers[code] = tagged[:5]
    return {"stt_model": stt, "tts_model": tts, "speaker_candidates": speakers}


def verify_with_provider(settings: Settings, cache: dict, transport=None, now: datetime | None = None) -> dict:
    """One explicit provider check (a handful of GETs). Updates `cache`; on failure keeps the last result."""
    models = {p.tts_model for p in language_profiles.all_profiles(settings)}
    try:
        discovery = heykoala_client.discover_provider(settings, tts_models=sorted(models | set(MODEL_PREFERENCE["tts"])),
                                                      transport=transport)
    except heykoala_client.DiscoveryError as err:
        cache["last_error"] = err.code
        cache["last_error_at"] = now
        return cache
    results = {}
    for profile in language_profiles.all_profiles(settings):
        problems = evaluate(profile, discovery)
        results[profile.language_code] = {"ok": not problems, "problems": problems}
    cache.update(checked_at=now, results=results, last_error=None, recommendation=recommend(settings, discovery))
    return cache


def build_response(settings: Settings, cache: dict | None) -> LanguagesResponse:
    cache = cache or {}
    results = cache.get("results", {})
    infos = []
    for profile in language_profiles.all_profiles(settings):
        r = results.get(profile.language_code)
        check = ProviderCheck(checked_at=cache.get("checked_at") if r else None, ok=r["ok"] if r else None,
                              problems=list(r["problems"]) if r else [], last_error=cache.get("last_error"))
        usable = profile.enabled and profile.is_complete()
        status = profile.validation_status
        if usable and status != "LIVE_VERIFIED" and r is not None:
            status = "PROVIDER_VERIFIED" if r["ok"] else "PROVIDER_MISMATCH"
        infos.append(LanguageInfo(
            language_code=profile.language_code, display_name=profile.display_name, native_name=profile.native_name,
            enabled=profile.enabled, selectable=usable and check.ok is not False, validation_status=status,
            stt_model=profile.stt_model, tts_model=profile.tts_model, provider_check=check))
    return LanguagesResponse(default_language=language_profiles.DEFAULT_LANGUAGE, languages=infos)

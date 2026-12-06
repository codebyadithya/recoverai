"""Read-only HeyKoala language-capability diagnostic (B7).

Queries HeyKoala's provider-discovery endpoints (a handful of GETs) with the API key from backend/.env and
prints ONLY non-secret information: which Sarvam STT/TTS models exist, which languages they list, whether the
configured voice is a real voice for the configured model and language, and what a verified upgrade would
look like. It never prints the API key, never changes configuration and places no calls.

Run from the backend directory:
    python scripts/diagnose_heykoala_languages.py
Exit code: 0 = effective configuration valid for every ENABLED language, 1 = a problem, 2 = cannot run.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import Settings  # noqa: E402
from app.services import heykoala_client, language_profiles, language_readiness_service as readiness  # noqa: E402

LABEL = "HEYKOALA_LANGUAGE_DIAGNOSTIC"


def main() -> int:
    settings = Settings()
    if settings.heykoala_api_key is None:
        print(f"[{LABEL}] BLOCKED: HEYKOALA_API_KEY is not configured in backend/.env. No request was made.")
        return 2
    models = {p.tts_model for p in language_profiles.all_profiles(settings)} | set(readiness.MODEL_PREFERENCE["tts"])
    try:
        discovery = heykoala_client.discover_provider(settings, tts_models=sorted(models))
    except heykoala_client.DiscoveryError as err:
        print(f"[{LABEL}] FAILED: provider discovery error {err.code} (no secrets shown)")
        return 2

    print(f"[{LABEL}] Sarvam STT models offered by HeyKoala:")
    for model, langs in discovery["stt_models"].items():
        want = [c for c in language_profiles.LANGUAGE_CODES if c in langs]
        print(f"   {model}: supports {', '.join(want) or 'none of en-IN/kn-IN/hi-IN'}")
    print(f"[{LABEL}] Sarvam TTS models offered by HeyKoala:")
    for model, langs in discovery["tts_models"].items():
        want = [c for c in language_profiles.LANGUAGE_CODES if c in langs]
        n = len(discovery["voices"].get(model, [])) if model in discovery["voices"] else "n/a"
        print(f"   {model}: supports {', '.join(want) or 'none of en-IN/kn-IN/hi-IN'}; voices catalogued: {n}")

    print(f"[{LABEL}] EFFECTIVE configuration (what the app would send to HeyKoala today):")
    worst = 0
    for p in language_profiles.all_profiles(settings):
        problems = readiness.evaluate(p, discovery)
        state = "ENABLED" if p.enabled else "disabled"
        verdict = "OK" if not problems else "PROBLEM"
        print(f"   {p.language_code} ({p.display_name}, {state}): STT {p.stt_model}/{p.stt_language}, "
              f"TTS {p.tts_model}/{p.tts_language}, speaker '{p.tts_speaker}' -> {verdict}")
        for prob in problems:
            print(f"        - {prob}")
        if problems and p.enabled:
            worst = 1

    rec = readiness.recommend(settings, discovery)
    print(f"[{LABEL}] RECOMMENDED (newest models the provider lists for all three languages):")
    print(f"   STT model: {rec['stt_model']}   TTS model: {rec['tts_model']}")
    for code, voices in rec["speaker_candidates"].items():
        print(f"   {code} voice candidates (catalogue order, conversational styles first): {', '.join(voices) or 'none'}")
    if rec["stt_model"] and rec["tts_model"] and all(rec["speaker_candidates"].get(c) for c in language_profiles.LANGUAGE_CODES):
        trial = settings.model_copy(update={
            "heykoala_stt_model": rec["stt_model"], "heykoala_tts_model": rec["tts_model"],
            "heykoala_tts_speaker_en_in": rec["speaker_candidates"]["en-IN"][0],
            "heykoala_tts_speaker_kn_in": rec["speaker_candidates"]["kn-IN"][0],
            "heykoala_tts_speaker_hi_in": rec["speaker_candidates"]["hi-IN"][0]})
        bad = [(p.language_code, x) for p in language_profiles.all_profiles(trial) for x in readiness.evaluate(p, discovery)]
        print(f"[{LABEL}] The recommended set validates against the catalogue: {'YES' if not bad else 'NO ' + str(bad)}")
        print(f"[{LABEL}] To adopt them, set in backend/.env (voices are suggestions: audition them before use):")
        print(f"   HEYKOALA_STT_MODEL={rec['stt_model']}")
        print(f"   HEYKOALA_TTS_MODEL={rec['tts_model']}")
        for code, voices in rec["speaker_candidates"].items():
            print(f"   HEYKOALA_TTS_SPEAKER_{code.replace('-', '_').upper()}={voices[0]}")
    else:
        print(f"[{LABEL}] No complete newer configuration is available; keep the current models.")
    print(f"[{LABEL}] This verifies provider CAPABILITY only. It does not prove speech quality: a human must "
          "complete the live conversation checklist in docs/MULTILINGUAL_VOICE.md.")
    return worst


if __name__ == "__main__":
    sys.exit(main())

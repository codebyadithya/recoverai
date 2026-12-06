"""Language profiles, readiness evaluation and provider discovery (offline: pure functions + mocked HTTP)."""
import httpx
import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.core.exceptions import AppError
from app.services import heykoala_client, language_profiles as lp, language_readiness_service as rd

KN_VOICE, EN_VOICE, HI_VOICE = "chaitra_kn_conversation", "ishita_en_customer", "aarti_hi_customer"


def settings(**over) -> Settings:
    return Settings(_env_file=None, **over)


# ------------------------------------------------------------------ profiles
@pytest.mark.parametrize("code", ["en-IN", "kn-IN", "hi-IN"])
def test_provider_contract_shape_per_language(code):
    p = lp.build_profile(settings(heykoala_enabled_languages="en-IN,kn-IN,hi-IN"), code)
    assert p.stt_config() == {"provider": "sarvam", "config": {"model": "saaras:v3", "language": code}}
    assert p.tts_config() == {"provider": "sarvam", "config": {
        "model": "bulbul:v3", "target_language_code": code, "speaker": "shubh"}}  # HeyKoala field names, not Sarvam REST
    assert p.is_complete() and p.enabled and p.validation_status == "CONFIGURED"


def test_names_and_scripts():
    s = settings(heykoala_enabled_languages="en-IN,kn-IN,hi-IN")
    names = {c: (lp.build_profile(s, c).display_name, lp.build_profile(s, c).native_name) for c in lp.LANGUAGE_CODES}
    assert names == {"en-IN": ("English", "English"), "kn-IN": ("Kannada", "ಕನ್ನಡ"), "hi-IN": ("Hindi", "हिन्दी")}


def test_models_and_speakers_follow_settings_per_language():
    s = settings(heykoala_stt_model="saaras:v4", heykoala_tts_model="bulbul:v4-flash", heykoala_tts_speaker="shared",
                 heykoala_tts_speaker_kn_in=KN_VOICE, heykoala_tts_speaker_en_in=EN_VOICE,
                 heykoala_enabled_languages="en-IN,kn-IN,hi-IN")
    assert lp.build_profile(s, "kn-IN").tts_speaker == KN_VOICE
    assert lp.build_profile(s, "en-IN").tts_speaker == EN_VOICE
    assert lp.build_profile(s, "hi-IN").tts_speaker == "shared"  # falls back to the shared speaker
    assert lp.build_profile(s, "kn-IN").stt_config()["config"] == {"model": "saaras:v4", "language": "kn-IN"}
    assert lp.build_profile(s, "kn-IN").tts_config()["config"]["model"] == "bulbul:v4-flash"


def test_hindi_is_off_by_default_and_english_kannada_on():
    s = settings()
    assert s.heykoala_enabled_languages == ["en-IN", "kn-IN"]
    assert [lp.build_profile(s, c).enabled for c in lp.LANGUAGE_CODES] == [True, True, False]
    assert lp.build_profile(s, "hi-IN").validation_status == "DISABLED"


def test_unknown_language_is_an_error_never_a_silent_default():
    with pytest.raises(lp.LanguageError):
        lp.build_profile(settings(), "fr-FR")
    assert lp.resolve_for_callback(settings(), "fr-FR") is None
    assert lp.resolve_for_callback(settings(), "") is not None  # "" is falsy: same as legacy NULL
    assert lp.resolve_for_callback(settings(), None).language_code == "en-IN"  # pre-B7 rows were English


def test_callback_resolution_denies_disabled_or_incomplete():
    assert lp.resolve_for_callback(settings(), "hi-IN") is None  # disabled
    assert lp.resolve_for_callback(settings(heykoala_enabled_languages="kn-IN"), "en-IN") is None
    assert lp.resolve_for_callback(settings(heykoala_tts_speaker="x"), "kn-IN") is not None


def test_only_complete_profiles_can_be_selected():
    s = settings()
    s.heykoala_tts_speaker = ""  # an incomplete profile
    assert lp.build_profile(s, "kn-IN").validation_status == "INCOMPLETE"
    with pytest.raises(AppError) as e:
        lp.require_enabled(s, "kn-IN")
    assert e.value.code == "LANGUAGE_NOT_ENABLED" and lp.selectable_codes(s) == []


def test_require_enabled_error_codes():
    with pytest.raises(AppError) as e:
        lp.require_enabled(settings(), "hi-IN")
    assert (e.value.status_code, e.value.code) == (422, "LANGUAGE_NOT_ENABLED")
    assert e.value.details == {"enabled_languages": ["en-IN", "kn-IN"]}
    with pytest.raises(AppError) as e:
        lp.require_enabled(settings(), "xx-XX")
    assert e.value.code == "LANGUAGE_NOT_SUPPORTED"


def test_settings_reject_unknown_language_codes():
    with pytest.raises(Exception):
        settings(heykoala_enabled_languages="en-IN,ta-IN")
    assert settings(heykoala_enabled_languages=" en-IN , hi-IN ").heykoala_enabled_languages == ["en-IN", "hi-IN"]
    assert settings(heykoala_live_verified_languages="").heykoala_live_verified_languages == []


def test_language_instructions_preserve_business_rules():
    for code in lp.LANGUAGE_CODES:
        p = lp.build_profile(settings(heykoala_enabled_languages="en-IN,kn-IN,hi-IN"), code)
        assert "exactly as given" in p.language_instructions and "do not switch languages" in p.language_instructions
    assert "ಕನ್ನಡ" in lp.build_profile(settings(), "kn-IN").language_instructions
    assert "Devanagari" in lp.build_profile(settings(heykoala_enabled_languages="hi-IN"), "hi-IN").language_instructions


# ------------------------------------------------------------------ readiness evaluation (pure)
def discovery(**over):
    d = {
        "stt_models": {"saaras:v4": ["en-IN", "kn-IN", "hi-IN"], "saaras:v3": ["en-IN", "kn-IN", "hi-IN"],
                       "saaras:v2.5": ["en-IN"]},
        "tts_models": {"bulbul:v4-flash": ["en-IN", "kn-IN", "hi-IN"], "bulbul:v3": ["en-IN", "kn-IN", "hi-IN"]},
        "voices": {"bulbul:v4-flash": [EN_VOICE, KN_VOICE, HI_VOICE, "ishita_enhi_customer", "neha_en_customer",
                                       "chetan_kn_conversation", "ritu_hi_customer"],
                   "bulbul:v3": ["shubh", "aditya", "ritu"]},
    }
    d.update(over)
    return d


def profile(**over):
    base = dict(heykoala_stt_model="saaras:v4", heykoala_tts_model="bulbul:v4-flash",
                heykoala_tts_speaker_en_in=EN_VOICE, heykoala_tts_speaker_kn_in=KN_VOICE,
                heykoala_tts_speaker_hi_in=HI_VOICE, heykoala_enabled_languages="en-IN,kn-IN,hi-IN")
    base.update(over)
    return base


def test_valid_effective_configuration_has_no_problems():
    s = settings(**profile())
    for code in lp.LANGUAGE_CODES:
        assert rd.evaluate(lp.build_profile(s, code), discovery()) == [], code
    assert rd.evaluate(lp.build_profile(settings(), "kn-IN"), discovery()) == []  # defaults: v3 + shubh


@pytest.mark.parametrize("over,code,problem", [
    (dict(heykoala_stt_model="saaras:v9"), "kn-IN", "STT_MODEL_UNAVAILABLE"),
    (dict(heykoala_tts_model="bulbul:v9"), "kn-IN", "TTS_MODEL_UNAVAILABLE"),
    (dict(heykoala_stt_model="saaras:v2.5"), "kn-IN", "STT_LANGUAGE_UNSUPPORTED"),
    (dict(heykoala_tts_speaker_kn_in="shubh"), "kn-IN", "TTS_VOICE_NOT_IN_CATALOGUE"),  # v3 voice, v4 model
    (dict(heykoala_tts_speaker_kn_in="nobody_kn_conversation"), "kn-IN", "TTS_VOICE_NOT_IN_CATALOGUE"),
    (dict(heykoala_tts_speaker_kn_in=EN_VOICE), "kn-IN", "TTS_VOICE_LANGUAGE_MISMATCH"),  # English voice for Kannada
    (dict(heykoala_tts_speaker_hi_in=KN_VOICE), "hi-IN", "TTS_VOICE_LANGUAGE_MISMATCH"),
    (dict(heykoala_stt_provider="deepgram"), "kn-IN", "PROVIDER_NOT_SARVAM"),
])
def test_invalid_configurations_are_rejected(over, code, problem):
    problems = rd.evaluate(lp.build_profile(settings(**profile(**over)), code), discovery())
    assert any(x.startswith(problem) for x in problems), problems


def test_the_old_default_speaker_breaks_when_models_are_upgraded_alone():
    """Real finding: 'shubh' is a bulbul:v3 voice and is not in the bulbul:v4-flash catalogue."""
    s = settings(heykoala_stt_model="saaras:v4", heykoala_tts_model="bulbul:v4-flash")
    problems = rd.evaluate(lp.build_profile(s, "en-IN"), discovery())
    assert problems and problems[0].startswith("TTS_VOICE_NOT_IN_CATALOGUE")


def test_bilingual_voice_is_accepted_for_both_of_its_languages_only():
    s = settings(**profile(heykoala_tts_speaker_en_in="ishita_enhi_customer", heykoala_tts_speaker_hi_in="ishita_enhi_customer",
                           heykoala_tts_speaker_kn_in="ishita_enhi_customer"))
    assert rd.evaluate(lp.build_profile(s, "en-IN"), discovery()) == []
    assert rd.evaluate(lp.build_profile(s, "hi-IN"), discovery()) == []
    assert rd.evaluate(lp.build_profile(s, "kn-IN"), discovery())[0].startswith("TTS_VOICE_LANGUAGE_MISMATCH")


def test_voice_language_tag_parsing():
    assert rd.voice_language_tag("chaitra_kn_conversation") == "kn"
    assert rd.voice_language_tag("ishita_enhi_customer") == "enhi"
    assert rd.voice_language_tag("shubh") is None and rd.voice_language_tag("") is None
    assert rd.voice_language_tag("name_zz_style") is None


def test_recommendation_prefers_v4_and_falls_back_only_to_a_listed_v3():
    s = settings()
    rec = rd.recommend(s, discovery())
    assert (rec["stt_model"], rec["tts_model"]) == ("saaras:v4", "bulbul:v4-flash")
    assert rec["speaker_candidates"]["kn-IN"][0] == KN_VOICE
    assert all(not v.startswith("ishita_enhi") for v in rec["speaker_candidates"]["en-IN"][:1])  # exact match first
    no_v4 = discovery(stt_models={"saaras:v3": ["en-IN", "kn-IN", "hi-IN"]},
                      tts_models={"bulbul:v3": ["en-IN", "kn-IN", "hi-IN"]})
    rec = rd.recommend(s, no_v4)
    assert (rec["stt_model"], rec["tts_model"]) == ("saaras:v3", "bulbul:v3")
    partial = discovery(stt_models={"saaras:v4": ["en-IN"], "saaras:v3": ["en-IN"]}, tts_models={})
    rec = rd.recommend(s, partial)
    assert rec["stt_model"] is None and rec["tts_model"] is None  # never invents a model


# ------------------------------------------------------------------ discovery client (mocked HTTP)
LIVE_SHAPE = {
    ("stt",): {"type": "stt", "provider": "sarvam", "config_fields": {}, "models": [
        {"id": "saaras:v4", "label": "Saaras v4", "languages": [{"code": "kn-IN", "label": "Kannada (India)"},
                                                              {"code": "en-IN", "label": "English (India)"}]}]},
    ("tts",): {"type": "tts", "provider": "sarvam", "models": [
        {"id": "bulbul:v4-flash", "label": "x", "languages": [{"code": "kn-IN", "label": "k"}]}]},
}


def transport(status=200, bad_json=False, stt=None, voices=None, seen=None, tts=None):
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        if status != 200:
            return httpx.Response(status, text="PROVIDER-RAW " + request.headers.get("x-api-key", ""))
        if bad_json:
            return httpx.Response(200, text="<html>")
        if request.url.path == "/providers":
            kind = request.url.params["type"]
            override = stt if kind == "stt" else tts
            return httpx.Response(200, json=override if override else LIVE_SHAPE[(kind,)])
        if request.url.path == "/providers/tts/sarvam/voices":
            return httpx.Response(200, json=voices or {"type": "tts", "provider": "sarvam", "model": "x", "total": 1,
                                                       "voices": [{"id": KN_VOICE, "label": "Chaitra (Kannada, conversation)"}]})
        return httpx.Response(404)
    return httpx.MockTransport(handler)


def api_settings():
    return settings(heykoala_api_key=SecretStr("test-key-NOT-REAL-9999"))


def test_discovery_parses_the_live_response_shape_and_sends_the_key():
    seen = []
    d = heykoala_client.discover_provider(api_settings(), tts_models=["bulbul:v4-flash"], transport=transport(seen=seen))
    assert d["stt_models"] == {"saaras:v4": ["kn-IN", "en-IN"]}  # {"code": ...} objects, as returned live
    assert d["tts_models"] == {"bulbul:v4-flash": ["kn-IN"]} and d["voices"] == {"bulbul:v4-flash": [KN_VOICE]}
    assert all(r.headers["x-api-key"] == "test-key-NOT-REAL-9999" and r.method == "GET" for r in seen)
    assert {r.url.path for r in seen} == {"/providers", "/providers/tts/sarvam/voices"}


def test_discovery_tolerates_plain_string_languages():
    stt = {"type": "stt", "provider": "sarvam", "models": [{"id": "saaras:v4", "languages": ["kn-IN", "hi-IN"]}]}
    d = heykoala_client.discover_provider(api_settings(), tts_models=[], transport=transport(stt=stt))
    assert d["stt_models"] == {"saaras:v4": ["kn-IN", "hi-IN"]}


@pytest.mark.parametrize("status,code", [(401, "HEYKOALA_AUTHENTICATION_FAILED"), (403, "HEYKOALA_AUTHENTICATION_FAILED"),
                                         (500, "HEYKOALA_DISCOVERY_FAILED"), (404, "HEYKOALA_DISCOVERY_FAILED")])
def test_discovery_failures_are_safe(status, code):
    with pytest.raises(heykoala_client.DiscoveryError) as e:
        heykoala_client.discover_provider(api_settings(), transport=transport(status=status))
    assert e.value.code == code and "test-key" not in str(e.value) and "PROVIDER-RAW" not in str(e.value)


def test_discovery_invalid_json_and_timeout():
    with pytest.raises(heykoala_client.DiscoveryError) as e:
        heykoala_client.discover_provider(api_settings(), transport=transport(bad_json=True))
    assert e.value.code == "HEYKOALA_INVALID_RESPONSE"

    def slow(request):
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(heykoala_client.DiscoveryError) as e:
        heykoala_client.discover_provider(api_settings(), transport=httpx.MockTransport(slow))
    assert e.value.code == "HEYKOALA_TIMEOUT"
    with pytest.raises(heykoala_client.DiscoveryError):
        heykoala_client.discover_provider(api_settings(), tts_models=["x"], transport=transport(
            voices={"voices": "not-a-list"}))


# ------------------------------------------------------------------ cache semantics
def test_failed_recheck_keeps_the_last_known_result_and_says_so():
    s = settings(**profile(heykoala_enabled_languages="en-IN,kn-IN"), heykoala_api_key=SecretStr("k" * 20))
    cache: dict = {}
    three = [{"code": c} for c in ("en-IN", "kn-IN", "hi-IN")]
    t_ok = transport(stt={"models": [{"id": "saaras:v4", "languages": three}]},
                     tts={"models": [{"id": "bulbul:v4-flash", "languages": three}]},
                     voices={"voices": [{"id": EN_VOICE}, {"id": KN_VOICE}, {"id": HI_VOICE}]})
    rd.verify_with_provider(s, cache, t_ok)
    assert cache["results"]["kn-IN"]["ok"] is True and cache["last_error"] is None
    first_results = dict(cache["results"])
    rd.verify_with_provider(s, cache, transport(status=500))
    assert cache["results"] == first_results and cache["last_error"] == "HEYKOALA_DISCOVERY_FAILED"
    info = {i.language_code: i for i in rd.build_response(s, cache).languages}
    assert info["kn-IN"].validation_status == "PROVIDER_VERIFIED" and info["kn-IN"].provider_check.last_error


def test_build_response_without_any_check_is_honest():
    resp = rd.build_response(settings(), None)
    by = {i.language_code: i for i in resp.languages}
    assert resp.default_language == "en-IN"
    assert by["kn-IN"].validation_status == "CONFIGURED" and by["kn-IN"].provider_check.ok is None
    assert by["kn-IN"].selectable and by["en-IN"].selectable and not by["hi-IN"].selectable
    assert by["hi-IN"].validation_status == "DISABLED"


def test_provider_mismatch_makes_a_language_unselectable_and_live_label_is_explicit():
    s = settings(heykoala_live_verified_languages="en-IN")
    cache = {"checked_at": None, "last_error": None, "results": {
        "en-IN": {"ok": True, "problems": []}, "kn-IN": {"ok": False, "problems": ["TTS_VOICE_NOT_IN_CATALOGUE: x"]}}}
    by = {i.language_code: i for i in rd.build_response(s, cache).languages}
    assert by["kn-IN"].validation_status == "PROVIDER_MISMATCH" and not by["kn-IN"].selectable
    assert by["kn-IN"].provider_check.problems == ["TTS_VOICE_NOT_IN_CATALOGUE: x"]
    assert by["en-IN"].validation_status == "LIVE_VERIFIED" and by["en-IN"].selectable

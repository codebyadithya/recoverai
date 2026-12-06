"""B8 voice reliability: noise cancellation + VAD configuration, confirmation/uncertainty instructions, and the
backend's evidence safeguards. All providers are mocked.

NOTE ON WHAT THESE PROVE: tests of prompt text prove the instructions are present and consistent across
channels/languages. They cannot prove that a live model obeys them or that audio is cleaner; that needs the
manual matrix in docs/VOICE_RELIABILITY_TEST.md."""
import json

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.core.config import Settings
from app.core.voice_reliability import (
    LEVEL_PROVIDERS, NOISE_PROVIDERS, REFERENCE_VAD, VAD_PROFILES, VadConfig, noise_cancellation_fields, resolve_vad,
    vad_config,
)
from app.database.models import Invoice, ResolutionTask
from app.schemas.analysis import ModelAnalysisResult
from app.services import analysis_validation as v, heykoala_client as hk
from tests.conftest import (
    AGENT_SECRET, OUT_DEST, analyze, create_voice_session, dispatch, make_ended_session, valid_result,
)

SPEC_VAD = {  # the HeyKoala guide values used before B8
    "min_silence_duration": 0.55, "activation_threshold": 0.5, "min_speech_duration": 0.05,
    "prefix_padding_duration": 0.5, "min_endpointing_delay": 0.3, "max_endpointing_delay": 1.5,
    "min_interruption_duration": 0.5, "min_interruption_words": 0, "resume_false_interruption": True,
    "false_interruption_timeout": 0.9}


def S(**over) -> Settings:
    return Settings(_env_file=None, **over)


# ------------------------------------------------------------------ noise cancellation
def test_baseline_noise_configuration_is_preserved():
    assert noise_cancellation_fields(S()) == {
        "noise_cancellation": True, "noise_cancellation_provider": "krisp_viva", "noise_cancellation_level": 75}


@pytest.mark.parametrize("provider,has_level", [("krisp", False), ("krisp_viva", True), ("hush", True)])
def test_supported_providers_and_when_a_level_is_sent(provider, has_level):
    f = noise_cancellation_fields(S(heykoala_noise_cancellation_provider=provider, heykoala_noise_cancellation_level=40))
    assert f["noise_cancellation_provider"] == provider and f["noise_cancellation"] is True
    assert ("noise_cancellation_level" in f) is has_level  # plain krisp ignores the level, so it is not sent
    assert provider in NOISE_PROVIDERS and (provider in LEVEL_PROVIDERS) is has_level


@pytest.mark.parametrize("bad", ["deepgram", "KRISP", "krisp-viva", "none", "krisp_viva "])
def test_unsupported_provider_is_rejected_not_substituted(bad):
    with pytest.raises(ValidationError):
        S(heykoala_noise_cancellation_provider=bad)


@pytest.mark.parametrize("level,ok", [(0, True), (100, True), (75.5, True), (-0.1, False), (100.1, False), (1000, False)])
def test_level_bounds(level, ok):
    if ok:
        assert S(heykoala_noise_cancellation_level=level).heykoala_noise_cancellation_level == level
    else:
        with pytest.raises(ValidationError):
            S(heykoala_noise_cancellation_level=level)


def test_blank_provider_and_level_are_null_safe_and_never_substituted():
    s = S(heykoala_noise_cancellation_provider="", heykoala_noise_cancellation_level="")
    assert s.heykoala_noise_cancellation_provider is None and s.heykoala_noise_cancellation_level is None
    assert noise_cancellation_fields(s) == {"noise_cancellation": True}  # HeyKoala applies its own default; nothing invented
    assert noise_cancellation_fields(S(heykoala_noise_cancellation_level=None)).get("noise_cancellation_level") is None


def test_disabled_noise_cancellation_sends_only_the_flag():
    assert noise_cancellation_fields(S(heykoala_noise_cancellation=False)) == {"noise_cancellation": False}


@pytest.mark.parametrize("over", [{}, {"heykoala_noise_cancellation_provider": "krisp"},
                                  {"heykoala_noise_cancellation_provider": "hush", "heykoala_noise_cancellation_level": 30},
                                  {"heykoala_noise_cancellation": False}, {"heykoala_noise_cancellation_provider": ""}])
def test_browser_and_outbound_requests_use_the_same_noise_policy(over):
    s = S(**over)
    web = hk.build_request_body(s, participant_name="n", participant_identity="i", webhook_url="https://x/y", metadata={})
    call = hk.build_phone_call_body(s, destination="+919000000001", webhook_url="https://x/y")
    noise = lambda b: {k: v_ for k, v_ in b.items() if k.startswith("noise_cancellation")}  # noqa: E731
    assert noise(web) == noise(call) == noise_cancellation_fields(s)


def test_live_requests_on_both_channels_carry_identical_noise_fields(oclient, phone, voice_invoice):
    oclient.app.state.settings.heykoala_noise_cancellation_provider = "hush"
    oclient.app.state.settings.heykoala_noise_cancellation_level = 30
    create_voice_session(oclient, voice_invoice.id)
    dispatch(oclient, voice_invoice.id)
    web = json.loads([r for r in phone.requests if r.url.path == "/webCall"][0].content)
    call = phone.last_body()
    pick = lambda b: {k: b[k] for k in b if k.startswith("noise_cancellation")}  # noqa: E731
    assert pick(web) == pick(call) == {"noise_cancellation": True, "noise_cancellation_provider": "hush",
                                       "noise_cancellation_level": 30}
    assert set(call) == {"phone_numbers", "from_number", "sip_trunk_id", "webhook_url", "recording_disclosure",
                         "noise_cancellation", "noise_cancellation_provider", "noise_cancellation_level"}  # B6 contract intact


# ------------------------------------------------------------------ VAD
def test_reference_vad_equals_the_pre_b8_values_and_default_settings():
    assert REFERENCE_VAD.model_dump() == SPEC_VAD == vad_config(S())
    assert set(SPEC_VAD) == set(VadConfig.model_fields)  # exactly the ten documented fields, nothing invented


@pytest.mark.parametrize("field,bad", [
    ("min_silence_duration", 0), ("min_silence_duration", 6), ("activation_threshold", 0), ("activation_threshold", 1),
    ("activation_threshold", 1.5), ("activation_threshold", -0.2), ("min_speech_duration", -0.01), ("min_speech_duration", 3),
    ("prefix_padding_duration", -1), ("prefix_padding_duration", 3), ("min_endpointing_delay", -0.1),
    ("max_endpointing_delay", 11), ("min_interruption_duration", -1), ("min_interruption_duration", 6),
    ("min_interruption_words", -1), ("min_interruption_words", 11), ("min_interruption_words", 1.5),
    ("false_interruption_timeout", -1), ("false_interruption_timeout", 11),
    ("resume_false_interruption", "yes"), ("min_silence_duration", "0.5"), ("activation_threshold", True),
])
def test_out_of_range_or_wrongly_typed_vad_values_are_rejected(field, bad):
    with pytest.raises(ValidationError):
        resolve_vad("reference", {field: bad})
    with pytest.raises(ValidationError):  # the same check guards the settings, so the app cannot start with it
        S(heykoala_vad_overrides={field: bad})


@pytest.mark.parametrize("field,good", [
    ("min_silence_duration", 0.05), ("min_silence_duration", 5), ("activation_threshold", 0.01), ("activation_threshold", 0.99),
    ("min_speech_duration", 0), ("min_speech_duration", 0.05), ("min_interruption_words", 10), ("resume_false_interruption", False),
    ("max_endpointing_delay", 10), ("false_interruption_timeout", 0),
])
def test_boundary_vad_values_are_accepted(field, good):
    assert resolve_vad("reference", {field: good}).model_dump()[field] == good


def test_unknown_keys_and_inconsistent_delays_are_rejected():
    with pytest.raises(ValidationError):
        resolve_vad("reference", {"vad_sensitivity": 3})  # no invented options
    with pytest.raises(ValidationError):
        resolve_vad("reference", {"min_endpointing_delay": 2.0})  # > max (1.5)
    with pytest.raises(ValueError):
        resolve_vad("does_not_exist")
    with pytest.raises(ValidationError):
        S(heykoala_vad_profile="does_not_exist")


def test_short_replies_stay_representable_under_every_profile():
    for name in VAD_PROFILES:
        cfg = resolve_vad(name)
        assert cfg.min_speech_duration <= 0.1 and cfg.min_silence_duration <= 1.0  # "yes"/"no" are not filtered out by design
    assert resolve_vad("reference", {"min_speech_duration": 0.0}).min_speech_duration == 0.0


def test_candidate_profiles_are_valid_distinct_serialisable_and_not_the_default():
    dumps = {}
    for name in VAD_PROFILES:
        d = resolve_vad(name).model_dump()
        dumps[name] = json.dumps(d, sort_keys=True)
        assert set(d) == set(SPEC_VAD)
    assert len(set(dumps.values())) == len(VAD_PROFILES)  # each candidate really differs
    assert S().heykoala_vad_profile == "reference"  # nothing untested is the default
    assert resolve_vad("short_reply_sensitive").activation_threshold < REFERENCE_VAD.activation_threshold
    assert resolve_vad("noise_resistant").activation_threshold > REFERENCE_VAD.activation_threshold


def test_overrides_merge_over_a_profile_and_parse_from_the_environment(monkeypatch):
    assert resolve_vad("noise_resistant", {"activation_threshold": 0.55}).activation_threshold == 0.55
    monkeypatch.setenv("HEYKOALA_VAD_PROFILE", "patient_turn_taking")
    monkeypatch.setenv("HEYKOALA_VAD_OVERRIDES", '{"min_speech_duration": 0.08}')
    s = Settings(_env_file=None)
    cfg = vad_config(s)
    assert cfg["min_silence_duration"] == 0.8 and cfg["min_speech_duration"] == 0.08
    monkeypatch.setenv("HEYKOALA_VAD_OVERRIDES", '{"activation_threshold": 7}')
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_browser_and_outbound_callbacks_serve_the_same_configured_profile(oclient, voice_invoice):
    st = oclient.app.state.settings
    sess = create_voice_session(oclient, voice_invoice.id, language_code="kn-IN").json()
    out = dispatch(oclient, voice_invoice.id, language_code="kn-IN").json()

    def configs():
        b = oclient.post(f"/api/voice/agent-config/{AGENT_SECRET}", json={
            "room_name": sess["room_name"], "metadata": {"session_id": sess["session_id"]}}).json()
        o = oclient.post(f"/api/outbound/agent-config/{AGENT_SECRET}/{out['outbound_call_id']}", json={
            "room_name": out["room_name"], "phone_number": OUT_DEST, "metadata": {}}).json()
        return b, o

    b, o = configs()
    assert b["vad_config"] == o["vad_config"] == SPEC_VAD  # reference preserved on both channels
    assert b["stt_config"] == o["stt_config"] and b["tts_config"] == o["tts_config"]  # same B7 language profile
    st.heykoala_vad_profile = "noise_resistant"
    b, o = configs()
    assert b["vad_config"] == o["vad_config"] == resolve_vad("noise_resistant").model_dump()
    assert set(b) == set(o)  # identical field set on both channels


# ------------------------------------------------------------------ confirmation / uncertainty instructions
def prompts(oclient, voice_invoice, lang="en-IN"):
    sess = create_voice_session(oclient, voice_invoice.id, language_code=lang).json()
    b = oclient.post(f"/api/voice/agent-config/{AGENT_SECRET}", json={
        "room_name": sess["room_name"], "metadata": {"session_id": sess["session_id"]}}).json()["system_prompt"]
    out = dispatch(oclient, voice_invoice.id, language_code=lang).json()
    o = oclient.post(f"/api/outbound/agent-config/{AGENT_SECRET}/{out['outbound_call_id']}", json={
        "room_name": out["room_name"], "phone_number": OUT_DEST, "metadata": {}}).json()["system_prompt"]
    return b, o


@pytest.mark.parametrize("lang", ["en-IN", "kn-IN"])
def test_both_channels_carry_the_full_confirmation_and_uncertainty_protocol(oclient, voice_invoice, lang):
    for prompt in prompts(oclient, voice_invoice, lang):
        for needle in (
            "hearing a voice, transcribing the words, interpreting their meaning, and the participant confirming",
            "do not guess", "ask them to repeat", "If two meanings are possible, do not choose one",
            "do not attribute it to them",  # competing voices
            "goods not received", "damaged goods or a quantity mismatch", "payment already made", "a payment date promised",
            "a purchase order missing", "a goods receipt note pending",
            "in the conversation language", "invoice number exactly as given",
            "Only a clear yes in the participant's own words confirms it",
            "is NOT a confirmation", "Ask at most twice", "note it as unconfirmed",
            "do not pick one version", "Never infer a reason for non-payment",
            "A confirmation is not an approval, not a payment and not a decision",
            "never say or imply that the invoice is paid",
        ):
            assert needle in prompt, (lang, needle)
        assert "{{" not in prompt


def test_confirmation_never_unlocks_a_financial_action_in_the_instructions(oclient, voice_invoice):
    for prompt in prompts(oclient, voice_invoice):
        assert "a discount, extension or refund is agreed" in prompt
        for rule in ("approve discounts", "payment extensions", "verify payments", "OTPs"):
            assert rule in prompt  # the original safety boundaries are still there


def test_example_wording_is_labelled_english_so_it_is_not_a_mistranslation(oclient, voice_invoice):
    b, _ = prompts(oclient, voice_invoice, "kn-IN")
    assert 'in English: "Just to confirm' in b and "ಕನ್ನಡ" in b  # Kannada is written by the model, not hardcoded here


# ------------------------------------------------------------------ B4: evidence safeguards
ENTRIES = [
    {"transcript_entry_id": "e1", "speaker": "agent", "text": "Just to confirm, you are saying the goods have not arrived. Is that correct?"},
    {"transcript_entry_id": "e2", "speaker": "user", "text": "Yes, that is correct."},
]


def parsed(evidence):
    data = valid_result([{"transcript_entry_id": "e2", "speaker": "user"}])
    data["evidence"] = evidence
    return ModelAnalysisResult.model_validate_json(json.dumps(data))


def ev(entry, quote):
    return {"transcript_entry_id": entry["transcript_entry_id"], "speaker": entry["speaker"], "exact_quote": quote}


def test_agent_only_evidence_cannot_support_a_blocker():
    r, notes = v.downgrade_if_unsupported(parsed([ev(ENTRIES[0], "you are saying the goods have not arrived")]))
    assert r.detected_blocker.value == "UNDETERMINED" and r.human_review_required and r.confidence_score <= 0.4
    assert notes and "assistant's own lines" in notes[0]
    assert any("participant" in m for m in r.missing_information)


def test_participant_evidence_or_a_confirmed_interpretation_is_accepted():
    only_user = parsed([ev(ENTRIES[1], "Yes, that is correct")])
    both = parsed([ev(ENTRIES[0], "the goods have not arrived"), ev(ENTRIES[1], "Yes, that is correct")])
    for r in (only_user, both):
        v.validate_analysis_evidence(r, ENTRIES)
        same, notes = v.downgrade_if_unsupported(r)
        assert same is r and notes == []  # the participant's own words are present


def test_an_invented_participant_quote_is_still_rejected():
    with pytest.raises(v.AnalysisValidationError):
        v.validate_analysis_evidence(parsed([ev(ENTRIES[1], "No, we received everything")]), ENTRIES)


def agent_only_build(e):
    return valid_result(e, evidence=[{"transcript_entry_id": e[0]["transcript_entry_id"], "speaker": "agent",
                                      "exact_quote": e[0]["text"].split(".")[0]}],
                        confidence_score=0.95, human_review_required=False, human_review_reason=None)


def test_analysis_downgrades_an_interpretation_the_customer_never_confirmed(oclient, odb, fake_model, voice_invoice):
    sid = make_ended_session(oclient, voice_invoice.id, lines=[
        ("agent", "Just to confirm, you are saying the goods have not been delivered. Is that correct?"),
        ("user", "Sorry... ... hello?")])
    fake_model.build = agent_only_build
    r = analyze(oclient, sid)
    res = r.json()["result"]
    assert r.status_code == 201 and res["detected_blocker"] == "UNDETERMINED" and res["conversation_outcome"] == "UNCLEAR"
    assert res["human_review_required"] is True and "evidence_incomplete" in res["human_review_triggers"]
    assert any("assistant's own lines" in n for n in res["validation_notes"])
    odb.expire_all()
    assert odb.scalars(select(ResolutionTask)).all() == []  # nothing is created from an unconfirmed interpretation


def test_a_customer_confirmation_does_not_change_the_ledger_or_bypass_human_approval(oclient, odb, fake_model, voice_invoice):
    sid = make_ended_session(oclient, voice_invoice.id, lines=[
        ("agent", "Just to confirm, you are saying you already paid this invoice. Is that correct?"),
        ("user", "Yes, we paid it last week.")])
    fake_model.build = lambda e: valid_result(
        e, detected_blocker="CLAIMED_ALREADY_PAID", conversation_outcome="CLAIMED_ALREADY_PAID",
        customer_reported_payment_status="CUSTOMER_CLAIMS_PAID", recommended_action_type="CHECK_PAYMENT_LEDGER",
        evidence=[{"transcript_entry_id": e[1]["transcript_entry_id"], "speaker": "user", "exact_quote": "Yes, we paid it last week"}],
        human_review_required=False, human_review_reason=None, confidence_score=0.95)
    a = analyze(oclient, sid).json()
    assert a["result"]["customer_reported_payment_status"] == "CUSTOMER_CLAIMS_PAID"
    assert a["result"]["recorded_invoice_payment_status"] == "PARTIALLY_PAID"  # a confirmation is not a payment
    assert a["result"]["human_review_required"] is True and a["result"]["model_human_review_required"] is False
    odb.expire_all()
    inv = odb.get(Invoice, voice_invoice.id)
    assert (inv.payment_status, inv.paid_amount_paise) == ("PARTIALLY_PAID", 2_500_000)
    assert odb.scalars(select(ResolutionTask)).all() == []


def test_kannada_confirmation_keeps_original_script_evidence(oclient, fake_model, voice_invoice):
    agent = "ಅಂದರೆ ಈ ಇನ್‌ವಾಯ್ಸ್‌ಗೆ ಸಂಬಂಧಿಸಿದ ಸರಕು ಇನ್ನೂ ತಲುಪಿಲ್ಲ ಎಂದು ನೀವು ಹೇಳುತ್ತಿದ್ದೀರಿ, ಸರಿಯೇ?"
    user = "ಹೌದು, ಸರಿ. ಸರಕು ಇನ್ನೂ ಬಂದಿಲ್ಲ."
    sid = make_ended_session(oclient, voice_invoice.id, language_code="kn-IN", lines=[("agent", agent), ("user", user)])
    quote = user.split(".")[0]
    fake_model.build = lambda e: valid_result(
        e, evidence=[{"transcript_entry_id": e[1]["transcript_entry_id"], "speaker": "user", "exact_quote": quote}],
        detected_blocker="QUANTITY_DISPUTE", conversation_outcome="INVOICE_DISPUTE", customer_reported_payment_status="NOT_PAID",
        recommended_action_type="VERIFY_DELIVERY_RECORD", confidence_score=0.9, human_review_required=False, human_review_reason=None)
    r = analyze(oclient, sid)
    res = r.json()["result"]
    assert r.status_code == 201 and res["evidence"][0]["exact_quote"] == quote  # Kannada original, not a translation
    assert res["detected_blocker"] == "QUANTITY_DISPUTE" and res["human_review_required"] is True  # disputes always reviewed


def test_a_contradiction_flagged_by_the_model_forces_review_and_cannot_be_waived(oclient, fake_model, voice_invoice):
    sid = make_ended_session(oclient, voice_invoice.id, lines=[
        ("agent", "Have you received the invoice?"), ("user", "Yes. Actually no, we never got it.")])
    fake_model.build = lambda e: valid_result(
        e, detected_blocker="APPROVAL_PENDING", conversation_outcome="APPROVAL_PENDING", customer_reported_payment_status="NOT_PAID",
        recommended_action_type="CHECK_APPROVAL_STATUS", confidence_score=0.9, human_review_required=True,
        human_review_reason="The participant contradicted themselves about receiving the invoice.",
        evidence=[{"transcript_entry_id": e[1]["transcript_entry_id"], "speaker": "user", "exact_quote": "Actually no, we never got it"}],
        missing_information=["Whether the invoice was received (the participant said both yes and no)."])
    res = analyze(oclient, sid).json()["result"]
    assert res["human_review_required"] is True and "model_requested_review" in res["human_review_triggers"]
    assert "contradicted" in res["human_review_reason"] and res["missing_information"]


def test_analysis_prompt_teaches_the_four_stages_and_speaker_attribution(oclient, fake_model, voice_invoice):
    sid = make_ended_session(oclient, voice_invoice.id)
    assert analyze(oclient, sid).status_code == 201
    system = fake_model.body()["messages"][0]["content"]
    for needle in ('"user" (the participant) or "agent"', "interpretation, NOT the participant's evidence",
                   "clearly agreed", "unconfirmed", "contradicts something they said earlier",
                   "not an approval, a payment or a decision", "describe both versions"):
        assert needle in system, needle

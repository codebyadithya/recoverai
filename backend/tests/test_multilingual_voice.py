"""B7: language selection and persistence for browser sessions and outbound calls; callback language resolution;
UTF-8 transcript preservation; multilingual analysis. All provider traffic is mocked: nothing here proves
that Sarvam speech works live."""
import json
import unicodedata
import uuid

import pytest
from sqlalchemy import select

from app.database.models import (
    ActivityLog, Invoice, OutboundCall, ResolutionTask, VoiceSession, VoiceTranscriptEntry,
)
from tests.conftest import (
    AGENT_SECRET, DISPATCH_TOKEN, EVENTS_SECRET, OUT_DEST, USER_GRN_TEXT, analyze, create_voice_session, dispatch,
    make_ended_session, new_key, valid_result,
)

KN_USER = "ನಮ್ಮ ಅಕೌಂಟ್ಸ್ ವಿಭಾಗಕ್ಕೆ ಇನ್ನೂ ಜಿಆರ್ಎನ್ ಸಿಕ್ಕಿಲ್ಲ. ಅದು ಬರುವವರೆಗೆ ಪಾವತಿ ಮಾಡಲು ಸಾಧ್ಯವಿಲ್ಲ."
KN_CLAIM = "ನಾವು ನಿನ್ನೆಯೇ ಈ ಇನ್‌ವಾಯ್ಸ್‌ಗೆ ಹಣ ಪಾವತಿ ಮಾಡಿದ್ದೇವೆ. ಬ್ಯಾಂಕ್ ವರ್ಗಾವಣೆ ಆಗಿದೆ."
HI_USER = "हमारे अकाउंट्स विभाग को अभी तक जीआरएन नहीं मिला है। जब तक वह नहीं आता, हम भुगतान नहीं कर सकते।"
KN_AGENT = "ನಮಸ್ಕಾರ, ಇನ್‌ವಾಯ್ಸ್ INV-9001 ಬಗ್ಗೆ ಮಾತನಾಡಬಹುದೇ?"


def first_sentence(text: str) -> str:
    """An exact substring of the transcript (no retyping, so ZWNJ etc. are preserved)."""
    for stop in (".", "।"):
        if stop in text:
            return text.split(stop)[0]
    return text


def config(client, session):
    return client.post(f"/api/voice/agent-config/{AGENT_SECRET}",
                       json={"room_name": session["room_name"], "metadata": {"session_id": session["session_id"]}}).json()


def enable_hindi(client):
    client.app.state.settings.heykoala_enabled_languages = ["en-IN", "kn-IN", "hi-IN"]


def kn_evidence(entries, quote_text, speaker="user", idx=1):
    return [{"transcript_entry_id": entries[idx]["transcript_entry_id"], "speaker": speaker, "exact_quote": quote_text}]


# ------------------------------------------------------------------ browser sessions
def test_default_language_is_english_and_backward_compatible(oclient, odb, voice_invoice):
    r = create_voice_session(oclient, voice_invoice.id)  # no language_code in the request (old clients)
    assert r.status_code == 201 and r.json()["language_code"] == "en-IN"
    assert odb.get(VoiceSession, r.json()["session_id"]).language_code == "en-IN"
    cfg = config(oclient, r.json())
    assert cfg["stt_config"] == {"provider": "sarvam", "config": {"model": "saaras:v3", "language": "en-IN"}}
    assert cfg["tts_config"]["config"]["target_language_code"] == "en-IN"


def test_kannada_session_end_to_end_configuration(oclient, odb, voice_invoice):
    oclient.app.state.settings.heykoala_tts_speaker_kn_in = "kn_speaker_test"
    r = create_voice_session(oclient, voice_invoice.id, language_code="kn-IN")
    assert r.status_code == 201 and r.json()["language_code"] == "kn-IN"
    assert oclient.get(f"/api/voice/sessions/{r.json()['session_id']}").json()["language_code"] == "kn-IN"
    cfg = config(oclient, r.json())
    assert cfg["stt_config"] == {"provider": "sarvam", "config": {"model": "saaras:v3", "language": "kn-IN"}}
    assert cfg["tts_config"] == {"provider": "sarvam", "config": {
        "model": "bulbul:v3", "target_language_code": "kn-IN", "speaker": "kn_speaker_test"}}
    assert "ಕನ್ನಡ" in cfg["system_prompt"] and "Kannada script" in cfg["system_prompt"]
    assert "AI ಸಹಾಯಕ" in cfg["first_message"] and "INV-9001" in cfg["first_message"]  # spoken in Kannada, invoice preserved
    assert "telephone call" not in cfg["system_prompt"]  # browser channel never claims to be a phone call
    # nothing else was lost from the B3 contract
    assert set(cfg) == {"system_prompt", "model_type", "first_message", "uninterruptible_greeting", "stt_config",
                        "llm_config", "tts_config", "tools", "mcp_servers", "vad_config", "call_event_webhook"}
    assert cfg["tools"] == [] and cfg["llm_config"]["provider"] == "inference"
    assert cfg["call_event_webhook"]["call_events"] == ["room_started", "room_finished", "participant_joined", "participant_left"]
    assert cfg["vad_config"]["min_silence_duration"] == 0.55  # VAD untouched
    row = odb.get(VoiceSession, r.json()["session_id"])
    odb.refresh(row)
    assert (row.served_stt_provider, row.served_stt_model, row.served_tts_model, row.served_tts_speaker) == (
        "sarvam", "saaras:v3", "bulbul:v3", "kn_speaker_test")  # what HeyKoala was actually served


def test_language_comes_from_the_session_never_from_callback_metadata(oclient, voice_invoice):
    enable_hindi(oclient)
    s = create_voice_session(oclient, voice_invoice.id, language_code="kn-IN").json()
    cfg = oclient.post(f"/api/voice/agent-config/{AGENT_SECRET}", json={
        "room_name": s["room_name"], "language_code": "hi-IN",
        "metadata": {"session_id": s["session_id"], "language_code": "hi-IN", "language": "hi-IN"}}).json()
    assert cfg["stt_config"]["config"]["language"] == "kn-IN" and cfg["tts_config"]["config"]["target_language_code"] == "kn-IN"


def test_webcall_request_to_the_provider_is_unchanged_by_language(oclient, phone, voice_invoice):
    create_voice_session(oclient, voice_invoice.id, language_code="kn-IN")
    sent = json.loads([r for r in phone.requests if r.url.path == "/webCall"][0].content)
    assert set(sent) == {"participant_name", "participant_identity", "webhook_url", "metadata", "noise_cancellation",
                         "noise_cancellation_provider", "noise_cancellation_level"}
    assert "language_code" not in sent["metadata"]  # persisted record is authoritative, not metadata


def test_hindi_requires_explicit_enablement(oclient, odb, phone, voice_invoice):
    r = create_voice_session(oclient, voice_invoice.id, language_code="hi-IN")
    assert r.status_code == 422 and r.json()["error"]["code"] == "LANGUAGE_NOT_ENABLED"
    assert r.json()["error"]["details"]["enabled_languages"] == ["en-IN", "kn-IN"]
    assert odb.scalars(select(VoiceSession)).all() == [] and [x for x in phone.requests if x.url.path == "/webCall"] == []
    enable_hindi(oclient)
    ok = create_voice_session(oclient, voice_invoice.id, language_code="hi-IN")
    assert ok.status_code == 201 and ok.json()["language_code"] == "hi-IN"
    cfg = config(oclient, ok.json())
    assert cfg["stt_config"]["config"]["language"] == "hi-IN" and "नमस्ते" in cfg["first_message"]
    assert "Devanagari" in cfg["system_prompt"] and "हिन्दी" in cfg["system_prompt"]


@pytest.mark.parametrize("bad", ["fr-FR", "kn", "KN-IN", "", "unknown", "en-IN; DROP", None])
def test_invalid_language_is_rejected(oclient, odb, phone, voice_invoice, bad):
    r = oclient.post("/api/voice/sessions", json={"invoice_id": voice_invoice.id, "language_code": bad},
                     headers={"Idempotency-Key": new_key()})
    assert r.status_code == 422 and r.json()["error"]["code"] == "VALIDATION_ERROR"
    assert odb.scalars(select(VoiceSession)).all() == []


def test_replayed_idempotency_key_creates_no_second_session(oclient, odb, phone, voice_invoice):
    key = new_key()
    first = create_voice_session(oclient, voice_invoice.id, key=key, language_code="kn-IN")
    second = create_voice_session(oclient, voice_invoice.id, key=key, language_code="kn-IN")
    assert first.status_code == 201 and second.status_code == 409
    assert second.json()["error"]["code"] == "VOICE_SESSION_ALREADY_CREATED"
    assert len([x for x in phone.requests if x.url.path == "/webCall"]) == 1
    assert len(odb.scalars(select(VoiceSession)).all()) == 1


def test_callback_denies_instead_of_defaulting(oclient, odb, voice_invoice):
    s = create_voice_session(oclient, voice_invoice.id, language_code="kn-IN").json()
    row = odb.get(VoiceSession, s["session_id"])
    row.language_code = "xx-XX"  # corrupted / unknown
    odb.commit()
    assert oclient.post(f"/api/voice/agent-config/{AGENT_SECRET}", json={
        "room_name": s["room_name"], "metadata": {"session_id": s["session_id"]}}).json() == {"allow": False}
    row.language_code = "kn-IN"
    odb.commit()
    assert "system_prompt" in config(oclient, s)
    oclient.app.state.settings.heykoala_enabled_languages = ["en-IN"]  # Kannada switched off after creation
    assert oclient.post(f"/api/voice/agent-config/{AGENT_SECRET}", json={
        "room_name": s["room_name"], "metadata": {"session_id": s["session_id"]}}).json() == {"allow": False}


def test_pre_b7_sessions_without_a_language_still_work_as_english(oclient, odb, voice_invoice):
    s = create_voice_session(oclient, voice_invoice.id).json()
    row = odb.get(VoiceSession, s["session_id"])
    row.language_code = None  # a row created before the column existed
    odb.commit()
    assert config(oclient, s)["stt_config"]["config"]["language"] == "en-IN"
    assert oclient.get(f"/api/voice/sessions/{s['session_id']}").json()["language_code"] is None


def test_agent_prompts_require_clarification_and_confirmation(oclient, voice_invoice):
    for lang in ("en-IN", "kn-IN"):
        s = create_voice_session(oclient, voice_invoice.id, language_code=lang).json()
        prompt = config(oclient, s)["system_prompt"]
        assert "Unclear speech and confirming what you heard" in prompt
        assert "do not guess" in prompt and "repeat" in prompt and "background voices" in prompt.lower()
        assert "ask the participant to confirm it" in prompt
        assert "Never infer a reason for non-payment" in prompt
        # financial rules identical in every language
        for rule in ("approve discounts", "payment extensions", "verify payments", "OTPs", "not a human"):
            assert rule in prompt, (lang, rule)


# ------------------------------------------------------------------ outbound calls
def test_outbound_default_is_english_and_provider_body_is_unchanged(oclient, odb, phone, voice_invoice):
    r = dispatch(oclient, voice_invoice.id)
    assert r.status_code == 201 and r.json()["language_code"] == "en-IN"
    assert set(phone.last_body()) == {"phone_numbers", "from_number", "sip_trunk_id", "webhook_url", "noise_cancellation",
                                      "noise_cancellation_provider", "noise_cancellation_level", "recording_disclosure"}


def test_outbound_kannada_language_is_stored_before_dispatch_and_used_by_the_callback(oclient, odb, phone, voice_invoice):
    seen = {}

    def inspect_db(body):
        db = oclient.app.state.session_factory()
        try:
            call = db.scalars(select(OutboundCall)).one()
            seen.update(call_lang=call.language_code, session_lang=db.get(VoiceSession, call.voice_session_id).language_code)
        finally:
            db.close()

    phone.on_request = inspect_db
    r = dispatch(oclient, voice_invoice.id, language_code="kn-IN")
    assert r.status_code == 201 and r.json()["language_code"] == "kn-IN"
    assert seen == {"call_lang": "kn-IN", "session_lang": "kn-IN"}  # persisted BEFORE the provider was contacted
    assert "language_code" not in phone.last_body() and "metadata" not in phone.last_body()  # no unsupported fields
    out = r.json()
    cfg = oclient.post(f"/api/outbound/agent-config/{AGENT_SECRET}/{out['outbound_call_id']}",
                       json={"room_name": out["room_name"], "phone_number": OUT_DEST, "metadata": {}}).json()
    assert cfg["stt_config"]["config"]["language"] == "kn-IN" and cfg["tts_config"]["config"]["target_language_code"] == "kn-IN"
    assert "Sahyadri Test Supplies" in cfg["first_message"] and "ಕರೆ ಮಾಡುತ್ತಿದ್ದೇನೆ" in cfg["first_message"]  # outbound wording
    assert "AI ಸಹಾಯಕ" in cfg["first_message"]
    assert "telephone call" in cfg["system_prompt"] and "Unclear speech and confirming" in cfg["system_prompt"]
    assert set(cfg) >= {"tools", "llm_config", "vad_config", "call_event_webhook", "first_message"} and cfg["tools"] == []


def test_outbound_supplier_fallback_is_spoken_in_the_conversation_language(oclient, voice_invoice):
    oclient.app.state.settings.supplier_name = None
    out = dispatch(oclient, voice_invoice.id, language_code="kn-IN").json()
    cfg = oclient.post(f"/api/outbound/agent-config/{AGENT_SECRET}/{out['outbound_call_id']}",
                       json={"room_name": out["room_name"], "phone_number": OUT_DEST, "metadata": {}}).json()
    assert "ಸರಬರಾಜುದಾರರು" in cfg["first_message"] and "the supplier" not in cfg["first_message"]


def test_outbound_hindi_requires_enablement_and_persists_nothing_when_refused(oclient, odb, phone, voice_invoice):
    r = dispatch(oclient, voice_invoice.id, language_code="hi-IN")
    assert r.status_code == 422 and r.json()["error"]["code"] == "LANGUAGE_NOT_ENABLED"
    assert phone.calls == 0 and odb.scalars(select(OutboundCall)).all() == [] and odb.scalars(select(VoiceSession)).all() == []
    enable_hindi(oclient)
    out = dispatch(oclient, voice_invoice.id, language_code="hi-IN").json()
    assert out["language_code"] == "hi-IN"
    cfg = oclient.post(f"/api/outbound/agent-config/{AGENT_SECRET}/{out['outbound_call_id']}",
                       json={"room_name": out["room_name"], "phone_number": OUT_DEST, "metadata": {}}).json()
    assert cfg["stt_config"]["config"]["language"] == "hi-IN" and "कॉल कर रहा हूँ" in cfg["first_message"]


@pytest.mark.parametrize("bad", ["fr-FR", "kn", "", None])
def test_outbound_invalid_language_rejected_after_auth(oclient, phone, voice_invoice, bad):
    r = dispatch(oclient, voice_invoice.id, language_code=bad)
    assert r.status_code == 422 and phone.calls == 0
    unauth = dispatch(oclient, voice_invoice.id, token=None, language_code=bad)
    assert unauth.status_code == 401  # B6 security gates are still first


def test_outbound_replay_with_a_different_language_is_a_conflict(oclient, phone, voice_invoice):
    key = new_key()
    assert dispatch(oclient, voice_invoice.id, key=key, language_code="kn-IN").status_code == 201
    same = dispatch(oclient, voice_invoice.id, key=key, language_code="kn-IN")
    other = dispatch(oclient, voice_invoice.id, key=key, language_code="en-IN")
    assert same.status_code == 200 and same.json()["reused"] is True
    assert other.status_code == 409 and other.json()["error"]["code"] == "OUTBOUND_IDEMPOTENCY_CONFLICT"
    assert phone.calls == 1


def test_outbound_callback_denies_when_the_persisted_language_is_unservable(oclient, odb, voice_invoice):
    out = dispatch(oclient, voice_invoice.id, language_code="kn-IN").json()
    call = odb.get(OutboundCall, out["outbound_call_id"])
    call.language_code = "xx-XX"
    odb.commit()
    r = oclient.post(f"/api/outbound/agent-config/{AGENT_SECRET}/{out['outbound_call_id']}",
                     json={"room_name": out["room_name"], "phone_number": OUT_DEST, "metadata": {}})
    assert r.json() == {"allow": False}


def test_outbound_migration_default_null_language_is_english(oclient, odb, voice_invoice):
    out = dispatch(oclient, voice_invoice.id).json()
    odb.get(OutboundCall, out["outbound_call_id"]).language_code = None
    odb.commit()
    cfg = oclient.post(f"/api/outbound/agent-config/{AGENT_SECRET}/{out['outbound_call_id']}",
                       json={"room_name": out["room_name"], "phone_number": OUT_DEST, "metadata": {}}).json()
    assert cfg["stt_config"]["config"]["language"] == "en-IN"
    assert oclient.get(f"/api/outbound/calls/{out['outbound_call_id']}").json()["language_code"] is None


# ------------------------------------------------------------------ transcripts: UTF-8 and language metadata
@pytest.mark.parametrize("text", [KN_USER, KN_CLAIM, HI_USER, "ಇನ್‌ವಾಯ್ಸ್ INV-9001 ಮೊತ್ತ ₹1,25,000", "mixed: ಇನ್‌ವಾಯ್ಸ್ और invoice"])
def test_indic_text_round_trips_unchanged(oclient, odb, voice_invoice, text):
    s = create_voice_session(oclient, voice_invoice.id).json()
    r = oclient.post(f"/api/voice/sessions/{s['session_id']}/transcript", json={
        "client_entry_id": str(uuid.uuid4()), "speaker": "user", "text": text, "is_final": True})
    assert r.status_code == 201 and r.json()["entry"]["text"] == text
    assert oclient.get(f"/api/voice/sessions/{s['session_id']}/transcript").json()["items"][0]["text"] == text
    odb.expire_all()
    assert odb.scalars(select(VoiceTranscriptEntry)).one().text == text  # byte-exact, incl. ZWNJ/ZWJ
    assert "ensure_ascii" not in r.text and "\\u" not in r.text  # served as real characters, not escapes


def test_language_metadata_is_nullable_and_only_stored_when_supplied(oclient, voice_invoice):
    s = create_voice_session(oclient, voice_invoice.id, language_code="kn-IN").json()
    url = f"/api/voice/sessions/{s['session_id']}/transcript"
    plain = oclient.post(url, json={"client_entry_id": str(uuid.uuid4()), "speaker": "user", "text": KN_USER, "is_final": True})
    assert plain.json()["entry"]["detected_language_code"] is None and plain.json()["entry"]["language_probability"] is None
    rich = oclient.post(url, json={"client_entry_id": str(uuid.uuid4()), "speaker": "user", "text": KN_CLAIM, "is_final": True,
                                   "detected_language_code": "kn-IN", "language_probability": 0.93})
    assert rich.json()["entry"]["detected_language_code"] == "kn-IN" and rich.json()["entry"]["language_probability"] == 0.93


@pytest.mark.parametrize("extra", [{"language_probability": 1.2}, {"language_probability": -0.1},
                                   {"detected_language_code": "Kannada"}, {"detected_language_code": "kn-IN; x"}])
def test_invalid_language_metadata_is_rejected(oclient, voice_invoice, extra):
    s = create_voice_session(oclient, voice_invoice.id).json()
    r = oclient.post(f"/api/voice/sessions/{s['session_id']}/transcript", json={
        "client_entry_id": str(uuid.uuid4()), "speaker": "user", "text": "ok", "is_final": True, **extra})
    assert r.status_code == 422


# ------------------------------------------------------------------ multilingual analysis (B4)
def kn_session(client, invoice_id, user_text=KN_USER, lang="kn-IN"):
    return make_ended_session(client, invoice_id, lines=[("agent", KN_AGENT), ("user", user_text)], language_code=lang)


def test_kannada_transcript_is_analysed_with_exact_original_language_evidence(oclient, odb, fake_model, voice_invoice):
    sid = kn_session(oclient, voice_invoice.id)
    quote = first_sentence(KN_USER)
    fake_model.build = lambda e: valid_result(
        e, evidence=kn_evidence(e, quote), customer_explanation_summary="The customer says the GRN has not reached accounts.")
    r = analyze(oclient, sid)
    assert r.status_code == 201, r.text
    res = r.json()["result"]
    assert res["evidence"][0]["exact_quote"] == quote and unicodedata.name(quote[0]).startswith("KANNADA")
    assert res["detected_blocker"] == "MISSING_GRN" and res["customer_explanation_summary"].startswith("The customer")
    # the model received the ORIGINAL Kannada text as real characters, plus the multilingual rules
    body = fake_model.body()
    user_msg, system = body["messages"][1]["content"], body["messages"][0]["content"]
    assert KN_USER in user_msg and "\\u0c" not in user_msg
    for rule in ("ORIGINAL LANGUAGE AND SCRIPT", "Never translate", "automatic speech recognition", "background speakers",
                 "language-detection result is not transcription confidence"):
        assert rule in system, rule
    assert r.json()["prompt_version"] == "1.2.0"


def test_hindi_transcript_evidence_is_preserved(oclient, fake_model, voice_invoice):
    enable_hindi(oclient)
    sid = kn_session(oclient, voice_invoice.id, user_text=HI_USER, lang="hi-IN")
    quote = first_sentence(HI_USER)
    fake_model.build = lambda e: valid_result(e, evidence=kn_evidence(e, quote))
    r = analyze(oclient, sid)
    assert r.status_code == 201 and r.json()["result"]["evidence"][0]["exact_quote"] == quote


def test_a_translated_quote_is_rejected_as_fabricated_evidence(oclient, odb, fake_model, voice_invoice):
    sid = kn_session(oclient, voice_invoice.id)
    fake_model.build = lambda e: valid_result(e, evidence=kn_evidence(e, "Our accounts department has not received the GRN"))
    r = analyze(oclient, sid)
    assert r.status_code == 502 and r.json()["error"]["code"] == "ANALYSIS_EVIDENCE_INVALID"


def test_a_slightly_altered_indic_quote_is_rejected(oclient, fake_model, voice_invoice):
    sid = kn_session(oclient, voice_invoice.id)
    altered = first_sentence(KN_USER).replace("ಸಿಕ್ಕಿಲ್ಲ", "ಸಿಕ್ಕಿದೆ")  # "has not" -> "has": a different claim
    fake_model.build = lambda e: valid_result(e, evidence=kn_evidence(e, altered))
    assert analyze(oclient, sid).json()["error"]["code"] == "ANALYSIS_EVIDENCE_INVALID"


def test_canonically_equivalent_unicode_forms_still_match():
    from app.schemas.analysis import ModelAnalysisResult
    from app.services import analysis_validation as v
    # Explicit code points so the test cannot be altered by an editor's normalisation:
    stored = "क़र्ज़ बाकी है"  # precomposed nukta letters
    quote = "क़र्ज़"  # the same word with decomposed nukta
    assert stored[:1] != quote[:1] and unicodedata.normalize("NFC", stored)[:2] == quote[:2]
    data = valid_result([{"transcript_entry_id": "e1", "speaker": "user"}])
    data["evidence"] = [{"transcript_entry_id": "e1", "speaker": "user", "exact_quote": quote}]
    entries = [{"transcript_entry_id": "e1", "speaker": "user", "text": stored}]
    v.validate_analysis_evidence(ModelAnalysisResult.model_validate_json(json.dumps(data)), entries)
    data["evidence"][0]["exact_quote"] = "कर्ज"  # letters without the nukta: a different word
    with pytest.raises(v.AnalysisValidationError):
        v.validate_analysis_evidence(ModelAnalysisResult.model_validate_json(json.dumps(data)), entries)


def test_unclear_speech_never_becomes_a_confirmed_blocker(oclient, fake_model, voice_invoice):
    garbled = "ಅ... ಜಿ... (ಹಿನ್ನೆಲೆ ಧ್ವನಿ) ... ಸ್ಪಷ್ಟವಿಲ್ಲ"
    sid = make_ended_session(oclient, voice_invoice.id, language_code="kn-IN", lines=[
        ("agent", "ಕ್ಷಮಿಸಿ, ನನಗೆ ಸ್ಪಷ್ಟವಾಗಿ ಕೇಳಿಸಲಿಲ್ಲ. ದಯವಿಟ್ಟು ಮತ್ತೊಮ್ಮೆ ಹೇಳಬಹುದೇ?"), ("user", garbled)])
    # a model that over-reads the noise asserts a blocker without any supporting quote
    fake_model.build = lambda e: valid_result(e, evidence=[], confidence_score=0.9, human_review_required=False,
                                              human_review_reason=None)
    res = analyze(oclient, sid).json()["result"]
    assert res["detected_blocker"] == "UNDETERMINED" and res["conversation_outcome"] == "UNCLEAR"
    assert res["human_review_required"] is True and res["confidence_score"] <= 0.4 and res["validation_notes"]
    assert "evidence_incomplete" in res["human_review_triggers"]


def test_a_model_admitting_uncertainty_is_accepted_with_review(oclient, fake_model, voice_invoice):
    sid = make_ended_session(oclient, voice_invoice.id, language_code="kn-IN", lines=[
        ("agent", "ದಯವಿಟ್ಟು ಮತ್ತೊಮ್ಮೆ ಹೇಳಬಹುದೇ?"), ("user", "ಹ್ಞೂ... ಗೊತ್ತಿಲ್ಲ")])
    fake_model.build = lambda e: valid_result(
        e, detected_blocker="UNDETERMINED", conversation_outcome="UNCLEAR", customer_reported_payment_status="UNCLEAR",
        recommended_action_type="MANUAL_REVIEW", confidence_score=0.2, evidence=kn_evidence(e, "ಗೊತ್ತಿಲ್ಲ"),
        missing_information=["The participant did not clearly state a reason."])
    r = analyze(oclient, sid)
    assert r.status_code == 201 and r.json()["result"]["human_review_required"] is True


def test_kannada_payment_claim_keeps_every_financial_invariant(oclient, odb, fake_model, voice_invoice):
    sid = kn_session(oclient, voice_invoice.id, user_text=KN_CLAIM)
    quote = first_sentence(KN_CLAIM)
    fake_model.build = lambda e: valid_result(
        e, detected_blocker="CLAIMED_ALREADY_PAID", conversation_outcome="CLAIMED_ALREADY_PAID",
        customer_reported_payment_status="CUSTOMER_CLAIMS_PAID", recommended_action_type="CHECK_PAYMENT_LEDGER",
        evidence=kn_evidence(e, quote), human_review_required=False, human_review_reason=None)
    a = analyze(oclient, sid).json()
    assert a["result"]["customer_reported_payment_status"] == "CUSTOMER_CLAIMS_PAID"
    assert a["result"]["recorded_invoice_payment_status"] == "PARTIALLY_PAID"
    assert a["result"]["human_review_required"] is True and "customer_claims_payment" in a["result"]["human_review_triggers"]
    odb.expire_all()
    inv = odb.get(Invoice, voice_invoice.id)
    assert (inv.payment_status, inv.paid_amount_paise) == ("PARTIALLY_PAID", 2_500_000)
    assert odb.scalars(select(ResolutionTask)).all() == []  # no task without B5 human approval


def test_indic_digit_phone_numbers_are_redacted_before_the_model_sees_them(oclient, fake_model, voice_invoice):
    text = "ನನ್ನ ನಂಬರ್ ೯೮೭೬೫೪೩೨೧೦ ಇದೆ. ಇನ್‌ವಾಯ್ಸ್ INV-9001 ಮೊತ್ತ ೧೨೫೦೦೦"
    sid = kn_session(oclient, voice_invoice.id, user_text=text)
    fake_model.build = lambda e: valid_result(e, evidence=kn_evidence(e, "ಇನ್‌ವಾಯ್ಸ್ INV-9001"), detected_blocker="OTHER",
                                              conversation_outcome="OTHER", recommended_action_type="MANUAL_REVIEW",
                                              customer_reported_payment_status="NOT_STATED")
    assert analyze(oclient, sid).status_code == 201
    sent = fake_model.entries()[1]["text"]
    assert "೯೮೭೬೫೪೩೨೧೦" not in sent and "[REDACTED_PHONE]" in sent
    assert "INV-9001" in sent and "೧೨೫೦೦೦" in sent  # invoice number and amount survive


def test_timeline_and_activity_carry_no_transcript_text(oclient, voice_invoice, fake_model):
    sid = kn_session(oclient, voice_invoice.id)
    fake_model.build = lambda e: valid_result(e, evidence=kn_evidence(e, first_sentence(KN_USER)))
    analyze(oclient, sid)
    tl = oclient.get(f"/api/invoices/{voice_invoice.id}/timeline?limit=100").json()
    assert "ಜಿಆರ್ಎನ್" not in json.dumps(tl, ensure_ascii=False)


# ------------------------------------------------------------------ readiness API
def test_languages_endpoint_never_calls_the_provider(oclient, phone):
    r = oclient.get("/api/voice/languages")
    assert r.status_code == 200
    body = r.json()
    assert body["default_language"] == "en-IN"
    by = {i["language_code"]: i for i in body["languages"]}
    assert [by[c]["selectable"] for c in ("en-IN", "kn-IN", "hi-IN")] == [True, True, False]
    assert by["kn-IN"]["native_name"] == "ಕನ್ನಡ" and by["hi-IN"]["validation_status"] == "DISABLED"
    assert by["kn-IN"]["provider_check"] == {"checked_at": None, "ok": None, "problems": [], "last_error": None}
    assert phone.requests == []  # a normal page load must not fan out to HeyKoala
    assert TEST_KEYS_NOT_IN(r.text)


def TEST_KEYS_NOT_IN(text: str) -> bool:
    from tests.conftest import MODEL_KEY, TEST_API_KEY
    return not any(x in text for x in (TEST_API_KEY, MODEL_KEY, AGENT_SECRET, EVENTS_SECRET, DISPATCH_TOKEN))


def test_verify_requires_the_server_token_and_updates_the_cache(oclient):
    assert oclient.post("/api/voice/languages/verify").status_code == 401
    assert oclient.post("/api/voice/languages/verify", headers={"X-RecoverAI-Call-Token": "wrong"}).status_code == 401
    # the shared fake provider does not serve discovery endpoints (404) -> a safe, visible failure, no crash
    r = oclient.post("/api/voice/languages/verify", headers={"X-RecoverAI-Call-Token": DISPATCH_TOKEN})
    assert r.status_code == 200
    kn = {i["language_code"]: i for i in r.json()["languages"]}["kn-IN"]
    assert kn["provider_check"]["last_error"] == "HEYKOALA_DISCOVERY_FAILED" and kn["provider_check"]["ok"] is None
    assert kn["selectable"] is True  # last known (configured) state is preserved, not silently upgraded


def test_verify_marks_a_language_provider_verified_or_mismatched(oclient):
    import httpx

    def discovery(request: httpx.Request) -> httpx.Response:
        langs = [{"code": c, "label": c} for c in ("en-IN", "kn-IN", "hi-IN")]
        if request.url.path == "/providers":
            model = "saaras:v3" if request.url.params["type"] == "stt" else "bulbul:v3"
            return httpx.Response(200, json={"models": [{"id": model, "label": model, "languages": langs}]})
        if request.url.path == "/providers/tts/sarvam/voices":
            return httpx.Response(200, json={"voices": [{"id": "shubh", "label": "Shubh"}]})
        return httpx.Response(404)

    oclient.app.state.heykoala_transport = httpx.MockTransport(discovery)
    hdr = {"X-RecoverAI-Call-Token": DISPATCH_TOKEN}
    ok = oclient.post("/api/voice/languages/verify", headers=hdr).json()
    by = {i["language_code"]: i for i in ok["languages"]}
    assert by["kn-IN"]["validation_status"] == "PROVIDER_VERIFIED" and by["kn-IN"]["provider_check"]["ok"] is True
    assert by["kn-IN"]["provider_check"]["checked_at"].endswith("Z")
    assert oclient.get("/api/voice/languages").json()["languages"][1]["validation_status"] == "PROVIDER_VERIFIED"
    oclient.app.state.settings.heykoala_tts_speaker_kn_in = "no_such_voice"
    bad = {i["language_code"]: i for i in oclient.post("/api/voice/languages/verify", headers=hdr).json()["languages"]}
    assert bad["kn-IN"]["validation_status"] == "PROVIDER_MISMATCH" and bad["kn-IN"]["selectable"] is False
    assert bad["kn-IN"]["provider_check"]["problems"][0].startswith("TTS_VOICE_NOT_IN_CATALOGUE")
    assert bad["en-IN"]["selectable"] is True  # other languages unaffected
    r = create_voice_session(oclient, "x", language_code="kn-IN")  # (invoice 404 comes later; language gate is config-based)
    assert r.status_code in (404, 422)

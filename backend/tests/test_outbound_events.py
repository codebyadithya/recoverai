"""Outbound config callback, lifecycle events and the hand-off into the B3/B4/B5 pipeline (mocked provider)."""
import json

import pytest
from sqlalchemy import select

from app.database.models import (
    ActivityLog, AnalysisReview, Invoice, OutboundCall, ResolutionTask, VoiceSession,
)
from tests.b5_helpers import review
from tests.conftest import (
    AGENT_SECRET, DISPATCH_TOKEN, EVENTS_SECRET, OUT_DEST, PUBLIC_URL, TEST_API_KEY, USER_GRN_TEXT, analyze,
    dispatch, new_key,
)

EV_URL = f"/api/voice/events/{EVENTS_SECRET}"  # shared with browser sessions; events are matched by room_name


@pytest.fixture()
def accepted(oclient, voice_invoice):
    body = dispatch(oclient, voice_invoice.id).json()
    assert body["state"] == "ACCEPTED"
    return body


def cb_url(call_id, secret=AGENT_SECRET):
    return f"/api/outbound/agent-config/{secret}/{call_id}"


def callback(client, accepted, secret=AGENT_SECRET, **over):
    payload = {"room_name": accepted["room_name"], "phone_number": OUT_DEST, "metadata": {}}
    payload.update(over)
    return client.post(cb_url(accepted["outbound_call_id"], secret), json=payload)


def event(accepted, event_type, **extra):
    return {"room_name": accepted["room_name"], "event_type": event_type, **extra}  # field names ASSUMED (see B3)


def call_row(db, accepted):
    db.expire_all()
    return db.get(OutboundCall, accepted["outbound_call_id"])


def kinds(db, invoice_id):
    db.expire_all()
    return [a.event_type for a in db.scalars(select(ActivityLog).where(ActivityLog.invoice_id == invoice_id))]


# ------------------------------------------------------------------ configuration callback
def test_outbound_callback_returns_a_phone_specific_configuration(oclient, odb, accepted, voice_invoice):
    r = callback(oclient, accepted)
    assert r.status_code == 200
    cfg = r.json()
    assert set(cfg) == {"system_prompt", "model_type", "first_message", "uninterruptible_greeting", "stt_config",
                        "llm_config", "tts_config", "tools", "mcp_servers", "vad_config", "call_event_webhook"}
    assert cfg["tools"] == [] and cfg["stt_config"]["provider"] == "sarvam"
    assert cfg["call_event_webhook"]["webhook_url"] == f"{PUBLIC_URL}/api/voice/events/{EVENTS_SECRET}"
    prompt = cfg["system_prompt"]
    assert "outbound call about one invoice record" in prompt and "NOT an outbound phone call" not in prompt
    assert "INV-9001" in prompt and "ABC Foods Pvt. Ltd." in prompt and "Rs. 1,00,000.00" in prompt
    assert "Sahyadri Test Supplies" in prompt and "not the right person" in prompt
    assert "AI assistant" in cfg["first_message"] and "calling on behalf of Sahyadri Test Supplies" in cfg["first_message"]
    assert "INV-9001" in cfg["first_message"]
    for secret in (TEST_API_KEY, AGENT_SECRET, EVENTS_SECRET, DISPATCH_TOKEN, voice_invoice.id,
                   accepted["outbound_call_id"], OUT_DEST, "{{"):
        assert secret not in prompt, secret
    assert call_row(odb, accepted).callback_received_at is not None


def test_calltest_outbound_callback_discloses_synthetic_demo(oclient, odb, accepted, voice_invoice):
    invoice = odb.get(Invoice, voice_invoice.id)
    invoice.invoice_number = "CALLTEST-001"
    odb.commit()

    cfg = callback(oclient, accepted).json()

    for value in (
        "not applicable for this synthetic demonstration",
        "synthetic demonstration; no payment is due",
    ):
        assert value in cfg["system_prompt"]
    assert cfg["first_message"] == (
        "Hello, this is RecoverAI's automated AI assistant. "
        "This is a pre-arranged product demonstration using synthetic invoice data. "
        "No real payment is due or requested. "
        "May I continue with a brief demonstration?"
    )


def test_prompt_never_overrides_financial_rules(oclient, accepted):
    prompt = callback(oclient, accepted).json()["system_prompt"]
    for rule in ("approve discounts", "payment extensions", "verify payments", "OTPs", "stop"):
        assert rule in prompt


def test_callback_secret_authentication(oclient, accepted):
    for bad in ("wrong", AGENT_SECRET[:-1], AGENT_SECRET + "x", EVENTS_SECRET):
        r = callback(oclient, accepted, secret=bad)
        assert r.status_code == 404 and r.json()["error"]["code"] == "CALLBACK_AUTHENTICATION_FAILED"


def test_callback_rejects_anything_doubtful(oclient, accepted):
    cid = accepted["outbound_call_id"]
    assert oclient.post(cb_url("no-such-call"), json={}).json() == {"allow": False}
    assert callback(oclient, accepted, phone_number="+919111111111").json() == {"allow": False}  # wrong destination
    assert callback(oclient, accepted, room_name="some-other-room").json() == {"allow": False}
    r = oclient.post(cb_url(cid), content=b"nope", headers={"Content-Type": "application/json"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "CALLBACK_INVALID_PAYLOAD"
    assert oclient.post(cb_url(cid), json=["x"]).status_code == 422


def test_callback_tolerates_phone_formatting(oclient, accepted):
    assert "system_prompt" in callback(oclient, accepted, phone_number="91 90000-00001").json()
    assert "system_prompt" in callback(oclient, accepted, phone_number=None).json()


def test_callback_refused_when_disabled_finished_or_invoice_paid(oclient, odb, accepted, voice_invoice):
    s = oclient.app.state.settings
    s.heykoala_outbound_enabled = False
    assert callback(oclient, accepted).json() == {"allow": False}  # kill switch also stops live callbacks
    s.heykoala_outbound_enabled = True
    inv = odb.get(Invoice, voice_invoice.id)
    inv.payment_status, inv.paid_amount_paise = "PAID", inv.amount_paise
    odb.commit()
    assert callback(oclient, accepted).json() == {"allow": False}
    inv.payment_status, inv.paid_amount_paise = "PARTIALLY_PAID", 2_500_000
    odb.commit()
    assert "system_prompt" in callback(oclient, accepted).json()
    oclient.post(EV_URL, json=event(accepted, "room_finished"))
    assert callback(oclient, accepted).json() == {"allow": False}  # COMPLETED calls are not served again


def test_callback_is_provider_evidence_that_an_unknown_call_exists(oclient, odb, phone, voice_invoice):
    phone.mode = "timeout"
    call_id = dispatch(oclient, voice_invoice.id).json()["error"]["details"]["outbound_call_id"]
    assert odb.get(OutboundCall, call_id).state == "OUTCOME_UNKNOWN"
    r = oclient.post(cb_url(call_id), json={"room_name": "late-room-1", "phone_number": OUT_DEST, "metadata": {}})
    assert "system_prompt" in r.json()
    odb.expire_all()
    call = odb.get(OutboundCall, call_id)
    assert call.state == "ACCEPTED" and call.room_name == "late-room-1" and call.failure_code is None
    assert odb.get(VoiceSession, call.voice_session_id).room_name == "late-room-1"
    # and its events now flow through the shared pipeline
    oclient.post(EV_URL, json={"room_name": "late-room-1", "event_type": "room_finished"})
    odb.expire_all()
    assert odb.get(OutboundCall, call_id).state == "COMPLETED"


def test_browser_agent_config_endpoint_is_unaffected(oclient, voice_invoice):
    from tests.conftest import create_voice_session
    s = create_voice_session(oclient, voice_invoice.id).json()
    r = oclient.post(f"/api/voice/agent-config/{AGENT_SECRET}",
                     json={"room_name": s["room_name"], "metadata": {"session_id": s["session_id"]}})
    assert "browser-based voice session" in r.json()["system_prompt"]
    assert "telephone call" not in r.json()["system_prompt"]


# ------------------------------------------------------------------ lifecycle events
def test_events_drive_the_call_state_without_claiming_an_answer(oclient, odb, accepted, voice_invoice):
    assert oclient.post(EV_URL, json=event(accepted, "room_started", timestamp="2026-12-05T06:00:00Z")).json() == {"status": "processed"}
    call = call_row(odb, accepted)
    assert call.state == "ROOM_ACTIVE" and call.completed_at is None
    assert odb.get(VoiceSession, call.voice_session_id).status == "ACTIVE"
    assert oclient.get(f"/api/outbound/calls/{accepted['outbound_call_id']}").json()["answered_confirmed"] is False
    oclient.post(EV_URL, json=event(accepted, "room_finished", timestamp="2026-12-05T06:05:00Z"))
    call = call_row(odb, accepted)
    assert call.state == "COMPLETED" and call.completed_at is not None
    assert odb.get(VoiceSession, call.voice_session_id).status == "ENDED"
    k = kinds(odb, voice_invoice.id)
    assert k.count("OUTBOUND_CALL_ROOM_ACTIVE") == 1 and k.count("OUTBOUND_CALL_COMPLETED") == 1


def test_participant_joined_also_shows_room_activity(oclient, odb, accepted):
    oclient.post(EV_URL, json=event(accepted, "participant_joined", participant_identity="sip_whoever"))
    assert call_row(odb, accepted).state == "ROOM_ACTIVE"
    oclient.post(EV_URL, json=event(accepted, "participant_left", participant_identity="sip_whoever"))
    assert call_row(odb, accepted).state == "ROOM_ACTIVE"  # a leave alone does not end the call


def test_duplicate_events_are_ignored(oclient, odb, accepted, voice_invoice):
    payload = event(accepted, "room_started", timestamp="2026-12-05T06:00:00Z")
    assert oclient.post(EV_URL, json=payload).json() == {"status": "processed"}
    for _ in range(3):
        assert oclient.post(EV_URL, json=payload).json() == {"status": "duplicate"}
    k = kinds(odb, voice_invoice.id)
    assert k.count("OUTBOUND_CALL_ROOM_ACTIVE") == 1 and k.count("WEBHOOK_DUPLICATE_IGNORED") == 3


def test_out_of_order_events_cannot_reopen_a_finished_call(oclient, odb, accepted):
    oclient.post(EV_URL, json=event(accepted, "room_finished", timestamp="2026-12-05T06:10:00Z"))
    oclient.post(EV_URL, json=event(accepted, "room_started", timestamp="2026-12-05T06:00:00Z"))
    oclient.post(EV_URL, json=event(accepted, "participant_joined", timestamp="2026-12-05T06:01:00Z"))
    call = call_row(odb, accepted)
    assert call.state == "COMPLETED"
    assert odb.get(VoiceSession, call.voice_session_id).status == "ENDED"


def test_events_that_beat_the_dispatch_response_are_reconciled(oclient, odb, phone, voice_invoice):
    # The provider's room events can arrive before our /call response is processed.
    early = oclient.post(EV_URL, json={"room_name": "outbound-room-1", "event_type": "room_started"})
    assert early.json() == {"status": "unmatched"}
    body = dispatch(oclient, voice_invoice.id).json()
    assert body["room_name"] == "outbound-room-1" and body["state"] == "ROOM_ACTIVE"


def test_event_authenticity_and_unrelated_rooms(oclient, odb, accepted):
    r = oclient.post("/api/voice/events/wrong-secret", json=event(accepted, "room_finished"))
    assert r.status_code == 404 and call_row(odb, accepted).state == "ACCEPTED"
    assert oclient.post(EV_URL, json={"room_name": "unrelated-room", "event_type": "room_finished"}).json() == {"status": "unmatched"}
    assert call_row(odb, accepted).state == "ACCEPTED"
    assert oclient.post(EV_URL, json={"room_name": accepted["room_name"], "event_type": "ringing"}).status_code == 422
    assert call_row(odb, accepted).state == "ACCEPTED"  # unsupported event types change nothing


def test_event_failure_rolls_back_the_call_update_too(oclient, odb, accepted, monkeypatch):
    from sqlalchemy.exc import OperationalError
    from app.services import outbound_call_service

    def boom(*a, **kw):
        raise OperationalError("UPDATE", {}, Exception("simulated"))

    monkeypatch.setattr(outbound_call_service, "sync_from_event", boom)
    r = oclient.post(EV_URL, json=event(accepted, "room_started"))
    assert r.status_code == 503
    assert call_row(odb, accepted).state == "ACCEPTED"
    monkeypatch.undo()
    assert oclient.post(EV_URL, json=event(accepted, "room_started")).json() == {"status": "processed"}  # retry works
    assert call_row(odb, accepted).state == "ROOM_ACTIVE"


# ------------------------------------------------------------------ hand-off into B3 -> B4 -> B5
def test_phone_conversation_feeds_the_existing_pipeline_and_creates_nothing_by_itself(
        oclient, odb, fake_model, accepted, voice_invoice):
    sid = accepted["voice_session_id"]
    oclient.post(EV_URL, json=event(accepted, "room_started", timestamp="2026-12-05T06:00:00Z"))
    # transcript arrives through the SAME endpoint used for browser sessions (source of phone transcripts: see docs)
    for speaker, text in (("agent", "Hello, this is RecoverAI's AI assistant calling about invoice INV-9001."),
                          ("user", USER_GRN_TEXT)):
        import uuid
        r = oclient.post(f"/api/voice/sessions/{sid}/transcript", json={
            "client_entry_id": str(uuid.uuid4()), "speaker": speaker, "text": text, "is_final": True})
        assert r.status_code == 201
    early = analyze(oclient, sid)  # still ACTIVE: B4 refuses incomplete conversations
    assert early.status_code == 409 and early.json()["error"]["code"] == "VOICE_SESSION_NOT_ENDED"
    oclient.post(EV_URL, json=event(accepted, "room_finished", timestamp="2026-12-05T06:05:00Z"))

    a = analyze(oclient, sid)
    assert a.status_code == 201 and a.json()["result"]["detected_blocker"] == "MISSING_GRN"
    assert a.json()["invoice_id"] == voice_invoice.id
    # the call itself, the events and the analysis created NO task, review or payment change
    odb.expire_all()
    assert odb.scalars(select(ResolutionTask)).all() == [] and odb.scalars(select(AnalysisReview)).all() == []
    inv = odb.get(Invoice, voice_invoice.id)
    assert (inv.payment_status, inv.paid_amount_paise, inv.amount_paise) == ("PARTIALLY_PAID", 2_500_000, 12_500_000)
    # only the B5 human approval can create work
    pol = oclient.get(f"/api/analyses/{a.json()['analysis_id']}/policy").json()
    assert pol["policy"]["policy_status"] == "REQUIRES_REVIEW" and pol["task"] is None
    ok = review(oclient, a.json()["analysis_id"], comment="Verified with finance; locate the GRN.")
    assert ok.status_code == 201 and ok.json()["task"]["voice_session_id"] == sid
    assert len(odb.scalars(select(ResolutionTask)).all()) == 1


def test_calltest_outbound_callback_uses_isolated_demo_prompt(oclient, odb, accepted, voice_invoice):
    invoice = odb.get(Invoice, voice_invoice.id)
    invoice.invoice_number = "CALLTEST-PROMPT-ISOLATION"
    odb.commit()

    cfg = callback(oclient, accepted).json()
    prompt = cfg["system_prompt"]
    lowered = prompt.lower()

    assert "CONVERSATION CONTROL" in prompt
    assert "permission to continue" in lowered
    assert "hangup tool policy" in lowered
    assert "synthetic data" in lowered
    assert "accounts payable" not in lowered
    assert "standard collection mode" not in lowered
    assert "payment has been delayed" not in lowered

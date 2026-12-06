"""Outbound PSTN dispatch (B6). The provider is mocked; no real call is ever placed."""
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from app.database.models import ActivityLog, Invoice, OutboundCall, ResolutionTask, VoiceSession
from app.services import outbound_call_service
from tests.conftest import (
    AGENT_SECRET, DISPATCH_TOKEN, FIXED_NOW, OUT_DEST, OUT_DEST_2, OUT_FROM, OUT_TRUNK, PUBLIC_URL, TEST_API_KEY,
    dispatch, new_key,
)


def rows(db):
    db.expire_all()
    return db.scalars(select(OutboundCall).order_by(OutboundCall.created_at)).all()


def kinds(db, invoice_id):
    db.expire_all()
    return [a.event_type for a in db.scalars(select(ActivityLog).where(ActivityLog.invoice_id == invoice_id))]


# ------------------------------------------------------------------ authorization (checked first)
def test_missing_token_rejected_before_anything_else(oclient, odb, phone, voice_invoice):
    r = dispatch(oclient, voice_invoice.id, token=None)
    assert r.status_code == 401 and r.json()["error"]["code"] == "CALL_TOKEN_REQUIRED"
    assert phone.calls == 0 and rows(odb) == []


@pytest.mark.parametrize("token", ["wrong", DISPATCH_TOKEN[:-1], DISPATCH_TOKEN + "x", "  ", "Bearer " + DISPATCH_TOKEN])
def test_invalid_token_rejected(oclient, odb, phone, voice_invoice, token):
    r = dispatch(oclient, voice_invoice.id, token=token)
    assert r.status_code == 401 and r.json()["error"]["code"] in ("CALL_TOKEN_INVALID", "CALL_TOKEN_REQUIRED")
    assert DISPATCH_TOKEN not in r.text and phone.calls == 0 and rows(odb) == []


def test_unauthenticated_callers_learn_nothing_about_validation(oclient, voice_invoice):
    r = oclient.post("/api/outbound/calls", json={"junk": True}, headers={"Idempotency-Key": new_key()})
    assert r.status_code == 401  # not 422: the token check precedes body validation


def test_server_without_a_configured_token_rejects_everything(outbound_settings, phone, voice_invoice):
    from fastapi.testclient import TestClient
    import httpx
    from app.main import create_app
    outbound_settings.heykoala_outbound_dispatch_token = None
    app = create_app(outbound_settings)
    app.state.heykoala_transport = httpx.MockTransport(phone.handler)
    with TestClient(app) as c:
        r = dispatch(c, voice_invoice.id, token="anything-at-all-1234567890")
    assert r.status_code == 401 and r.json()["error"]["code"] == "CALL_TOKEN_INVALID" and phone.calls == 0


def test_disabled_by_default(outbound_settings, phone, voice_invoice):
    from fastapi.testclient import TestClient
    import httpx
    from app.core.config import Settings
    from app.main import create_app
    assert Settings(_env_file=None).heykoala_outbound_enabled is False  # default
    outbound_settings.heykoala_outbound_enabled = False
    app = create_app(outbound_settings)
    app.state.heykoala_transport = httpx.MockTransport(phone.handler)
    with TestClient(app) as c:
        r = dispatch(c, voice_invoice.id)
    assert r.status_code == 403 and r.json()["error"]["code"] == "OUTBOUND_DISABLED" and phone.calls == 0


@pytest.mark.parametrize("field,missing", [
    ("heykoala_api_key", "HEYKOALA_API_KEY"), ("public_base_url", "PUBLIC_BASE_URL"),
    ("heykoala_from_number", "HEYKOALA_FROM_NUMBER"), ("heykoala_sip_trunk_id", "HEYKOALA_SIP_TRUNK_ID"),
    ("heykoala_outbound_allowed_numbers", "HEYKOALA_OUTBOUND_ALLOWED_NUMBERS"),
    ("heykoala_agent_config_secret", "HEYKOALA_AGENT_CONFIG_SECRET"),
])
def test_missing_configuration_is_a_safe_error(outbound_settings, phone, voice_invoice, field, missing):
    from fastapi.testclient import TestClient
    import httpx
    from app.main import create_app
    setattr(outbound_settings, field, [] if field.endswith("numbers") else None)
    app = create_app(outbound_settings)
    app.state.heykoala_transport = httpx.MockTransport(phone.handler)
    with TestClient(app) as c:
        r = dispatch(c, voice_invoice.id)
    err = r.json()["error"]
    assert r.status_code == 503 and err["code"] == "OUTBOUND_CONFIG_MISSING"
    assert missing in err["details"]["missing_settings"] and TEST_API_KEY not in r.text and phone.calls == 0


# ------------------------------------------------------------------ request validation and allowlist
def test_destination_must_be_on_the_exact_allowlist(oclient, odb, phone, voice_invoice):
    for dest in (OUT_DEST_2, "+919000000011", "+91900000000"):
        r = dispatch(oclient, voice_invoice.id, dest=dest)
        assert r.status_code == 403 and r.json()["error"]["code"] == "DESTINATION_NOT_ALLOWED", dest
    assert phone.calls == 0 and rows(odb) == []


@pytest.mark.parametrize("dest", ["9000000001", "+0919000000001", "+91 90000 00001", "+91-9000000001", "abc",
                                  "+1234567", "+1234567890123456", "", "+919000000001; DROP", "tel:+919000000001"])
def test_invalid_phone_numbers_rejected(oclient, phone, voice_invoice, dest):
    r = dispatch(oclient, voice_invoice.id, dest=dest)
    assert r.status_code == 422 and r.json()["error"]["code"] == "VALIDATION_ERROR" and phone.calls == 0


@pytest.mark.parametrize("extra", [{"confirm": False}, {"confirm": None}, {"unknown": 1}, {"destination_numbers": ["+91"]}])
def test_confirmation_and_strict_body(oclient, phone, voice_invoice, extra):
    r = dispatch(oclient, voice_invoice.id, **extra)
    assert r.status_code == 422 and phone.calls == 0
    r = oclient.post("/api/outbound/calls", headers={"Idempotency-Key": new_key(), "X-RecoverAI-Call-Token": DISPATCH_TOKEN},
                     json={"invoice_id": voice_invoice.id, "destination_number": OUT_DEST})  # confirm omitted
    assert r.status_code == 422 and phone.calls == 0


def test_idempotency_key_required(oclient, phone, voice_invoice):
    r = oclient.post("/api/outbound/calls", headers={"X-RecoverAI-Call-Token": DISPATCH_TOKEN},
                     json={"invoice_id": voice_invoice.id, "destination_number": OUT_DEST, "confirm": True})
    assert r.status_code == 422 and phone.calls == 0
    assert dispatch(oclient, voice_invoice.id, key="short").status_code == 422


def test_single_destination_only(oclient, phone, voice_invoice):
    r = dispatch(oclient, voice_invoice.id, dest=OUT_DEST, phone_numbers=[OUT_DEST, OUT_DEST_2])
    assert r.status_code == 422 and phone.calls == 0  # no batch dispatch


# ------------------------------------------------------------------ invoice eligibility
def test_unknown_invoice(oclient, phone):
    r = dispatch(oclient, "nope")
    assert r.status_code == 404 and r.json()["error"]["code"] == "INVOICE_NOT_FOUND" and phone.calls == 0


@pytest.mark.parametrize("fields", [dict(payment_status="PAID", paid_amount_paise=1000), dict(payment_status="CANCELLED")])
def test_paid_cancelled_or_settled_invoice_rejected(oclient, odb, phone, make_invoice, fields):
    inv = make_invoice(amount_paise=1000, **fields)
    r = dispatch(oclient, inv.id)
    assert r.status_code == 409 and r.json()["error"]["code"] == "INVOICE_NOT_ELIGIBLE_FOR_VOICE"
    assert phone.calls == 0 and rows(odb) == []


# ------------------------------------------------------------------ successful dispatch
def test_valid_dispatch_contract_and_persistence(oclient, odb, phone, voice_invoice, caplog):
    caplog.set_level(logging.DEBUG)
    seen = {}

    def inspect_db(body):  # runs while the provider request is in flight
        db = oclient.app.state.session_factory()
        try:
            call = db.scalars(select(OutboundCall)).one()
            seen.update(state=call.state, session=db.get(VoiceSession, call.voice_session_id) is not None,
                        room=call.room_name, ids=call.sip_call_id)
        finally:
            db.close()

    phone.on_request = inspect_db
    key = new_key()
    r = dispatch(oclient, voice_invoice.id, key=key)
    assert r.status_code == 201, r.text
    assert seen == {"state": "DISPATCHING", "session": True, "room": None, "ids": None}  # persisted BEFORE dispatch

    req = [x for x in phone.requests if x.url.path == "/call"][0]
    assert str(req.url) == "https://worker.heykoala.ai/call" and req.method == "POST"
    assert req.headers["x-api-key"] == TEST_API_KEY and req.headers["content-type"] == "application/json"
    body = phone.last_body()
    call = rows(odb)[0]
    assert set(body) == {"phone_numbers", "from_number", "sip_trunk_id", "webhook_url", "noise_cancellation",
                         "noise_cancellation_provider", "noise_cancellation_level", "recording_disclosure"}
    assert body["phone_numbers"] == [OUT_DEST] and body["from_number"] == OUT_FROM and body["sip_trunk_id"] == OUT_TRUNK
    assert body["webhook_url"] == f"{PUBLIC_URL}/api/outbound/agent-config/{AGENT_SECRET}/{call.id}"
    assert body["webhook_url"].startswith("https://") and "?" not in body["webhook_url"]
    assert body["recording_disclosure"] is True and body["noise_cancellation"] is True
    assert body["noise_cancellation_provider"] == "krisp_viva" and body["noise_cancellation_level"] == 75
    assert "metadata" not in body  # /call has no metadata field in the official spec

    out = r.json()
    assert out["state"] == "ACCEPTED" and out["reused"] is False and out["answered_confirmed"] is False
    assert out["outbound_call_id"] == call.id and out["invoice_id"] == voice_invoice.id
    assert out["room_name"] == "outbound-room-1" and out["participant_id"] == "PA_test1"
    assert out["sip_call_id"] == "SCL_test1" and out["dispatch_id"] == "AD_test1"
    assert out["destination_masked"] == "+91******0001" and OUT_DEST not in r.text
    assert r.headers["cache-control"] == "no-store"

    assert (call.state, call.destination_number, call.from_number, call.idempotency_key) == ("ACCEPTED", OUT_DEST, OUT_FROM, key)
    assert call.provider_response["result"]["dispatch_id"] == "AD_test1" and call.dispatched_at is not None
    session = odb.get(VoiceSession, call.voice_session_id)
    assert session.invoice_id == voice_invoice.id and session.room_name == "outbound-room-1" and session.status == "READY"
    k = kinds(odb, voice_invoice.id)
    assert "OUTBOUND_CALL_REQUESTED" in k and "OUTBOUND_CALL_ACCEPTED" in k
    assert TEST_API_KEY not in caplog.text and AGENT_SECRET not in caplog.text and DISPATCH_TOKEN not in caplog.text
    assert OUT_DEST not in caplog.text  # full numbers are never logged
    # nothing financial moved, no task created
    odb.expire_all()
    inv = odb.get(Invoice, voice_invoice.id)
    assert (inv.payment_status, inv.paid_amount_paise) == ("PARTIALLY_PAID", 2_500_000)
    assert odb.scalars(select(ResolutionTask)).all() == []


def test_http_200_with_unsuccessful_result_is_a_failure(oclient, odb, phone, voice_invoice):
    phone.mode = "success_false"
    r = dispatch(oclient, voice_invoice.id)
    assert r.status_code == 502 and r.json()["error"]["code"] == "OUTBOUND_CALL_FAILED"
    assert "PROVIDER-ERR" not in r.text and "busy" not in r.text  # provider text is not passed through
    (call,) = rows(odb)
    assert call.state == "FAILED" and call.failure_code == "HEYKOALA_CALL_NOT_PLACED" and call.room_name is None
    assert call.provider_response["result"]["success"] is False
    assert odb.get(VoiceSession, call.voice_session_id).status == "FAILED"
    assert "OUTBOUND_CALL_FAILED" in kinds(odb, voice_invoice.id) and phone.calls == 1


def test_batch_response_only_our_entry_is_used(oclient, odb, phone, voice_invoice):
    phone.mode = "batch"
    r = dispatch(oclient, voice_invoice.id)
    assert r.status_code == 201 and r.json()["room_name"] == "outbound-room-1" and r.json()["state"] == "ACCEPTED"


@pytest.mark.parametrize("mode", ["not_json", "no_results", "wrong_number"])
def test_unparsable_200_means_outcome_unknown_not_failed(oclient, odb, phone, voice_invoice, mode):
    phone.mode = mode  # the call may have been placed: never claim it was not
    r = dispatch(oclient, voice_invoice.id)
    assert r.status_code == 502 and r.json()["error"]["code"] == "HEYKOALA_INVALID_RESPONSE"
    (call,) = rows(odb)
    assert call.state == "OUTCOME_UNKNOWN" and phone.calls == 1
    assert odb.get(VoiceSession, call.voice_session_id).status == "CREATION_UNKNOWN"


# ------------------------------------------------------------------ provider failures and never re-sending
@pytest.mark.parametrize("mode,http,code,state", [
    ("status:401", 502, "HEYKOALA_AUTHENTICATION_FAILED", "FAILED"), ("status:403", 502, "HEYKOALA_AUTHENTICATION_FAILED", "FAILED"),
    ("status:400", 502, "HEYKOALA_REQUEST_REJECTED", "FAILED"), ("status:422", 502, "HEYKOALA_REQUEST_REJECTED", "FAILED"),
    ("status:429", 503, "HEYKOALA_UNAVAILABLE", "FAILED"), ("connect_error", 503, "HEYKOALA_UNAVAILABLE", "FAILED"),
    ("status:500", 503, "HEYKOALA_UNAVAILABLE", "OUTCOME_UNKNOWN"), ("status:503", 503, "HEYKOALA_UNAVAILABLE", "OUTCOME_UNKNOWN"),
    ("timeout", 504, "HEYKOALA_TIMEOUT", "OUTCOME_UNKNOWN"), ("read_error", 502, "HEYKOALA_UNAVAILABLE", "OUTCOME_UNKNOWN"),
])
def test_provider_failures_are_classified_and_never_retried(oclient, odb, phone, voice_invoice, mode, http, code, state):
    phone.mode = mode
    key = new_key()
    r = dispatch(oclient, voice_invoice.id, key=key)
    assert r.status_code == http and r.json()["error"]["code"] == code
    assert r.json()["error"]["details"]["state"] == state
    assert "PROVIDER-RAW-DETAIL" not in r.text and TEST_API_KEY not in r.text
    assert phone.calls == 1  # the single request is never retried
    (call,) = rows(odb)
    assert call.state == state and call.failure_code == code
    # replaying the same key must never send again
    phone.mode = "ok"
    again = dispatch(oclient, voice_invoice.id, key=key)
    assert again.status_code == 200 and again.json()["reused"] is True and again.json()["state"] == state
    assert phone.calls == 1 and len(rows(odb)) == 1


def test_idempotency_key_reuse_with_different_request_is_a_conflict(oclient, phone, voice_invoice, make_invoice):
    key = new_key()
    assert dispatch(oclient, voice_invoice.id, key=key).status_code == 201
    r = dispatch(oclient, make_invoice().id, key=key)
    assert r.status_code == 409 and r.json()["error"]["code"] == "OUTBOUND_IDEMPOTENCY_CONFLICT"
    assert phone.calls == 1


def test_replay_returns_same_call_without_a_second_provider_request(oclient, odb, phone, voice_invoice):
    key = new_key()
    first, second = dispatch(oclient, voice_invoice.id, key=key), dispatch(oclient, voice_invoice.id, key=key)
    assert (first.status_code, second.status_code) == (201, 200)
    assert second.json()["reused"] is True and second.json()["outbound_call_id"] == first.json()["outbound_call_id"]
    assert phone.calls == 1 and len(rows(odb)) == 1
    assert kinds(odb, voice_invoice.id).count("OUTBOUND_CALL_ACCEPTED") == 1


# ------------------------------------------------------------------ one live call per destination
def test_second_call_to_a_busy_destination_is_refused(oclient, odb, phone, voice_invoice):
    assert dispatch(oclient, voice_invoice.id).status_code == 201
    r = dispatch(oclient, voice_invoice.id)
    assert r.status_code == 409 and r.json()["error"]["code"] == "OUTBOUND_CALL_IN_PROGRESS" and phone.calls == 1


def test_stale_live_call_stops_blocking_after_the_ttl(oclient, odb, phone, voice_invoice):
    assert dispatch(oclient, voice_invoice.id).status_code == 201
    oclient.app.state.clock = lambda: FIXED_NOW + timedelta(minutes=61)
    assert dispatch(oclient, voice_invoice.id).status_code == 201 and phone.calls == 2


def test_unknown_outcome_blocks_resend_until_an_operator_resolves_it(oclient, odb, phone, voice_invoice):
    phone.mode = "timeout"
    first = dispatch(oclient, voice_invoice.id)
    call_id = first.json()["error"]["details"]["outbound_call_id"]
    phone.mode = "ok"
    blocked = dispatch(oclient, voice_invoice.id)  # a NEW key must not silently re-dial
    assert blocked.status_code == 409 and blocked.json()["error"]["code"] == "OUTBOUND_CALL_IN_PROGRESS"
    assert phone.calls == 1
    url = f"/api/outbound/calls/{call_id}/resolve-unknown"
    body = {"resolution": "NOT_PLACED", "confirm": True}
    assert oclient.post(url, json=body).status_code == 401  # needs the dispatch token
    assert oclient.post(url, json={"resolution": "NOT_PLACED"}, headers={"X-RecoverAI-Call-Token": DISPATCH_TOKEN}).status_code == 422
    done = oclient.post(url, json=body, headers={"X-RecoverAI-Call-Token": DISPATCH_TOKEN})
    assert done.status_code == 200 and done.json()["state"] == "FAILED"
    again = oclient.post(url, json=body, headers={"X-RecoverAI-Call-Token": DISPATCH_TOKEN})
    assert again.status_code == 409 and again.json()["error"]["code"] == "INVALID_OUTBOUND_TRANSITION"
    assert dispatch(oclient, voice_invoice.id).status_code == 201 and phone.calls == 2


def test_operator_can_record_that_an_unknown_call_was_placed(oclient, odb, phone, voice_invoice):
    phone.mode = "timeout"
    call_id = dispatch(oclient, voice_invoice.id).json()["error"]["details"]["outbound_call_id"]
    r = oclient.post(f"/api/outbound/calls/{call_id}/resolve-unknown", json={"resolution": "PLACED", "confirm": True},
                     headers={"X-RecoverAI-Call-Token": DISPATCH_TOKEN})
    assert r.status_code == 200 and r.json()["state"] == "COMPLETED"


# ------------------------------------------------------------------ concurrency
def test_concurrent_different_keys_place_at_most_one_call(oclient, odb, phone, voice_invoice):
    n = 6
    barrier = threading.Barrier(n)

    def attempt(_):
        barrier.wait()
        return dispatch(oclient, voice_invoice.id).status_code

    with ThreadPoolExecutor(n) as pool:
        codes = list(pool.map(attempt, range(n)))
    assert phone.calls <= 1, (phone.calls, codes)  # fail-closed: never two rings for one number
    assert codes.count(201) == phone.calls and set(codes) <= {201, 409, 503}, codes
    assert len([c for c in rows(odb) if c.state in ("ACCEPTED", "DISPATCHING")]) <= 1


def test_concurrent_same_key_sends_exactly_one_request(oclient, odb, phone, voice_invoice):
    key, n = new_key(), 5
    barrier = threading.Barrier(n)

    def attempt(_):
        barrier.wait()
        return dispatch(oclient, voice_invoice.id, key=key).status_code

    with ThreadPoolExecutor(n) as pool:
        codes = list(pool.map(attempt, range(n)))
    assert phone.calls == 1 and codes.count(201) == 1, codes
    assert set(codes) <= {200, 201, 409, 503}, codes
    assert len(rows(odb)) == 1


def test_database_enforces_one_record_per_idempotency_key(odb, voice_invoice):
    from sqlalchemy.exc import IntegrityError
    base = dict(invoice_id=voice_invoice.id, destination_number=OUT_DEST, from_number=OUT_FROM, state="CREATED")
    odb.add(OutboundCall(idempotency_key="dup-key-0001", **base))
    odb.commit()
    odb.add(OutboundCall(idempotency_key="dup-key-0001", **base))
    with pytest.raises(IntegrityError):
        odb.commit()
    odb.rollback()
    odb.add(OutboundCall(idempotency_key="state-key-0001", **{**base, "state": "RINGING"}))
    with pytest.raises(IntegrityError):  # only documented states exist
        odb.commit()


# ------------------------------------------------------------------ transaction safety
def test_database_failure_before_dispatch_calls_nothing(oclient, odb, phone, voice_invoice, monkeypatch):
    real = outbound_call_service.repo.add_activity

    def boom(db, invoice_id, event_type, *a, **kw):
        if event_type == "OUTBOUND_CALL_REQUESTED":
            raise OperationalError("INSERT", {}, Exception("simulated"))
        return real(db, invoice_id, event_type, *a, **kw)

    monkeypatch.setattr(outbound_call_service.repo, "add_activity", boom)
    r = dispatch(oclient, voice_invoice.id)
    assert r.status_code == 503 and r.json()["error"]["code"] == "DATABASE_ERROR" and "simulated" not in r.text
    assert phone.calls == 0  # nothing durable => nothing dispatched
    assert rows(odb) == [] and odb.scalars(select(VoiceSession)).all() == []


# ------------------------------------------------------------------ read endpoints
def test_read_endpoints_mask_numbers_and_need_no_token(oclient, odb, phone, voice_invoice, make_invoice):
    first = dispatch(oclient, voice_invoice.id).json()
    phone.mode = "ok"
    other = make_invoice()
    oclient.app.state.settings.heykoala_outbound_allowed_numbers = [OUT_DEST, OUT_DEST_2]
    second = dispatch(oclient, other.id, dest=OUT_DEST_2).json()
    one = oclient.get(f"/api/outbound/calls/{first['outbound_call_id']}")
    assert one.status_code == 200 and one.json()["destination_masked"] == "+91******0001"
    assert "reused" not in one.json()
    listing = oclient.get("/api/outbound/calls").json()
    assert listing["total"] == 2 and listing["limit"] == 50
    assert oclient.get(f"/api/outbound/calls?invoice_id={other.id}").json()["items"][0]["outbound_call_id"] == second["outbound_call_id"]
    assert oclient.get("/api/outbound/calls?limit=1&offset=1").json()["items"].__len__() == 1
    for text in (one.text, str(listing)):
        assert OUT_DEST not in text and OUT_DEST_2 not in text and OUT_FROM not in text
    miss = oclient.get("/api/outbound/calls/nope")
    assert miss.status_code == 404 and miss.json()["error"]["code"] == "OUTBOUND_CALL_NOT_FOUND"
    assert oclient.get("/api/outbound/calls?limit=0").status_code == 422


def test_body_size_limit_applies_to_outbound(oclient, voice_invoice):
    r = oclient.post("/api/outbound/calls", content=b"x" * 70000,
                     headers={"Content-Type": "application/json", "X-RecoverAI-Call-Token": DISPATCH_TOKEN})
    assert r.status_code == 413

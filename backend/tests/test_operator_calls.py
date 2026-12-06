"""F7: browser-operator dispatch (POST /api/outbound/operator/calls) and readiness. Provider mocked: no real call."""
import logging
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from pydantic import SecretStr, ValidationError
from sqlalchemy import select

from app.core.config import Settings
from app.database.models import OutboundCall
from tests.conftest import (
    AGENT_SECRET, DISPATCH_TOKEN, EVENTS_SECRET, OUT_DEST, OUT_DEST_2, OUT_FROM, TEST_API_KEY, new_key,
)

OPERATOR = "operatortok_" + "Op3rAt0r" * 4


@pytest.fixture()
def opc(oclient):
    oclient.app.state.settings.recoverai_operator_token = SecretStr(OPERATOR)
    return oclient


def op_dispatch(client, invoice_id, key=None, token=OPERATOR, dest=OUT_DEST, **body):
    headers = {"Idempotency-Key": key or new_key()}
    if token is not None:
        headers["X-RecoverAI-Operator-Token"] = token
    return client.post("/api/outbound/operator/calls", headers=headers,
                       json={"invoice_id": invoice_id, "destination_number": dest, "confirm": True, **body})


def rows(db):
    db.expire_all()
    return db.scalars(select(OutboundCall)).all()


SECRETS = (TEST_API_KEY, DISPATCH_TOKEN, OPERATOR, AGENT_SECRET, EVENTS_SECRET)


# ------------------------------------------------------------------ authentication
def test_missing_operator_token_is_rejected_before_anything_else(opc, odb, phone, voice_invoice):
    r = op_dispatch(opc, voice_invoice.id, token=None)
    assert r.status_code == 401 and r.json()["error"]["code"] == "OPERATOR_TOKEN_REQUIRED"
    assert phone.calls == 0 and rows(odb) == []


@pytest.mark.parametrize("token", ["wrong", OPERATOR[:-1], OPERATOR + "x", "  ", OPERATOR.upper(), "Bearer " + OPERATOR])
def test_invalid_operator_token_is_rejected(opc, odb, phone, voice_invoice, token):
    r = op_dispatch(opc, voice_invoice.id, token=token)
    assert r.status_code == 401 and r.json()["error"]["code"] in ("OPERATOR_TOKEN_INVALID", "OPERATOR_TOKEN_REQUIRED")
    assert OPERATOR not in r.text and phone.calls == 0 and rows(odb) == []


def test_unauthenticated_callers_learn_nothing_about_validation(opc, voice_invoice):
    r = opc.post("/api/outbound/operator/calls", json={"junk": True}, headers={"Idempotency-Key": new_key()})
    assert r.status_code == 401  # not 422: the token check precedes body validation


def test_unconfigured_operator_token_is_a_safe_configuration_error(oclient, odb, phone, voice_invoice):
    assert oclient.app.state.settings.recoverai_operator_token is None
    r = op_dispatch(oclient, voice_invoice.id, token="anything-at-all-1234567890")
    assert r.status_code == 503 and r.json()["error"]["code"] == "OPERATOR_AUTH_NOT_CONFIGURED"
    assert phone.calls == 0 and rows(odb) == [] and "anything-at-all" not in r.text


def test_the_two_credentials_are_not_interchangeable(opc, phone, voice_invoice):
    # the server-side dispatch token must not work as an operator token ...
    assert op_dispatch(opc, voice_invoice.id, token=DISPATCH_TOKEN).status_code == 401
    # ... and the operator token must not unlock the original server-side route
    r = opc.post("/api/outbound/calls", headers={"Idempotency-Key": new_key(), "X-RecoverAI-Call-Token": OPERATOR},
                 json={"invoice_id": voice_invoice.id, "destination_number": OUT_DEST, "confirm": True})
    assert r.status_code == 401 and phone.calls == 0
    r = opc.post("/api/outbound/calls", headers={"Idempotency-Key": new_key()},
                 json={"invoice_id": voice_invoice.id, "destination_number": OUT_DEST, "confirm": True})
    assert r.status_code == 401  # original route still requires its own token


def test_original_dispatch_route_is_unchanged(opc, phone, voice_invoice):
    r = opc.post("/api/outbound/calls", headers={"Idempotency-Key": new_key(), "X-RecoverAI-Call-Token": DISPATCH_TOKEN},
                 json={"invoice_id": voice_invoice.id, "destination_number": OUT_DEST, "confirm": True})
    assert r.status_code == 201 and phone.calls == 1


def test_submitted_credentials_are_never_logged(opc, voice_invoice, caplog):
    caplog.set_level(logging.DEBUG)
    op_dispatch(opc, voice_invoice.id, token="submitted-secret-value-XYZ-0123456789")
    op_dispatch(opc, voice_invoice.id)
    assert "submitted-secret-value" not in caplog.text and OPERATOR not in caplog.text
    assert TEST_API_KEY not in caplog.text and DISPATCH_TOKEN not in caplog.text


def test_operator_token_setting_is_validated():
    for bad in ("short", "has spaces in it which is not allowed at all......", "x" * 200):
        with pytest.raises(ValidationError):
            Settings(_env_file=None, recoverai_operator_token=bad)
    assert Settings(_env_file=None, recoverai_operator_token="").recoverai_operator_token is None  # blank == unset
    assert Settings(_env_file=None, recoverai_operator_token=OPERATOR).recoverai_operator_token.get_secret_value() == OPERATOR
    assert OPERATOR not in repr(Settings(_env_file=None, recoverai_operator_token=OPERATOR))  # SecretStr never prints


# ------------------------------------------------------------------ guarded dispatch
def test_valid_operator_dispatch_sends_exactly_one_provider_request(opc, odb, phone, voice_invoice):
    r = op_dispatch(opc, voice_invoice.id, language_code="kn-IN")
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["state"] == "ACCEPTED" and body["reused"] is False and body["answered_confirmed"] is False
    assert body["language_code"] == "kn-IN" and body["destination_masked"] == "+91******0001"
    assert phone.calls == 1
    sent = phone.last_body()
    assert sent["phone_numbers"] == [OUT_DEST] and sent["recording_disclosure"] is True and "metadata" not in sent
    (call,) = rows(odb)
    assert call.state == "ACCEPTED" and call.language_code == "kn-IN" and call.room_name == body["room_name"]
    assert r.headers["cache-control"] == "no-store"


def test_responses_never_contain_secrets_or_the_full_number(opc, voice_invoice):
    ok = op_dispatch(opc, voice_invoice.id)
    bad = op_dispatch(opc, voice_invoice.id, token="nope")
    status = opc.get(f"/api/outbound/calls/{ok.json()['outbound_call_id']}")
    ready = opc.get("/api/outbound/readiness")
    for resp in (ok, bad, status, ready):
        for secret in SECRETS:
            assert secret not in resp.text, secret
        assert OUT_DEST not in resp.text


def test_dispatch_disabled_allowlist_and_config_gates_still_apply(opc, odb, phone, voice_invoice):
    st = opc.app.state.settings
    st.heykoala_outbound_enabled = False
    r = op_dispatch(opc, voice_invoice.id)
    assert r.status_code == 403 and r.json()["error"]["code"] == "OUTBOUND_DISABLED"
    st.heykoala_outbound_enabled = True
    r = op_dispatch(opc, voice_invoice.id, dest=OUT_DEST_2)
    assert r.status_code == 403 and r.json()["error"]["code"] == "DESTINATION_NOT_ALLOWED"
    st.heykoala_from_number = None
    r = op_dispatch(opc, voice_invoice.id)
    assert r.status_code == 503 and r.json()["error"]["code"] == "OUTBOUND_CONFIG_MISSING"
    assert phone.calls == 0 and rows(odb) == []


def test_invoice_eligibility_and_confirmation_still_apply(opc, phone, make_invoice, voice_invoice):
    paid = make_invoice(amount_paise=1000, payment_status="PAID", paid_amount_paise=1000)
    r = op_dispatch(opc, paid.id)
    assert r.status_code == 409 and r.json()["error"]["code"] == "INVOICE_NOT_ELIGIBLE_FOR_VOICE"
    assert op_dispatch(opc, voice_invoice.id, confirm=False).status_code == 422
    assert op_dispatch(opc, "nope").status_code == 404
    assert phone.calls == 0


def test_replay_never_sends_a_second_request(opc, odb, phone, voice_invoice):
    key = new_key()
    first, again = op_dispatch(opc, voice_invoice.id, key=key), op_dispatch(opc, voice_invoice.id, key=key)
    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json()["reused"] is True and again.json()["outbound_call_id"] == first.json()["outbound_call_id"]
    assert phone.calls == 1 and len(rows(odb)) == 1


def test_concurrent_same_key_requests_send_one_provider_request(opc, odb, phone, voice_invoice):
    key, n = new_key(), 5
    barrier = threading.Barrier(n)

    def attempt(_):
        barrier.wait()
        return op_dispatch(opc, voice_invoice.id, key=key).status_code

    with ThreadPoolExecutor(n) as pool:
        codes = list(pool.map(attempt, range(n)))
    assert phone.calls == 1 and codes.count(201) == 1 and set(codes) <= {200, 201, 409, 503}, codes


@pytest.mark.parametrize("mode,http,code,state", [
    ("success_false", 502, "OUTBOUND_CALL_FAILED", "FAILED"),
    ("status:401", 502, "HEYKOALA_AUTHENTICATION_FAILED", "FAILED"),
    ("status:500", 503, "HEYKOALA_UNAVAILABLE", "OUTCOME_UNKNOWN"),
    ("timeout", 504, "HEYKOALA_TIMEOUT", "OUTCOME_UNKNOWN"),
])
def test_provider_failures_are_reported_honestly_and_never_retried(opc, odb, phone, voice_invoice, mode, http, code, state):
    phone.mode = mode
    key = new_key()
    r = op_dispatch(opc, voice_invoice.id, key=key)
    assert r.status_code == http and r.json()["error"]["code"] == code
    assert r.json()["error"]["details"]["state"] == state
    assert phone.calls == 1 and "PROVIDER-RAW" not in r.text
    phone.mode = "ok"
    again = op_dispatch(opc, voice_invoice.id, key=key)  # reconciling with the same key never re-dials
    assert again.status_code == 200 and again.json()["state"] == state and phone.calls == 1


# ------------------------------------------------------------------ readiness
def test_readiness_reports_safe_facts_only(opc):
    r = opc.get("/api/outbound/readiness")
    assert r.status_code == 200
    body = r.json()
    assert body == {"outbound_enabled": True, "provider_settings_complete": True, "caller_id_configured": True,
                    "caller_id": OUT_FROM, "recording_disclosure_enabled": True, "operator_token_configured": True,
                    "ready": True}
    assert not any(s in r.text for s in SECRETS) and "allowed_numbers" not in r.text and OUT_DEST not in r.text


@pytest.mark.parametrize("change,field,value", [
    ({"recoverai_operator_token": None}, "operator_token_configured", False),
    ({"heykoala_outbound_enabled": False}, "outbound_enabled", False),
    ({"heykoala_from_number": None}, "caller_id_configured", False),
    ({"heykoala_sip_trunk_id": None}, "provider_settings_complete", False),
    ({"heykoala_outbound_allowed_numbers": []}, "provider_settings_complete", False),
    ({"heykoala_outbound_recording_disclosure": False}, "recording_disclosure_enabled", False),
])
def test_readiness_reflects_configuration_and_is_never_ready_when_incomplete(opc, change, field, value):
    for k, v in change.items():
        setattr(opc.app.state.settings, k, v)
    body = opc.get("/api/outbound/readiness").json()
    assert body[field] is value
    if field != "recording_disclosure_enabled":
        assert body["ready"] is False
    if field == "caller_id_configured":
        assert body["caller_id"] is None


def test_readiness_needs_no_credentials(oclient):
    assert oclient.get("/api/outbound/readiness").status_code == 200
    assert oclient.get("/api/outbound/readiness").json()["operator_token_configured"] is False

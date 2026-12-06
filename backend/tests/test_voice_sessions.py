import logging
import re
import uuid

import pytest
from sqlalchemy import select, text

from app.database.models import ActivityLog, Invoice, VoiceSession
from tests.conftest import (
    AGENT_SECRET, EVENTS_SECRET, FAKE_TOKEN, PUBLIC_URL, TEST_API_KEY, create_voice_session, new_key,
)


def sessions(vdb):
    vdb.expire_all()
    return vdb.scalars(select(VoiceSession)).all()


def test_creates_session_and_calls_provider_correctly(vclient, provider, voice_invoice, vdb):
    r = create_voice_session(vclient, voice_invoice.id, participant_name="Test Person")
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "READY" and body["provider"] == "HEYKOALA"
    assert body["token"] == FAKE_TOKEN
    assert body["room_name"] == "webcall-heykoala-test-1" and body["agent_name"] == "TEST_AGENT"
    assert body["participant_name"] == "Test Person"
    assert body["participant_identity"].startswith("recoverai-user-")
    uuid.UUID(body["participant_identity"].removeprefix("recoverai-user-"))
    assert body["created_at"].endswith("Z")
    assert r.headers["cache-control"].startswith("no-store")

    assert len(provider.requests) == 1
    req = provider.requests[0]
    assert str(req.url) == "https://worker.heykoala.ai/webCall" and req.method == "POST"
    assert req.headers["x-api-key"] == TEST_API_KEY
    assert req.headers["content-type"] == "application/json"
    sent = provider.last_body
    assert set(sent) == {"participant_name", "participant_identity", "webhook_url", "metadata",
                         "noise_cancellation", "noise_cancellation_provider", "noise_cancellation_level"}
    assert sent["participant_identity"] == body["participant_identity"]
    assert sent["webhook_url"] == f"{PUBLIC_URL}/api/voice/agent-config/{AGENT_SECRET}"
    assert sent["webhook_url"].startswith("https://") and "?" not in sent["webhook_url"]
    assert sent["noise_cancellation"] is True
    assert sent["noise_cancellation_provider"] == "krisp_viva" and sent["noise_cancellation_level"] == 75
    assert sent["metadata"] == {
        "session_id": body["session_id"], "invoice_id": voice_invoice.id, "invoice_number": "INV-9001",
        "customer_name": "ABC Foods Pvt. Ltd.", "amount_inr": "125000.00",
        "balance_due_inr": "100000.00", "due_date": "2026-11-21",
    }
    assert "private@example.com" not in str(sent) and "+919999999999" not in str(sent)

    (row,) = sessions(vdb)
    assert row.id == body["session_id"] and row.status == "READY" and row.room_name == body["room_name"]
    assert row.invoice_id == voice_invoice.id and row.client_request_id.startswith("test-idem-key")


def test_token_never_persisted_or_logged(vclient, voice_invoice, vdb, caplog):
    caplog.set_level(logging.DEBUG)
    r = create_voice_session(vclient, voice_invoice.id)
    assert r.json()["token"] == FAKE_TOKEN
    # every text value in every table
    for (table,) in vdb.execute(text("SELECT name FROM sqlite_master WHERE type='table'")).all():
        for row in vdb.execute(text(f'SELECT * FROM "{table}"')).all():
            assert FAKE_TOKEN not in str(row) and TEST_API_KEY not in str(row), table
    assert FAKE_TOKEN not in caplog.text and TEST_API_KEY not in caplog.text
    assert AGENT_SECRET not in caplog.text and EVENTS_SECRET not in caplog.text
    assert vclient.get(f"/api/voice/sessions/{r.json()['session_id']}").json().get("token") is None


def test_activity_recorded_without_secrets(vclient, voice_invoice, vdb):
    sid = create_voice_session(vclient, voice_invoice.id).json()["session_id"]
    tl = vclient.get(f"/api/invoices/{voice_invoice.id}/timeline").json()["items"]
    ev = [e for e in tl if e["event_type"] == "VOICE_SESSION_CREATED"]
    assert len(ev) == 1 and ev[0]["metadata"]["voice_session_id"] == sid
    assert FAKE_TOKEN not in str(tl)


def test_unique_identities(vclient, voice_invoice):
    a = create_voice_session(vclient, voice_invoice.id).json()
    b = create_voice_session(vclient, voice_invoice.id).json()
    assert a["participant_identity"] != b["participant_identity"] and a["session_id"] != b["session_id"]


def test_unknown_invoice_404(vclient, provider):
    r = create_voice_session(vclient, "no-such-invoice")
    assert r.status_code == 404 and r.json()["error"]["code"] == "INVOICE_NOT_FOUND"
    assert provider.requests == []


@pytest.mark.parametrize("fields", [
    dict(payment_status="PAID", paid_amount_paise=1000),
    dict(payment_status="CANCELLED"),
])
def test_ineligible_invoices_rejected(vclient, provider, make_invoice, fields):
    inv = make_invoice(amount_paise=1000, **fields)
    r = create_voice_session(vclient, inv.id)
    assert r.status_code == 409 and r.json()["error"]["code"] == "INVOICE_NOT_ELIGIBLE_FOR_VOICE"
    assert provider.requests == []


def test_not_yet_due_invoice_is_allowed(vclient, make_invoice):
    from datetime import date
    inv = make_invoice(due_date=date(2027, 1, 1))
    assert create_voice_session(vclient, inv.id).status_code == 201


def test_missing_credentials_safe_error(settings, make_invoice):
    from fastapi.testclient import TestClient
    from app.main import create_app

    with TestClient(create_app(settings)) as c:  # no voice config at all
        r = c.post("/api/voice/sessions", json={"invoice_id": "x"}, headers={"Idempotency-Key": new_key()})
    err = r.json()["error"]
    assert r.status_code == 503 and err["code"] == "HEYKOALA_CONFIG_MISSING"
    assert set(err["details"]["missing_settings"]) == {
        "HEYKOALA_API_KEY", "PUBLIC_BASE_URL", "HEYKOALA_AGENT_CONFIG_SECRET", "HEYKOALA_EVENTS_SECRET"}


def test_idempotency_key_required_and_validated(vclient, voice_invoice):
    r = vclient.post("/api/voice/sessions", json={"invoice_id": voice_invoice.id})
    assert r.status_code == 422 and r.json()["error"]["code"] == "VOICE_SESSION_INVALID"
    r = create_voice_session(vclient, voice_invoice.id, key="short")
    assert r.status_code == 422


def test_invalid_request_bodies(vclient, voice_invoice):
    h = {"Idempotency-Key": new_key()}
    assert vclient.post("/api/voice/sessions", json={}, headers=h).status_code == 422
    assert vclient.post("/api/voice/sessions", json={"invoice_id": voice_invoice.id, "participant_identity": "x"},
                        headers=h).status_code == 422  # frontend cannot dictate identity
    assert vclient.post("/api/voice/sessions", json={"invoice_id": voice_invoice.id, "customer_name": "x"},
                        headers=h).status_code == 422  # cannot inject invoice metadata


def test_default_participant_name(vclient, voice_invoice):
    assert create_voice_session(vclient, voice_invoice.id).json()["participant_name"] == "RecoverAI Demo Participant"


@pytest.mark.parametrize("mode", ["bad_json", "missing_token", "wrong_identity", "list_body"])
def test_invalid_provider_response(vclient, provider, voice_invoice, vdb, mode):
    provider.mode = mode
    r = create_voice_session(vclient, voice_invoice.id)
    assert r.status_code == 502 and r.json()["error"]["code"] == "HEYKOALA_INVALID_RESPONSE"
    assert FAKE_TOKEN not in r.text
    (row,) = sessions(vdb)
    assert row.status == "FAILED" and row.failure_code == "HEYKOALA_INVALID_RESPONSE"


@pytest.mark.parametrize("code,http,err", [
    (401, 502, "HEYKOALA_AUTHENTICATION_FAILED"), (403, 502, "HEYKOALA_AUTHENTICATION_FAILED"),
    (400, 502, "HEYKOALA_REQUEST_REJECTED"), (422, 502, "HEYKOALA_REQUEST_REJECTED"),
    (429, 503, "HEYKOALA_UNAVAILABLE"), (500, 503, "HEYKOALA_UNAVAILABLE"), (503, 503, "HEYKOALA_UNAVAILABLE"),
])
def test_provider_http_errors(vclient, provider, voice_invoice, vdb, code, http, err):
    provider.mode = f"status:{code}"
    r = create_voice_session(vclient, voice_invoice.id)
    assert r.status_code == http and r.json()["error"]["code"] == err
    assert "PROVIDER-SECRET-DETAIL" not in r.text and FAKE_TOKEN not in r.text and TEST_API_KEY not in r.text
    (row,) = sessions(vdb)
    assert row.status == "FAILED" and row.failure_code == err
    assert "PROVIDER-SECRET-DETAIL" not in (row.failure_message or "")
    assert len(provider.requests) == 1  # never retried


def test_timeout_marks_creation_unknown_and_is_not_retried(vclient, provider, voice_invoice, vdb):
    provider.mode = "timeout"
    key = new_key()
    r = create_voice_session(vclient, voice_invoice.id, key=key)
    assert r.status_code == 504 and r.json()["error"]["code"] == "HEYKOALA_TIMEOUT"
    assert len(provider.requests) == 1
    (row,) = sessions(vdb)
    assert row.status == "CREATION_UNKNOWN" and row.failure_code == "HEYKOALA_TIMEOUT"
    # Replaying the same key must not dispatch a second provider request.
    provider.mode = "ok"
    again = create_voice_session(vclient, voice_invoice.id, key=key)
    assert again.status_code == 409 and again.json()["error"]["code"] == "VOICE_SESSION_ALREADY_CREATED"
    assert again.json()["error"]["details"]["status"] == "CREATION_UNKNOWN"
    assert len(provider.requests) == 1
    kinds = [a.event_type for a in vdb.scalars(select(ActivityLog))]
    assert kinds.count("VOICE_SESSION_FAILED") == 1


def test_read_error_is_unknown_connect_error_is_failed(vclient, provider, voice_invoice, vdb):
    provider.mode = "read_error"
    assert create_voice_session(vclient, voice_invoice.id).status_code == 502
    provider.mode = "connect_error"
    r = create_voice_session(vclient, voice_invoice.id)
    assert r.status_code == 503 and r.json()["error"]["code"] == "HEYKOALA_UNAVAILABLE"
    assert sorted(s.status for s in sessions(vdb)) == ["CREATION_UNKNOWN", "FAILED"]


def test_duplicate_idempotency_key_creates_no_second_room(vclient, provider, voice_invoice, vdb):
    key = new_key()
    first = create_voice_session(vclient, voice_invoice.id, key=key)
    second = create_voice_session(vclient, voice_invoice.id, key=key)
    assert first.status_code == 201
    assert second.status_code == 409 and second.json()["error"]["code"] == "VOICE_SESSION_ALREADY_CREATED"
    assert second.json()["error"]["details"]["session_id"] == first.json()["session_id"]
    assert FAKE_TOKEN not in second.text  # token is not replayable
    assert len(provider.requests) == 1 and len(sessions(vdb)) == 1


def test_get_session(vclient, voice_session, voice_invoice):
    r = vclient.get(f"/api/voice/sessions/{voice_session['session_id']}")
    body = r.json()
    assert r.status_code == 200
    assert set(body) == {"session_id", "invoice_id", "provider", "room_name", "agent_name", "participant_identity",
                         "participant_name", "status", "started_at", "ended_at", "participant_joined_at",
                         "participant_left_at", "created_at", "updated_at", "failure_code", "failure_message",
                         "language_code"}  # B7: additive field
    assert body["invoice_id"] == voice_invoice.id and body["status"] == "READY"
    assert "token" not in body and FAKE_TOKEN not in r.text
    assert body["created_at"].endswith("Z") and body["started_at"] is None
    miss = vclient.get("/api/voice/sessions/nope")
    assert miss.status_code == 404 and miss.json()["error"]["code"] == "VOICE_SESSION_NOT_FOUND"


def test_oversized_body_rejected(vclient, voice_invoice):
    r = vclient.post("/api/voice/sessions", content=b"x" * 70000,
                     headers={"Idempotency-Key": new_key(), "Content-Type": "application/json"})
    assert r.status_code == 413 and r.json()["error"]["code"] == "REQUEST_TOO_LARGE"


def test_foreign_key_requires_valid_invoice(vdb):
    from sqlalchemy.exc import IntegrityError
    vdb.add(VoiceSession(invoice_id="missing", client_request_id="k-1234567", participant_identity="p1",
                         participant_name="n", status="CREATING"))
    with pytest.raises(IntegrityError):
        vdb.commit()


def test_status_check_constraint(vdb, voice_invoice):
    from sqlalchemy.exc import IntegrityError
    vdb.add(VoiceSession(invoice_id=voice_invoice.id, client_request_id="k-7654321", participant_identity="p2",
                         participant_name="n", status="BOGUS"))
    with pytest.raises(IntegrityError):
        vdb.commit()

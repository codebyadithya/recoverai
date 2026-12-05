import logging
import uuid

import pytest
from sqlalchemy import select

from app.database.models import VoiceSession, VoiceTranscriptEntry


def url(sid):
    return f"/api/voice/sessions/{sid}/transcript"


def entry(**over):
    p = {"client_entry_id": str(uuid.uuid4()), "speaker": "user",
         "text": "We have not received the goods receipt note.", "is_final": True}
    p.update(over)
    return p


def test_final_entry_stored_and_listed(vclient, voice_session):
    sid = voice_session["session_id"]
    r = vclient.post(url(sid), json=entry())
    assert r.status_code == 201
    body = r.json()
    assert body["result"] == "CREATED" and body["entry"]["sequence"] == 1
    assert body["entry"]["created_at"].endswith("Z") and body["entry"]["is_final"] is True
    listing = vclient.get(url(sid)).json()
    assert listing["total"] == 1 and listing["session_id"] == sid
    assert listing["items"][0]["text"] == "We have not received the goods receipt note."
    assert listing["items"][0]["speaker"] == "user"


@pytest.mark.parametrize("text", ["", "   ", "x" * 4001])
def test_invalid_text_rejected(vclient, voice_session, text):
    r = vclient.post(url(voice_session["session_id"]), json=entry(text=text))
    assert r.status_code == 422 and r.json()["error"]["code"] == "VALIDATION_ERROR"
    assert vclient.get(url(voice_session["session_id"])).json()["total"] == 0


@pytest.mark.parametrize("over", [{"speaker": ""}, {"speaker": "a<b>"}, {"speaker": "x" * 51},
                                  {"client_entry_id": "not-a-uuid"}, {"is_final": "maybe"}])
def test_invalid_fields_rejected(vclient, voice_session, over):
    assert vclient.post(url(voice_session["session_id"]), json=entry(**over)).status_code == 422


def test_max_length_accepted(vclient, voice_session):
    assert vclient.post(url(voice_session["session_id"]), json=entry(text="y" * 4000)).status_code == 201


def test_non_final_not_persisted(vclient, voice_session, vdb):
    r = vclient.post(url(voice_session["session_id"]), json=entry(is_final=False))
    assert r.status_code == 200 and r.json() == {"result": "IGNORED_NON_FINAL", "entry": None}
    assert vdb.scalars(select(VoiceTranscriptEntry)).all() == []


def test_unknown_session_404(vclient):
    r = vclient.post(url("nope"), json=entry())
    assert r.status_code == 404 and r.json()["error"]["code"] == "VOICE_SESSION_NOT_FOUND"
    assert vclient.get(url("nope")).status_code == 404


def test_duplicate_client_entry_id_is_idempotent(vclient, voice_session, vdb):
    sid, e = voice_session["session_id"], entry()
    first = vclient.post(url(sid), json=e)
    second = vclient.post(url(sid), json={**e, "text": "changed text must not overwrite"})
    assert first.status_code == 201 and second.status_code == 200
    assert second.json()["result"] == "DUPLICATE" and second.json()["entry"]["id"] == first.json()["entry"]["id"]
    assert second.json()["entry"]["text"] == e["text"]
    assert len(vdb.scalars(select(VoiceTranscriptEntry)).all()) == 1


def test_same_client_entry_id_allowed_in_different_sessions(vclient, voice_session, voice_invoice):
    from tests.conftest import create_voice_session
    other = create_voice_session(vclient, voice_invoice.id).json()
    e = entry()
    assert vclient.post(url(voice_session["session_id"]), json=e).status_code == 201
    assert vclient.post(url(other["session_id"]), json=e).status_code == 201


def test_ordering_and_pagination(vclient, voice_session):
    sid = voice_session["session_id"]
    texts = [f"line {i}" for i in range(7)]
    for t in texts:
        vclient.post(url(sid), json=entry(text=t, speaker="agent" if t.endswith(("1", "3", "5")) else "user"))
    items = vclient.get(url(sid)).json()["items"]
    assert [i["text"] for i in items] == texts and [i["sequence"] for i in items] == list(range(1, 8))
    p = vclient.get(url(sid) + "?limit=3&offset=3").json()
    assert [i["text"] for i in p["items"]] == texts[3:6] and p["total"] == 7
    assert vclient.get(url(sid) + "?limit=0").status_code == 422


def test_session_state_gating(vclient, voice_invoice, vdb, voice_session):
    s = vdb.get(VoiceSession, voice_session["session_id"])
    s.status = "ENDED"; vdb.commit()
    assert vclient.post(url(s.id), json=entry()).status_code == 201  # late final entries still accepted
    s.status = "FAILED"; vdb.commit()
    r = vclient.post(url(s.id), json=entry())
    assert r.status_code == 409 and r.json()["error"]["code"] == "TRANSCRIPT_INVALID"


def test_transcript_text_not_logged(vclient, voice_session, caplog):
    caplog.set_level(logging.DEBUG)
    secret_text = "my confidential sentence about PO-77123"
    vclient.post(url(voice_session["session_id"]), json=entry(text=secret_text))
    vclient.post(url(voice_session["session_id"]), json=entry(text=secret_text))
    assert "PO-77123" not in caplog.text and "confidential" not in caplog.text


def test_transcript_not_in_activity_timeline(vclient, voice_session, voice_invoice):
    vclient.post(url(voice_session["session_id"]), json=entry(text="private words"))
    assert "private words" not in str(vclient.get(f"/api/invoices/{voice_invoice.id}/timeline").json())

from sqlalchemy import select

from app.database.models import ActivityLog, VoiceEvent, VoiceSession
from tests.conftest import EVENTS_SECRET, create_voice_session

URL = f"/api/voice/events/{EVENTS_SECRET}"
# NOTE: field names other than room_name are ASSUMED (unverified); see voice_event_service.


def ev(session, event_type, identity=None, **extra):
    p = {"room_name": session["room_name"], "event_type": event_type}
    if identity is not None:
        p["participant_identity"] = identity
    p.update(extra)
    return p


def post(client, payload):
    return client.post(URL, json=payload)


def row(vdb, session):
    vdb.expire_all()
    return vdb.get(VoiceSession, session["session_id"])


def kinds(vdb, invoice_id):
    vdb.expire_all()
    return [a.event_type for a in vdb.scalars(select(ActivityLog).where(ActivityLog.invoice_id == invoice_id))]


def test_room_started_activates(vclient, voice_session, voice_invoice, vdb):
    r = post(vclient, ev(voice_session, "room_started", timestamp="2026-12-05T06:00:00Z"))
    assert r.status_code == 200 and r.json() == {"status": "processed"}
    s = row(vdb, voice_session)
    assert s.status == "ACTIVE" and s.started_at.isoformat().startswith("2026-12-05T06:00:00")
    assert s.last_event_at is not None
    assert kinds(vdb, voice_invoice.id).count("VOICE_SESSION_STARTED") == 1


def test_room_finished_ends_and_keeps_first_ended_at(vclient, voice_session, voice_invoice, vdb):
    post(vclient, ev(voice_session, "room_started", timestamp="2026-12-05T06:00:00Z"))
    post(vclient, ev(voice_session, "room_finished", timestamp="2026-12-05T06:10:00Z"))
    s = row(vdb, voice_session)
    assert s.status == "ENDED" and s.ended_at.minute == 10
    post(vclient, ev(voice_session, "room_finished", timestamp="2026-12-05T06:20:00Z"))  # later, different event
    assert row(vdb, voice_session).ended_at.minute == 10
    assert kinds(vdb, voice_invoice.id).count("VOICE_SESSION_ENDED") == 1
    got = vclient.get(f"/api/voice/sessions/{voice_session['session_id']}").json()
    assert got["status"] == "ENDED" and got["ended_at"].endswith("Z")


def test_participant_joined_and_left(vclient, voice_session, vdb):
    me = voice_session["participant_identity"]
    post(vclient, ev(voice_session, "participant_joined", "agent-bot", timestamp="2026-12-05T06:00:00Z"))
    s = row(vdb, voice_session)
    assert s.participant_joined_at is None and s.status == "READY"  # someone else (the agent) joined
    post(vclient, ev(voice_session, "participant_joined", me, timestamp="2026-12-05T06:01:00Z"))
    s = row(vdb, voice_session)
    assert s.status == "ACTIVE" and s.participant_joined_at.minute == 1
    post(vclient, ev(voice_session, "participant_left", me, timestamp="2026-12-05T06:05:00Z"))
    s = row(vdb, voice_session)
    assert s.participant_left_at.minute == 5 and s.status == "ACTIVE"  # room not ended by a leave
    assert vdb.scalars(select(VoiceEvent)).all().__len__() == 3


def test_duplicate_event_deduplicated_without_second_activity(vclient, voice_session, voice_invoice, vdb):
    payload = ev(voice_session, "room_started", timestamp="2026-12-05T06:00:00Z")
    assert post(vclient, payload).json()["status"] == "processed"
    for _ in range(3):
        r = post(vclient, payload)
        assert r.status_code == 200 and r.json() == {"status": "duplicate"}
    assert len(vdb.scalars(select(VoiceEvent)).all()) == 1
    assert kinds(vdb, voice_invoice.id).count("VOICE_SESSION_STARTED") == 1


def test_event_id_used_for_dedup_when_present(vclient, voice_session, vdb):
    a = post(vclient, ev(voice_session, "room_started", event_id="evt-1", timestamp="2026-12-05T06:00:00Z"))
    b = post(vclient, ev(voice_session, "room_started", event_id="evt-1", timestamp="2026-12-05T06:30:00Z"))
    c = post(vclient, ev(voice_session, "room_started", event_id="evt-2"))
    assert [x.json()["status"] for x in (a, b, c)] == ["processed", "duplicate", "processed"]
    stored = vdb.scalars(select(VoiceEvent).order_by(VoiceEvent.received_at)).all()
    assert [e.provider_event_id for e in stored] == ["evt-1", "evt-2"]


def test_out_of_order_does_not_regress_status(vclient, voice_session, vdb):
    post(vclient, ev(voice_session, "room_finished", timestamp="2026-12-05T06:10:00Z"))
    post(vclient, ev(voice_session, "room_started", timestamp="2026-12-05T06:00:00Z"))
    post(vclient, ev(voice_session, "participant_joined", voice_session["participant_identity"],
                     timestamp="2026-12-05T06:01:00Z"))
    s = row(vdb, voice_session)
    assert s.status == "ENDED" and s.started_at is not None and s.ended_at.minute == 10


def test_unknown_room_stored_unmatched_and_reconciled_later(vclient, provider, voice_invoice, vdb):
    # Event for a room we have not yet matched (e.g. arrives before /webCall response is stored).
    r = post(vclient, {"room_name": "webcall-heykoala-test-1", "event_type": "room_started",
                       "timestamp": "2026-12-05T06:00:00Z"})
    assert r.json() == {"status": "unmatched"}
    (stored,) = vdb.scalars(select(VoiceEvent)).all()
    assert stored.voice_session_id is None
    assert vdb.scalars(select(VoiceSession)).all() == []  # nothing else corrupted
    s = create_voice_session(vclient, voice_invoice.id).json()  # provider mock names room ...-test-1
    # already ACTIVE: the earlier room_started was reconciled before the response was built
    assert s["room_name"] == "webcall-heykoala-test-1" and s["status"] == "ACTIVE"
    got = row(vdb, s)
    assert got.status == "ACTIVE" and got.started_at is not None
    vdb.expire_all()
    assert vdb.scalars(select(VoiceEvent)).one().voice_session_id == got.id


def test_event_for_unknown_room_does_not_touch_other_sessions(vclient, voice_session, vdb):
    post(vclient, {"room_name": "some-other-room", "event_type": "room_finished"})
    assert row(vdb, voice_session).status == "READY"


def test_invalid_events_rejected(vclient, voice_session):
    r = post(vclient, ev(voice_session, "room_exploded"))
    assert r.status_code == 422 and r.json()["error"]["code"] == "UNKNOWN_VOICE_EVENT"
    for bad in ({"event_type": "room_started"}, {"room_name": "", "event_type": "room_started"},
                {"room_name": 5, "event_type": "room_started"}, ["x"]):
        r = post(vclient, bad)
        assert r.status_code == 422 and r.json()["error"]["code"] in ("CALLBACK_INVALID_PAYLOAD", "UNKNOWN_VOICE_EVENT")
    r = vclient.post(URL, content=b"{oops", headers={"Content-Type": "application/json"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "CALLBACK_INVALID_PAYLOAD"


def test_invalid_secret_rejected(vclient, voice_session, vdb):
    for bad in ("nope", EVENTS_SECRET + "x"):
        r = vclient.post(f"/api/voice/events/{bad}", json=ev(voice_session, "room_started"))
        assert r.status_code == 404 and r.json()["error"]["code"] == "CALLBACK_AUTHENTICATION_FAILED"
    assert vdb.scalars(select(VoiceEvent)).all() == []
    assert row(vdb, voice_session).status == "READY"


def test_sensitive_payload_fields_not_stored(vclient, voice_session, vdb):
    post(vclient, ev(voice_session, "room_started", token="SECRET-TOKEN-VALUE", api_key="K", note="x" * 500,
                     nested={"authorization": "Bearer abc", "ok": 1}))
    (e,) = vdb.scalars(select(VoiceEvent)).all()
    dumped = str(e.payload_metadata)
    assert "SECRET-TOKEN-VALUE" not in dumped and "Bearer" not in dumped and "api_key" not in dumped
    assert len(e.payload_metadata["note"]) <= 200 and e.payload_metadata["nested"] == {"ok": 1}


def test_activity_visible_in_timeline(vclient, voice_session, voice_invoice):
    post(vclient, ev(voice_session, "room_started"))
    post(vclient, ev(voice_session, "room_finished"))
    types = [e["event_type"] for e in vclient.get(f"/api/invoices/{voice_invoice.id}/timeline").json()["items"]]
    assert types[:3] == ["VOICE_SESSION_ENDED", "VOICE_SESSION_STARTED", "VOICE_SESSION_CREATED"]

"""Concurrency, rollback and webhook-reliability tests."""
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from app.database.models import ActivityLog, AnalysisReview, ResolutionTask, VoiceEvent, VoiceSession
from app.services import review_service, voice_event_service
from tests.b5_helpers import make_analysis, review
from tests.conftest import EVENTS_SECRET, new_key

EV_URL = f"/api/voice/events/{EVENTS_SECRET}"


def kinds(db, invoice_id):
    db.expire_all()
    return [a.event_type for a in db.scalars(select(ActivityLog).where(ActivityLog.invoice_id == invoice_id))]


# ------------------------------------------------------------------ concurrency
def test_concurrent_approvals_create_exactly_one_task(aclient, adb, fake_model, voice_invoice):
    aid = make_analysis(aclient, fake_model, voice_invoice.id)["analysis_id"]
    n = 6
    barrier = threading.Barrier(n)

    def attempt(_):
        barrier.wait()
        return review(aclient, aid, comment="concurrent approval attempt").status_code

    with ThreadPoolExecutor(n) as pool:
        codes = list(pool.map(attempt, range(n)))
    assert codes.count(201) == 1, codes
    assert set(codes) <= {201, 409, 503}, codes  # losers are refused; none create anything
    adb.expire_all()
    assert len(adb.scalars(select(ResolutionTask)).all()) == 1
    assert [r.status for r in adb.scalars(select(AnalysisReview))] == ["APPROVED"]
    assert kinds(adb, voice_invoice.id).count("RESOLUTION_TASK_CREATED") == 1


def test_concurrent_same_key_requests_collapse_to_one_result(aclient, adb, fake_model, voice_invoice):
    aid = make_analysis(aclient, fake_model, voice_invoice.id)["analysis_id"]
    key, n = new_key(), 5
    barrier = threading.Barrier(n)

    def attempt(_):
        barrier.wait()
        return review(aclient, aid, key=key, comment="same key concurrent attempt").status_code

    with ThreadPoolExecutor(n) as pool:
        codes = list(pool.map(attempt, range(n)))
    assert codes.count(201) == 1 and set(codes) <= {200, 201, 409, 503}, codes
    adb.expire_all()
    assert len(adb.scalars(select(ResolutionTask)).all()) == 1


def test_database_unique_indexes_are_the_last_line_of_defence(adb, aclient, fake_model, voice_invoice):
    """Even if app-level checks were bypassed, the DB refuses a second task / second terminal decision."""
    from sqlalchemy.exc import IntegrityError
    aid = make_analysis(aclient, fake_model, voice_invoice.id)["analysis_id"]
    r = review(aclient, aid, comment="approved after checking the record")
    review_id = r.json()["review_id"]
    adb.add(ResolutionTask(invoice_id=voice_invoice.id, title="dup", task_type="MANUAL_REVIEW", priority="LOW",
                           status="OPEN", analysis_id=aid))
    with pytest.raises(IntegrityError):
        adb.commit()
    adb.rollback()
    adb.add(ResolutionTask(invoice_id=voice_invoice.id, title="dup2", task_type="MANUAL_REVIEW", priority="LOW",
                           status="OPEN", review_id=review_id))
    with pytest.raises(IntegrityError):
        adb.commit()
    adb.rollback()
    adb.add(AnalysisReview(analysis_id=aid, invoice_id=voice_invoice.id, decision="REJECT", status="REJECTED",
                           idempotency_key="direct-insert-0001", policy_version="1", policy_status="ALLOWED",
                           policy_snapshot={}))
    with pytest.raises(IntegrityError):
        adb.commit()


# ------------------------------------------------------------------ transaction rollback
def test_failure_mid_transaction_rolls_back_everything_and_key_stays_usable(
        aclient, adb, fake_model, voice_invoice, monkeypatch):
    aid = make_analysis(aclient, fake_model, voice_invoice.id)["analysis_id"]
    real = review_service.repo.add_activity

    def boom(db, invoice_id, event_type, *a, **kw):
        if event_type == "RESOLUTION_TASK_CREATED":
            raise OperationalError("INSERT", {}, Exception("simulated database failure"))
        return real(db, invoice_id, event_type, *a, **kw)

    monkeypatch.setattr(review_service.repo, "add_activity", boom)
    key = new_key()
    r = review(aclient, aid, key=key, comment="approval that will fail midway")
    assert r.status_code == 503 and r.json()["error"]["code"] == "DATABASE_ERROR"
    assert "simulated" not in r.text
    adb.expire_all()
    assert adb.scalars(select(ResolutionTask)).all() == []  # no task
    assert adb.scalars(select(AnalysisReview)).all() == []  # no review row
    k = kinds(adb, voice_invoice.id)
    for ev in ("RESOLUTION_TASK_CREATED", "REVIEW_APPROVED", "POLICY_EVALUATED"):
        assert ev not in k, ev  # no false success event, nothing half-written
    # the same key is still free: a retry succeeds
    monkeypatch.setattr(review_service.repo, "add_activity", real)
    ok = review(aclient, aid, key=key, comment="approval retried successfully")
    assert ok.status_code == 201 and ok.json()["reused"] is False
    assert len(adb.scalars(select(ResolutionTask)).all()) == 1


# ------------------------------------------------------------------ webhooks
def event(session, event_type, **extra):
    return {"room_name": session["room_name"], "event_type": event_type, **extra}


def test_duplicate_webhook_is_audited_but_has_no_business_effect(aclient, adb, voice_session, voice_invoice, fake_model):
    payload = event(voice_session, "room_started", timestamp="2026-12-05T06:00:00Z")
    assert aclient.post(EV_URL, json=payload).json() == {"status": "processed"}
    for _ in range(3):
        assert aclient.post(EV_URL, json=payload).json() == {"status": "duplicate"}
    k = kinds(adb, voice_invoice.id)
    assert k.count("VOICE_SESSION_STARTED") == 1 and k.count("WEBHOOK_DUPLICATE_IGNORED") == 3
    assert len(adb.scalars(select(VoiceEvent)).all()) == 1
    assert fake_model.calls == 0  # webhooks never trigger analysis
    assert adb.scalars(select(ResolutionTask)).all() == [] and adb.scalars(select(AnalysisReview)).all() == []


def test_terminal_session_is_protected_from_late_events(aclient, adb, voice_session):
    me = voice_session["participant_identity"]
    aclient.post(EV_URL, json=event(voice_session, "room_finished", timestamp="2026-12-05T06:10:00Z"))
    for et, extra in (("room_started", {"timestamp": "2026-12-05T06:00:00Z"}),
                      ("participant_joined", {"participant_identity": me, "timestamp": "2026-12-05T06:01:00Z"})):
        assert aclient.post(EV_URL, json=event(voice_session, et, **extra)).status_code == 200
    adb.expire_all()
    s = adb.get(VoiceSession, voice_session["session_id"])
    assert s.status == "ENDED" and s.ended_at.minute == 10


def test_processing_failure_rolls_back_and_a_retry_succeeds(aclient, adb, voice_session, voice_invoice, monkeypatch):
    payload = event(voice_session, "room_started", timestamp="2026-12-05T06:00:00Z")
    real = voice_event_service._apply

    def failing(*a, **kw):
        raise OperationalError("UPDATE", {}, Exception("simulated"))

    monkeypatch.setattr(voice_event_service, "_apply", failing)
    r = aclient.post(EV_URL, json=payload)
    assert r.status_code == 503 and "simulated" not in r.text
    adb.expire_all()
    assert adb.scalars(select(VoiceEvent)).all() == []  # NOT marked processed
    assert adb.get(VoiceSession, voice_session["session_id"]).status == "READY"
    k = kinds(adb, voice_invoice.id)
    assert "WEBHOOK_PROCESSING_FAILED" in k and "VOICE_SESSION_STARTED" not in k
    monkeypatch.setattr(voice_event_service, "_apply", real)
    assert aclient.post(EV_URL, json=payload).json() == {"status": "processed"}  # provider retry works
    adb.expire_all()
    assert adb.get(VoiceSession, voice_session["session_id"]).status == "ACTIVE"
    assert kinds(adb, voice_invoice.id).count("VOICE_SESSION_STARTED") == 1


def test_malformed_and_unauthenticated_events_change_nothing(aclient, adb, voice_session, voice_invoice):
    before = kinds(adb, voice_invoice.id)
    for bad in ({"room_name": voice_session["room_name"]}, {"event_type": "room_started"},
                {"room_name": voice_session["room_name"], "event_type": "nope"}, ["x"]):
        assert aclient.post(EV_URL, json=bad).status_code == 422
    assert aclient.post("/api/voice/events/wrong-secret", json=event(voice_session, "room_started")).status_code == 404
    adb.expire_all()
    assert kinds(adb, voice_invoice.id) == before and adb.scalars(select(VoiceEvent)).all() == []
    assert adb.get(VoiceSession, voice_session["session_id"]).status == "READY"


def test_unknown_room_is_stored_not_applied(aclient, adb, voice_session):
    r = aclient.post(EV_URL, json={"room_name": "some-other-room", "event_type": "room_finished"})
    assert r.json() == {"status": "unmatched"}
    adb.expire_all()
    assert adb.get(VoiceSession, voice_session["session_id"]).status == "READY"

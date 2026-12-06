"""SYNTHETIC_MODEL_SMOKE_TEST: exercises the REAL ForgeX model gateway with synthetic data.

* Needs FORGEX_MODEL_API_KEY in backend/.env (or the environment). Without it the script
  exits with code 2 and makes no network call.
* Uses an isolated temporary SQLite database and an explicitly synthetic ENDED voice-session
  fixture. It never touches the normal/demo database and is NOT a Hey Koala session, so it
  proves nothing about the Hey Koala integration.
* Makes exactly ONE model request (budget-conscious). Prints only a concise result; never
  prints the API key, the prompt or the transcript.

Run from the backend directory:
    python scripts/smoke_test_bedrock_analysis.py
"""
import sys
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import Settings  # noqa: E402
from app.database.connection import create_db_engine, create_session_factory, init_db  # noqa: E402
from app.database.models import Invoice, VoiceSession, VoiceTranscriptEntry  # noqa: E402
from app.services import analysis_service  # noqa: E402

LABEL = "SYNTHETIC_MODEL_SMOKE_TEST"
TRANSCRIPT = [
    ("agent", "Hello, I am RecoverAI's AI assistant. May I ask about invoice SYNTH-0001?"),
    ("user", "We have received the goods, but our accounts department has not received the goods "
             "receipt note. We cannot process payment until it is submitted."),
]


def main() -> int:
    settings = Settings()
    if settings.forgex_model_api_key is None:
        print(f"[{LABEL}] BLOCKED: FORGEX_MODEL_API_KEY is not configured. Add it to backend/.env. "
              "No request was made.")
        return 2

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        engine = create_db_engine(f"sqlite:///{(Path(tmp) / 'synthetic_smoke.db').as_posix()}")
        init_db(engine)
        db = create_session_factory(engine)()
        try:
            invoice = Invoice(
                invoice_number="SYNTH-0001", customer_name="Synthetic Foods Pvt. Ltd. (FICTIONAL)",
                amount_paise=12500000, paid_amount_paise=0, invoice_date=date(2026, 11, 1),
                due_date=date(2026, 11, 21), payment_status="UNPAID", workflow_status="NOT_STARTED",
                source="MANUAL", is_demo=True,
            )
            db.add(invoice)
            db.flush()
            session = VoiceSession(
                invoice_id=invoice.id, client_request_id=f"{LABEL.lower()}-0001", participant_identity=LABEL,
                participant_name=LABEL, status="ENDED", ended_at=datetime.now(timezone.utc),
            )
            db.add(session)
            db.flush()
            for seq, (speaker, text) in enumerate(TRANSCRIPT, start=1):
                db.add(VoiceTranscriptEntry(voice_session_id=session.id, client_entry_id=f"synthetic-{seq}",
                                            sequence=seq, speaker=speaker, text=text, is_final=True))
            db.commit()
            before = (invoice.payment_status, invoice.paid_amount_paise)

            analysis, _ = analysis_service.analyze_session(
                db, settings, session.id, f"{LABEL.lower()}-key-0001", date.today())
            response = analysis_service.to_response(db, analysis, reused=False)
            db.refresh(invoice)
            after = (invoice.payment_status, invoice.paid_amount_paise)
        except Exception as exc:  # report the controlled error code, never request contents
            code = getattr(exc, "code", type(exc).__name__)
            print(f"[{LABEL}] FAILED: {code}")
            return 1
        finally:
            db.close()
            engine.dispose()

    r = response.result
    print(f"[{LABEL}] gateway={response.provider_gateway} requested_model={response.requested_model} "
          f"reported_model={response.model}")
    print(f"[{LABEL}] status={response.status} blocker={r.detected_blocker.value} "
          f"outcome={r.conversation_outcome.value} customer_payment={r.customer_reported_payment_status.value}")
    print(f"[{LABEL}] confidence(model self-assessment)={r.confidence_score} "
          f"human_review={r.human_review_required} triggers={r.human_review_triggers}")
    print(f"[{LABEL}] evidence_items_verified={len(r.evidence)} recommended_action={r.recommended_action_type.value}")
    u = response.usage
    print(f"[{LABEL}] tokens in={u.input_tokens} out={u.output_tokens} total={u.total_tokens} latency_ms={u.latency_ms}")
    print(f"[{LABEL}] invoice ledger unchanged: {before == after} (recorded status {after[0]})")
    return 0 if before == after else 1


if __name__ == "__main__":
    sys.exit(main())

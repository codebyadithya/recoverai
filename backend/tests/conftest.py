import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


@pytest.fixture()
def settings() -> Settings:
    # Isolated temp SQLite file per test; never touches the local dev database.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        yield Settings(
            _env_file=None,
            database_url=f"sqlite:///{(Path(tmp) / 'test.db').as_posix()}",
            app_env="test",
        )


@pytest.fixture()
def client(settings):
    app = create_app(settings)
    with TestClient(app) as c:  # context manager runs the lifespan
        yield c


@pytest.fixture()
def db(client):
    session = client.app.state.session_factory()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def seeded(client):
    r = client.post("/api/invoices/seed")
    assert r.status_code == 200
    return client


from datetime import date, datetime, timezone  # noqa: E402

from app.database.models import Invoice  # noqa: E402

FIXED_NOW = datetime(2026, 12, 5, 6, 0, tzinfo=timezone.utc)  # 11:30 IST, business date 2026-12-05
TODAY = date(2026, 12, 5)


def set_now(client, when: datetime) -> None:
    client.app.state.clock = lambda: when


@pytest.fixture()
def fixed_client(client):
    """Client whose business clock is pinned so tests never depend on the real date."""
    set_now(client, FIXED_NOW)
    return client


@pytest.fixture()
def make_invoice(db):
    counter = {"n": 0}

    def _make(**over) -> Invoice:
        counter["n"] += 1
        fields = dict(
            invoice_number=f"T-{counter['n']:04d}",
            customer_name="Test Customer",
            amount_paise=1_000_000,
            paid_amount_paise=0,
            invoice_date=date(2026, 10, 1),
            due_date=date(2026, 11, 1),
            payment_status="UNPAID",
            workflow_status="NOT_STARTED",
            source="MANUAL",
        )
        fields.update(over)
        inv = Invoice(**fields)
        db.add(inv)
        db.commit()
        return inv

    return _make


# ---------------------------------------------------------------------------
# Voice (B3) fixtures. The provider is ALWAYS mocked here (httpx.MockTransport).
# ---------------------------------------------------------------------------
import json  # noqa: E402
import uuid  # noqa: E402

import httpx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import create_app  # noqa: E402

TEST_API_KEY = "test-api-key-NOT-A-REAL-KEY-0001"
AGENT_SECRET = "agentcfg_" + "A1b2C3d4" * 4
EVENTS_SECRET = "events_" + "Z9y8X7w6" * 4
PUBLIC_URL = "https://recoverai-test.example.com"
FAKE_TOKEN = "FAKE.PROVIDER.TOKEN.should-never-be-stored-1234567890"


class FakeProvider:
    """Records requests; behaviour selectable per test."""

    def __init__(self):
        self.requests: list[httpx.Request] = []
        self.mode = "ok"  # ok | status:<code> | timeout | read_error | connect_error | bad_json | missing_token | wrong_identity
        self.room_counter = 0

    @property
    def last_body(self) -> dict:
        return json.loads(self.requests[-1].content)

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        body = json.loads(request.content)
        mode = self.mode
        if mode == "timeout":
            raise httpx.ReadTimeout("slow", request=request)
        if mode == "read_error":
            raise httpx.ReadError("dropped", request=request)
        if mode == "connect_error":
            raise httpx.ConnectError("refused", request=request)
        if mode.startswith("status:"):
            return httpx.Response(int(mode.split(":")[1]), text="PROVIDER-SECRET-DETAIL echo " + FAKE_TOKEN)
        if mode == "bad_json":
            return httpx.Response(200, text="<html>not json</html>")
        self.room_counter += 1
        payload = {
            "token": FAKE_TOKEN,
            "room_name": f"webcall-heykoala-test-{self.room_counter}",
            "agent_name": "TEST_AGENT",
            "participant_identity": body["participant_identity"],
            "participant_name": body["participant_name"],
        }
        if mode == "missing_token":
            del payload["token"]
        if mode == "wrong_identity":
            payload["participant_identity"] = "someone-else"
        if mode == "list_body":
            return httpx.Response(200, json=[payload])
        return httpx.Response(200, json=payload)


@pytest.fixture()
def voice_settings(settings) -> Settings:
    from pydantic import SecretStr

    settings.heykoala_api_key = SecretStr(TEST_API_KEY)
    settings.public_base_url = PUBLIC_URL
    settings.heykoala_agent_config_secret = SecretStr(AGENT_SECRET)
    settings.heykoala_events_secret = SecretStr(EVENTS_SECRET)
    settings.supplier_name = "Sahyadri Test Supplies"
    return settings


@pytest.fixture()
def provider():
    return FakeProvider()


@pytest.fixture()
def vclient(voice_settings, provider):
    """Client with voice configured, mocked provider and pinned business clock."""
    app = create_app(voice_settings)
    app.state.heykoala_transport = httpx.MockTransport(provider.handler)
    app.state.clock = lambda: FIXED_NOW
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def vdb(vclient):
    session = vclient.app.state.session_factory()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def voice_invoice(vdb):
    inv = Invoice(
        invoice_number="INV-9001", customer_name="ABC Foods Pvt. Ltd.",
        contact_email="private@example.com", contact_phone="+919999999999",
        amount_paise=12500000, paid_amount_paise=2500000,
        invoice_date=date(2026, 10, 1), due_date=date(2026, 11, 21),
        payment_status="PARTIALLY_PAID", workflow_status="NOT_STARTED", source="MANUAL",
    )
    vdb.add(inv)
    vdb.commit()
    return inv


_key_counter = {"n": 0}


def new_key() -> str:
    _key_counter["n"] += 1
    return f"test-idem-key-{_key_counter['n']:06d}"


def create_voice_session(client, invoice_id, key=None, **body):
    return client.post(
        "/api/voice/sessions",
        json={"invoice_id": invoice_id, **body},
        headers={"Idempotency-Key": key or new_key()},
    )


@pytest.fixture()
def voice_session(vclient, voice_invoice):
    r = create_voice_session(vclient, voice_invoice.id)
    assert r.status_code == 201, r.text
    return r.json()


# ---------------------------------------------------------------------------
# Analysis (B4) fixtures. The model gateway is ALWAYS mocked (httpx.MockTransport):
# no ForgeX budget is consumed by the test suite.
# ---------------------------------------------------------------------------
import openai  # noqa: E402

MODEL_KEY = "test-forgex-model-key-NOT-REAL-0001"


class FakeModel:
    """Fake OpenAI-compatible chat-completions endpoint. Records every request."""

    def __init__(self):
        self.requests: list[httpx.Request] = []
        self.mode = "ok"  # ok | empty | not_json | status:<code> | timeout | connect | schema_unsupported_once
        self.build = None  # callable(entries) -> dict|str (the model's JSON content)
        self.usage = {"prompt_tokens": 500, "completion_tokens": 250, "total_tokens": 750}
        self.reported_model = "anthropic/claude-haiku-5.5"

    @property
    def calls(self) -> int:
        return len(self.requests)

    def body(self, i: int = -1) -> dict:
        return json.loads(self.requests[i].content)

    def entries(self, i: int = -1) -> list[dict]:
        content = self.body(i)["messages"][1]["content"]
        inner = content.split("<analysis_input>\n", 1)[1].rsplit("\n</analysis_input>", 1)[0]
        return json.loads(inner)["conversation"]["transcript"]

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        body = json.loads(request.content)
        mode = self.mode
        if mode == "timeout":
            raise httpx.ReadTimeout("slow", request=request)
        if mode == "connect":
            raise httpx.ConnectError("refused", request=request)
        if mode.startswith("status:"):
            code = int(mode.split(":")[1])
            return httpx.Response(code, json={"error": {"message": "PROVIDER-RAW-BODY " + MODEL_KEY}})
        if mode == "schema_unsupported_once" and body["response_format"]["type"] == "json_schema":
            return httpx.Response(400, json={"error": {"message": "response_format json_schema is not supported"}})
        if mode == "empty":
            content = ""
        elif mode == "not_json":
            content = "Sure! Here is my analysis: it is a GRN problem."
        else:
            built = self.build(self.entries()) if self.build else valid_result(self.entries())
            content = built if isinstance(built, str) else json.dumps(built)
        return httpx.Response(200, json={
            "id": "gen-test-0001", "object": "chat.completion", "created": 0, "model": self.reported_model,
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": content}}],
            "usage": self.usage,
        })


USER_GRN_TEXT = ("We have received the goods, but our accounts department has not received the goods "
                 "receipt note. We cannot process payment until it is submitted.")


def valid_result(entries: list[dict], **over) -> dict:
    """A well-formed model answer that quotes the REAL customer entry from the request."""
    user = next(e for e in entries if e["speaker"] == "user")
    result = {
        "detected_blocker": "MISSING_GRN",
        "conversation_outcome": "MISSING_DOCUMENT",
        "customer_reported_payment_status": "NOT_PAID",
        "customer_explanation_summary": "The customer says payment cannot be processed until the GRN is received.",
        "evidence": [{"transcript_entry_id": user["transcript_entry_id"], "speaker": "user",
                      "exact_quote": "our accounts department has not received the goods receipt note"}],
        "recommended_action_type": "VERIFY_AND_SEND_DOCUMENT",
        "recommended_action": "The finance team should locate and verify the GRN.",
        "promised_payment_date": None,
        "confidence_score": 0.92,
        "human_review_required": True,
        "human_review_reason": "The document must be verified before external delivery.",
        "missing_information": ["Confirmation that the GRN exists and is valid."],
    }
    result.update(over)
    return result


@pytest.fixture()
def fake_model():
    return FakeModel()


@pytest.fixture()
def aclient(voice_settings, provider, fake_model):
    """Voice client with the model gateway configured and mocked."""
    from pydantic import SecretStr

    voice_settings.forgex_model_api_key = SecretStr(MODEL_KEY)
    app = create_app(voice_settings)
    app.state.heykoala_transport = httpx.MockTransport(provider.handler)
    app.state.clock = lambda: FIXED_NOW
    app.state.model_client = openai.OpenAI(
        api_key=MODEL_KEY, base_url=voice_settings.forgex_model_base_url, max_retries=0,
        http_client=httpx.Client(transport=httpx.MockTransport(fake_model.handler)),
    )
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def adb(aclient):
    session = aclient.app.state.session_factory()
    try:
        yield session
    finally:
        session.close()


def make_ended_session(client, invoice_id, lines=None, end=True, language_code=None):
    """Create a real B3 session through the API, add final transcript entries, then end it."""
    extra = {"language_code": language_code} if language_code else {}
    sid = create_voice_session(client, invoice_id, **extra).json()["session_id"]
    for speaker, text in (lines if lines is not None else [
        ("agent", "Hello, I am RecoverAI's AI assistant. Have you received invoice INV-9001?"),
        ("user", USER_GRN_TEXT),
    ]):
        r = client.post(f"/api/voice/sessions/{sid}/transcript", json={
            "client_entry_id": str(uuid.uuid4()), "speaker": speaker, "text": text, "is_final": True})
        assert r.status_code == 201, r.text
    if end:
        db = client.app.state.session_factory()
        from app.database.models import VoiceSession
        s = db.get(VoiceSession, sid)
        s.status, s.ended_at = "ENDED", FIXED_NOW
        db.commit()
        db.close()
    return sid


@pytest.fixture()
def ended_session(aclient, voice_invoice):
    return make_ended_session(aclient, voice_invoice.id)


def analyze(client, sid, key=None):
    return client.post(f"/api/voice/sessions/{sid}/analyze", headers={"Idempotency-Key": key or new_key()})


# ---------------------------------------------------------------------------
# Outbound PSTN (B6) fixtures. The provider is ALWAYS mocked: no real call is ever placed by tests.
# All numbers/ids below are obviously fake test values.
# ---------------------------------------------------------------------------
OUT_DEST = "+919000000001"
OUT_DEST_2 = "+919000000002"
OUT_FROM = "+918000000000"
OUT_TRUNK = "ST_TESTTRUNK01"
DISPATCH_TOKEN = "dispatchtok_" + "Q7r8S9t0" * 4


class FakePhone:
    """Fake Hey Koala /call. Records requests; mode selects behaviour; on_request can inspect state."""

    def __init__(self):
        self.requests: list[httpx.Request] = []
        self.mode = "ok"  # ok | success_false | status:<code> | timeout | read_error | connect_error
        #                   | not_json | no_results | wrong_number | batch
        self.n = 0
        self.on_request = None  # callable(body) invoked while the request is "in flight"
        self._lock = __import__("threading").Lock()

    @property
    def calls(self) -> int:
        return len([r for r in self.requests if r.url.path == "/call"])

    def last_body(self) -> dict:
        return json.loads([r for r in self.requests if r.url.path == "/call"][-1].content)

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.method != "POST":  # e.g. discovery GETs: this fake does not serve them
            return httpx.Response(404)
        body = json.loads(request.content)
        if request.url.path == "/webCall":  # browser sessions keep working alongside outbound calls
            with self._lock:
                self.web_n = getattr(self, "web_n", 0) + 1
                n = self.web_n
            return httpx.Response(200, json={
                "token": FAKE_TOKEN, "room_name": f"browser-room-{n}", "agent_name": "TEST_AGENT",
                "participant_identity": body["participant_identity"], "participant_name": body["participant_name"]})
        if request.url.path != "/call":
            return httpx.Response(404)
        if self.on_request:
            self.on_request(body)
        mode, dest = self.mode, body["phone_numbers"][0]
        if mode == "timeout":
            raise httpx.ReadTimeout("slow", request=request)
        if mode == "read_error":
            raise httpx.ReadError("dropped", request=request)
        if mode == "connect_error":
            raise httpx.ConnectError("refused", request=request)
        if mode.startswith("status:"):
            return httpx.Response(int(mode.split(":")[1]), text="PROVIDER-RAW-DETAIL " + TEST_API_KEY)
        if mode == "not_json":
            return httpx.Response(200, text="<html>oops</html>")
        if mode == "no_results":
            return httpx.Response(200, json={"total": 1, "successful": 1, "failed": 0})
        with self._lock:
            self.n += 1
            n = self.n
        ok = {"phone_number": dest, "success": True, "message": "Call initiated", "room_name": f"outbound-room-{n}",
              "participant_id": f"PA_test{n}", "sip_call_id": f"SCL_test{n}", "dispatch_id": f"AD_test{n}", "error": None}
        if mode == "success_false":
            return httpx.Response(200, json={"total": 1, "successful": 0, "failed": 1, "results": [
                {"phone_number": dest, "success": False, "message": "Number unreachable", "room_name": None,
                 "participant_id": None, "sip_call_id": None, "dispatch_id": None, "error": "SIP 486 busy PROVIDER-ERR"}]})
        if mode == "wrong_number":
            ok["phone_number"] = "+919999999999"
        results = [ok]
        if mode == "batch":  # tolerated: only OUR destination's entry is used
            results = [{**ok, "phone_number": "+919000000077", "success": False, "room_name": None},
                       ok, {**ok, "phone_number": "+919000000078", "room_name": "other-room"}]
        return httpx.Response(200, json={"total": len(results), "successful": 1, "failed": len(results) - 1,
                                         "results": results})


@pytest.fixture()
def phone():
    return FakePhone()


@pytest.fixture()
def outbound_settings(voice_settings) -> Settings:
    from pydantic import SecretStr

    voice_settings.forgex_model_api_key = SecretStr(MODEL_KEY)
    voice_settings.heykoala_outbound_enabled = True
    voice_settings.heykoala_from_number = OUT_FROM
    voice_settings.heykoala_sip_trunk_id = OUT_TRUNK
    voice_settings.heykoala_outbound_allowed_numbers = [OUT_DEST]
    voice_settings.heykoala_outbound_dispatch_token = SecretStr(DISPATCH_TOKEN)
    return voice_settings


@pytest.fixture()
def oclient(outbound_settings, phone, fake_model):
    app = create_app(outbound_settings)
    app.state.heykoala_transport = httpx.MockTransport(phone.handler)
    app.state.clock = lambda: FIXED_NOW
    app.state.model_client = openai.OpenAI(
        api_key=MODEL_KEY, base_url=outbound_settings.forgex_model_base_url, max_retries=0,
        http_client=httpx.Client(transport=httpx.MockTransport(fake_model.handler)))
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def odb(oclient):
    session = oclient.app.state.session_factory()
    try:
        yield session
    finally:
        session.close()


def dispatch(client, invoice_id, key=None, dest=OUT_DEST, token=DISPATCH_TOKEN, **body):
    headers = {"Idempotency-Key": key or new_key()}
    if token is not None:
        headers["X-RecoverAI-Call-Token"] = token
    payload = {"invoice_id": invoice_id, "destination_number": dest, "confirm": True, **body}
    return client.post("/api/outbound/calls", json=payload, headers=headers)

import logging

import httpx
import openai
import pytest
from pydantic import SecretStr

from app.core.exceptions import AppError
from app.schemas.analysis import analysis_json_schema
from app.services import model_gateway_service as gw
from tests.conftest import MODEL_KEY, FakeModel, USER_GRN_TEXT, analyze, make_ended_session, valid_result


def settings_with_key(settings):
    settings.forgex_model_api_key = SecretStr(MODEL_KEY)
    return settings


def client_for(settings, fake: FakeModel):
    return gw.build_client(settings, http_client=httpx.Client(transport=httpx.MockTransport(fake.handler)))


def call(settings, fake, **kw):
    return gw.complete_json(settings, system_prompt="SYS", user_content="USER", json_schema=analysis_json_schema(),
                            client=client_for(settings, fake), **kw)


def test_request_shape(settings):
    s, fake = settings_with_key(settings), FakeModel()
    fake.build = lambda _e: {"x": 1}
    fake.entries = lambda i=-1: []  # request content here is not an analysis payload
    out = call(s, fake)
    req = fake.requests[0]
    assert str(req.url) == "https://openrouter.ai/api/v1/chat/completions"
    assert req.headers["authorization"] == f"Bearer {MODEL_KEY}"
    body = fake.body()
    assert body["model"] == "anthropic/claude-haiku-5.5"
    assert body["temperature"] == 0.1 and body["max_tokens"] == 1600
    assert body["stream"] is False
    assert "tools" not in body and "functions" not in body and "tool_choice" not in body
    assert [m["role"] for m in body["messages"]] == ["system", "user"]
    assert body["messages"][0]["content"] == "SYS" and body["messages"][1]["content"] == "USER"
    rf = body["response_format"]
    assert rf["type"] == "json_schema" and rf["json_schema"]["name"] == "recoverai_invoice_analysis"
    assert rf["json_schema"]["strict"] is True and rf["json_schema"]["schema"]["additionalProperties"] is False
    assert out.structured_output_mode == "json_schema" and fake.calls == 1


def test_usage_response_id_and_model_extracted(settings):
    s, fake = settings_with_key(settings), FakeModel()
    fake.build = lambda _e: {"ok": True}
    fake.entries = lambda i=-1: []
    out = call(s, fake)
    assert (out.input_tokens, out.output_tokens, out.total_tokens) == (500, 250, 750)
    assert out.response_id == "gen-test-0001" and out.reported_model == "anthropic/claude-haiku-5.5"
    assert out.latency_ms >= 0 and out.provider_routing is None  # never inferred


def test_configured_model_and_limits_are_used(settings):
    s, fake = settings_with_key(settings), FakeModel()
    s.forgex_model_id, s.forgex_model_max_output_tokens, s.forgex_model_temperature = "anthropic/other", 900, 0.0
    fake.build = lambda _e: {}
    fake.entries = lambda i=-1: []
    call(s, fake)
    body = fake.body()
    assert (body["model"], body["max_tokens"], body["temperature"]) == ("anthropic/other", 900, 0.0)


def test_missing_key_is_safe_config_error(settings):
    with pytest.raises(AppError) as e:
        gw.complete_json(settings, system_prompt="s", user_content="u", json_schema={})
    assert e.value.code == "MODEL_CONFIGURATION_MISSING" and e.value.status_code == 503


@pytest.mark.parametrize("mode,code,status", [
    ("status:401", "MODEL_AUTHENTICATION_FAILED", 502), ("status:403", "MODEL_AUTHENTICATION_FAILED", 502),
    ("status:429", "MODEL_RATE_LIMITED", 429), ("status:500", "MODEL_PROVIDER_UNAVAILABLE", 503),
    ("status:503", "MODEL_PROVIDER_UNAVAILABLE", 503), ("status:404", "MODEL_PROVIDER_UNAVAILABLE", 502),
    ("timeout", "MODEL_TIMEOUT", 504), ("connect", "MODEL_PROVIDER_UNAVAILABLE", 503),
])
def test_errors_mapped_and_not_retried(settings, mode, code, status):
    s, fake = settings_with_key(settings), FakeModel()
    fake.mode = mode
    with pytest.raises(gw.ModelGatewayError) as e:
        call(s, fake)
    assert (e.value.code, e.value.status_code) == (code, status)
    assert fake.calls == 1  # SDK retries are disabled
    assert "PROVIDER-RAW-BODY" not in e.value.message and MODEL_KEY not in e.value.message


def test_empty_response(settings):
    s, fake = settings_with_key(settings), FakeModel()
    fake.mode = "empty"
    with pytest.raises(gw.ModelGatewayError) as e:
        call(s, fake)
    assert e.value.code == "MODEL_EMPTY_RESPONSE" and e.value.completion.total_tokens == 750


def test_single_controlled_fallback_when_schema_mode_unsupported(settings):
    s, fake = settings_with_key(settings), FakeModel()
    fake.mode = "schema_unsupported_once"
    fake.build = lambda _e: {"a": 1}
    fake.entries = lambda i=-1: []
    out = call(s, fake)
    assert fake.calls == 2 and out.structured_output_mode == "json_object"
    assert fake.body(0)["response_format"]["type"] == "json_schema"
    assert fake.body(1)["response_format"] == {"type": "json_object"}


def test_unrelated_400_does_not_fall_back(settings):
    s, fake = settings_with_key(settings), FakeModel()
    fake.mode = "status:400"
    with pytest.raises(gw.ModelGatewayError):
        call(s, fake)
    assert fake.calls == 1


def test_no_transcript_or_credentials_logged(aclient, voice_invoice, fake_model, caplog):
    caplog.set_level(logging.DEBUG)
    sid = make_ended_session(aclient, voice_invoice.id)
    assert analyze(aclient, sid).status_code == 201
    fake_model.mode = "timeout"
    analyze(aclient, make_ended_session(aclient, voice_invoice.id))
    assert "goods receipt note" not in caplog.text and USER_GRN_TEXT not in caplog.text
    assert MODEL_KEY not in caplog.text and "Bearer" not in caplog.text
    assert "INV-9001" not in caplog.text and "ABC Foods" not in caplog.text

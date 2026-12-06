"""ForgeX model gateway client (OpenRouter-compatible API, routed via Amazon Bedrock).

Uses the OpenAI Python SDK with a custom base URL. The ForgeX key is a gateway key, NOT an AWS
credential: no boto3, no AWS region, no native Bedrock connection.

Cost/safety posture: exactly one request per analysis; SDK retries disabled (max_retries=0);
no streaming; no tools/functions. The only extra request is ONE controlled fallback from JSON
Schema mode to JSON-object mode, and only when the gateway explicitly says schema mode is
unsupported. Request/response contents (transcripts, invoice data) are never logged.
"""
import logging
import time
from dataclasses import dataclass

import httpx
import openai

from app.core.config import Settings
from app.core.exceptions import AppError

logger = logging.getLogger("recoverai.model_gateway")

GATEWAY_ID = "FORGEX_OPENROUTER"
SCHEMA_NAME = "recoverai_invoice_analysis"


@dataclass
class ModelCompletion:
    content: str
    response_id: str | None
    reported_model: str | None
    input_tokens: int | None
    output_tokens: int | None
    total_tokens: int | None
    latency_ms: int
    structured_output_mode: str  # "json_schema" | "json_object"
    # Provider routing metadata is only recorded if the response explicitly exposes it.
    provider_routing: str | None = None


class ModelGatewayError(AppError):
    """A gateway failure. Carries any usage/latency known so budget can still be recorded."""

    def __init__(self, status_code: int, code: str, message: str, latency_ms: int | None = None):
        super().__init__(status_code, code, message)
        self.latency_ms = latency_ms


def require_configured(settings: Settings) -> None:
    if settings.forgex_model_api_key is None:
        raise AppError(
            503, "MODEL_CONFIGURATION_MISSING",
            "The analysis model is not configured on the server",
            {"missing_settings": ["FORGEX_MODEL_API_KEY"]},
        )


def build_client(settings: Settings, http_client: httpx.Client | None = None) -> openai.OpenAI:
    return openai.OpenAI(
        api_key=settings.forgex_model_api_key.get_secret_value(),
        base_url=settings.forgex_model_base_url,
        timeout=settings.forgex_model_timeout_seconds,
        max_retries=0,  # never silently repeat an expensive request
        http_client=http_client,
    )


def _schema_unsupported(exc: openai.BadRequestError) -> bool:
    text = (str(exc) + " " + str(getattr(exc, "body", ""))).lower()
    return any(k in text for k in ("response_format", "json_schema", "structured output", "structured_output"))


def _map_error(exc: Exception, latency_ms: int) -> ModelGatewayError:
    name = type(exc).__name__
    logger.warning("Model gateway error (%s) after %sms", name, latency_ms)
    if isinstance(exc, (openai.AuthenticationError, openai.PermissionDeniedError)):
        return ModelGatewayError(502, "MODEL_AUTHENTICATION_FAILED",
                                 "The model gateway rejected the server credentials", latency_ms)
    if isinstance(exc, openai.RateLimitError):
        return ModelGatewayError(429, "MODEL_RATE_LIMITED",
                                 "The model gateway is rate limiting requests; try again later", latency_ms)
    if isinstance(exc, openai.APITimeoutError):
        return ModelGatewayError(504, "MODEL_TIMEOUT", "The model request timed out", latency_ms)
    if isinstance(exc, openai.APIConnectionError):
        return ModelGatewayError(503, "MODEL_PROVIDER_UNAVAILABLE",
                                 "The model gateway could not be reached", latency_ms)
    if isinstance(exc, openai.APIStatusError):
        if exc.status_code >= 500 or exc.status_code == 408:
            return ModelGatewayError(503, "MODEL_PROVIDER_UNAVAILABLE",
                                     "The model gateway is temporarily unavailable", latency_ms)
        return ModelGatewayError(502, "MODEL_PROVIDER_UNAVAILABLE",
                                 "The model gateway rejected the request", latency_ms)
    return ModelGatewayError(502, "MODEL_PROVIDER_UNAVAILABLE", "Unexpected model gateway failure", latency_ms)


def complete_json(
    settings: Settings,
    *,
    system_prompt: str,
    user_content: str,
    json_schema: dict,
    schema_name: str = SCHEMA_NAME,
    client: openai.OpenAI | None = None,
) -> ModelCompletion:
    """One chat-completion request returning JSON text. Raises ModelGatewayError."""
    require_configured(settings)
    client = client or build_client(settings)
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_content},
    ]
    params = dict(
        model=settings.forgex_model_id,
        messages=messages,
        temperature=settings.forgex_model_temperature,
        max_tokens=settings.forgex_model_max_output_tokens,
        stream=False,
    )
    schema_format = {
        "type": "json_schema",
        "json_schema": {"name": schema_name, "strict": True, "schema": json_schema},
    }
    started = time.perf_counter()
    mode = "json_schema"
    try:
        try:
            response = client.chat.completions.create(response_format=schema_format, **params)
        except openai.BadRequestError as exc:
            if not _schema_unsupported(exc):
                raise
            # Gateway explicitly reports JSON Schema mode unsupported: one controlled fallback.
            logger.warning("Gateway reports JSON Schema mode unsupported; using JSON-object mode once")
            mode = "json_object"
            response = client.chat.completions.create(response_format={"type": "json_object"}, **params)
    except openai.OpenAIError as exc:
        raise _map_error(exc, int((time.perf_counter() - started) * 1000))
    latency_ms = int((time.perf_counter() - started) * 1000)

    usage = getattr(response, "usage", None)
    choices = getattr(response, "choices", None) or []
    content = (choices[0].message.content if choices and choices[0].message else None) or ""
    completion = ModelCompletion(
        content=content,
        response_id=getattr(response, "id", None),
        reported_model=getattr(response, "model", None),
        input_tokens=getattr(usage, "prompt_tokens", None),
        output_tokens=getattr(usage, "completion_tokens", None),
        total_tokens=getattr(usage, "total_tokens", None),
        latency_ms=latency_ms,
        structured_output_mode=mode,
    )
    logger.info("Model call finished (latency=%sms, in=%s, out=%s, mode=%s)",
                latency_ms, completion.input_tokens, completion.output_tokens, mode)
    if not content.strip():
        err = ModelGatewayError(502, "MODEL_EMPTY_RESPONSE", "The model returned an empty response", latency_ms)
        err.completion = completion  # keep usage for the failed record
        raise err
    return completion

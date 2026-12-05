"""Thin client for the Hey Koala Web Call API (POST /webCall).

Verified against the official OpenAPI spec (https://worker.heykoala.ai/openapi.json, v2.0.0):
header ``X-API-Key``; request fields participant_name, participant_identity, webhook_url
(required), metadata, noise_cancellation, noise_cancellation_provider,
noise_cancellation_level; response fields token, room_name, agent_name,
participant_identity, participant_name.

No automatic retries: the endpoint has no documented idempotency support.
"""
import logging
from dataclasses import dataclass, field

import httpx

from app.core.config import Settings

logger = logging.getLogger("recoverai.heykoala")


class ProviderOutcome:
    """Outcome classes that drive the VoiceSession status."""

    REJECTED = "REJECTED"  # provider answered with a non-2xx status: no usable session
    NOT_SENT = "NOT_SENT"  # connection never established: request cannot have reached provider
    UNKNOWN = "UNKNOWN"  # request may have been processed; result unknown
    INVALID = "INVALID"  # 2xx but unusable body


@dataclass
class WebCallResult:
    token: str
    room_name: str
    agent_name: str
    participant_identity: str
    participant_name: str

    def __repr__(self) -> str:  # never leak the token
        return f"WebCallResult(room_name={self.room_name!r}, token=<redacted>)"


@dataclass
class ProviderError(Exception):
    outcome: str
    code: str  # RecoverAI error code
    http_status: int  # status we return to our caller
    provider_status: int | None = None
    room_name: str | None = None  # present only if a 2xx body at least named the room
    extra: dict = field(default_factory=dict)


def build_request_body(settings: Settings, *, participant_name: str, participant_identity: str,
                       webhook_url: str, metadata: dict) -> dict:
    body = {
        "participant_name": participant_name,
        "participant_identity": participant_identity,
        "webhook_url": webhook_url,
        "metadata": metadata,
        "noise_cancellation": settings.heykoala_noise_cancellation,
    }
    if settings.heykoala_noise_cancellation:
        body["noise_cancellation_provider"] = settings.heykoala_noise_cancellation_provider
        body["noise_cancellation_level"] = settings.heykoala_noise_cancellation_level
    return body


def _clean(value) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def create_web_call(settings: Settings, body: dict, transport: httpx.BaseTransport | None = None) -> WebCallResult:
    headers = {
        "X-API-Key": settings.heykoala_api_key.get_secret_value(),
        "Content-Type": "application/json",
        "Accept": "*/*",
    }
    try:
        with httpx.Client(
            timeout=httpx.Timeout(settings.heykoala_web_call_timeout_seconds), transport=transport
        ) as client:
            response = client.post(settings.heykoala_web_call_url, json=body, headers=headers)
    except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
        logger.warning("Hey Koala connection failed before sending (%s)", type(exc).__name__)
        raise ProviderError(ProviderOutcome.NOT_SENT, "HEYKOALA_UNAVAILABLE", 503)
    except httpx.TimeoutException as exc:
        logger.warning("Hey Koala request timed out after sending (%s)", type(exc).__name__)
        raise ProviderError(ProviderOutcome.UNKNOWN, "HEYKOALA_TIMEOUT", 504)
    except httpx.HTTPError as exc:
        logger.warning("Hey Koala transport error (%s)", type(exc).__name__)
        raise ProviderError(ProviderOutcome.UNKNOWN, "HEYKOALA_UNAVAILABLE", 502)

    status = response.status_code
    if status in (401, 403):
        logger.error("Hey Koala rejected the API key (HTTP %s)", status)
        raise ProviderError(ProviderOutcome.REJECTED, "HEYKOALA_AUTHENTICATION_FAILED", 502, status)
    if status == 429 or status >= 500:
        logger.warning("Hey Koala unavailable (HTTP %s)", status)
        raise ProviderError(ProviderOutcome.REJECTED, "HEYKOALA_UNAVAILABLE", 503, status)
    if not 200 <= status < 300:
        logger.warning("Hey Koala rejected the request (HTTP %s)", status)
        raise ProviderError(ProviderOutcome.REJECTED, "HEYKOALA_REQUEST_REJECTED", 502, status)

    try:
        data = response.json()
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise ProviderError(ProviderOutcome.INVALID, "HEYKOALA_INVALID_RESPONSE", 502, status)
    fields = {k: _clean(data.get(k)) for k in
              ("token", "room_name", "agent_name", "participant_identity", "participant_name")}
    if any(v is None for v in fields.values()) or fields["participant_identity"] != body["participant_identity"]:
        raise ProviderError(
            ProviderOutcome.INVALID, "HEYKOALA_INVALID_RESPONSE", 502, status, room_name=fields["room_name"]
        )
    return WebCallResult(**fields)

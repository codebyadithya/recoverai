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
from app.core.voice_reliability import noise_cancellation_fields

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
    }
    body.update(noise_cancellation_fields(settings))  # one source for browser AND outbound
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


# ---------------------------------------------------------------------------------------------
# Outbound PSTN calling: POST /call  (separate from the browser /webCall above)
# Verified against the official OpenAPI spec v2.0.0 (PhoneCallRequest / PhoneCallResponse /
# SingleCallResult). The request has NO `metadata` field, so calls are correlated through a
# per-call webhook URL path instead.
# ---------------------------------------------------------------------------------------------
@dataclass
class PhoneCallResult:
    phone_number: str
    success: bool
    message: str | None
    error: str | None
    room_name: str | None
    participant_id: str | None
    sip_call_id: str | None
    dispatch_id: str | None

    def sanitised(self, total=None, successful=None, failed=None) -> dict:
        """Bounded subset that is safe to persist (no headers, no secrets, no phone number)."""
        return {
            "total": total, "successful": successful, "failed": failed,
            "result": {
                "success": self.success,
                "message": (self.message or "")[:200] or None,
                "error": (self.error or "")[:200] or None,
                "room_name": self.room_name, "participant_id": self.participant_id,
                "sip_call_id": self.sip_call_id, "dispatch_id": self.dispatch_id,
            },
        }


def build_phone_call_body(settings: Settings, *, destination: str, webhook_url: str) -> dict:
    """Exactly one destination (no batch dispatch in B6)."""
    body = {
        "phone_numbers": [destination],
        "from_number": settings.heykoala_from_number,
        "sip_trunk_id": settings.heykoala_sip_trunk_id,
        "webhook_url": webhook_url,
        "recording_disclosure": settings.heykoala_outbound_recording_disclosure,
    }
    body.update(noise_cancellation_fields(settings))  # one source for browser AND outbound
    return body


def _opt_str(value) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def parse_phone_call_response(data, destination: str) -> tuple[PhoneCallResult, dict]:
    """HTTP 200 does not mean the call succeeded: inspect the per-number result.

    Returns (result_for_destination, counters). Raises ProviderError(UNKNOWN) if the body cannot be
    understood, because the call may nevertheless have been placed.
    """
    bad = ProviderError(ProviderOutcome.UNKNOWN, "HEYKOALA_INVALID_RESPONSE", 502)
    if not isinstance(data, dict) or not isinstance(data.get("results"), list):
        raise bad
    match = None
    for item in data["results"]:
        if isinstance(item, dict) and item.get("phone_number") == destination:
            match = item
            break  # a batch response is tolerated; only OUR destination's entry matters
    if match is None or not isinstance(match.get("success"), bool):
        raise bad
    result = PhoneCallResult(
        phone_number=destination, success=match["success"], message=_opt_str(match.get("message")),
        error=_opt_str(match.get("error")), room_name=_opt_str(match.get("room_name")),
        participant_id=_opt_str(match.get("participant_id")), sip_call_id=_opt_str(match.get("sip_call_id")),
        dispatch_id=_opt_str(match.get("dispatch_id")),
    )
    counters = {k: data.get(k) if isinstance(data.get(k), int) else None for k in ("total", "successful", "failed")}
    return result, counters


def dispatch_phone_call(settings: Settings, body: dict, transport: httpx.BaseTransport | None = None):
    """POST /call once. NEVER retried: a repeat could ring a real person twice.

    Outcome classes: NOT_SENT (connection never established) and REJECTED (provider refused with a
    4xx) are confirmed failures; everything where a call MAY have been placed (timeouts, transport
    errors, 5xx, unparsable 200) is UNKNOWN.
    """
    headers = {"X-API-Key": settings.heykoala_api_key.get_secret_value(),
               "Content-Type": "application/json", "Accept": "*/*"}
    url = settings.heykoala_call_url
    try:
        with httpx.Client(timeout=httpx.Timeout(settings.heykoala_web_call_timeout_seconds), transport=transport) as c:
            response = c.post(url, json=body, headers=headers)
    except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
        logger.warning("Hey Koala /call connection failed before sending (%s)", type(exc).__name__)
        raise ProviderError(ProviderOutcome.NOT_SENT, "HEYKOALA_UNAVAILABLE", 503)
    except httpx.TimeoutException as exc:
        logger.warning("Hey Koala /call timed out after sending (%s)", type(exc).__name__)
        raise ProviderError(ProviderOutcome.UNKNOWN, "HEYKOALA_TIMEOUT", 504)
    except httpx.HTTPError as exc:
        logger.warning("Hey Koala /call transport error (%s)", type(exc).__name__)
        raise ProviderError(ProviderOutcome.UNKNOWN, "HEYKOALA_UNAVAILABLE", 502)

    status = response.status_code
    if status in (401, 403):
        raise ProviderError(ProviderOutcome.REJECTED, "HEYKOALA_AUTHENTICATION_FAILED", 502, status)
    if status == 429:
        raise ProviderError(ProviderOutcome.REJECTED, "HEYKOALA_UNAVAILABLE", 503, status)
    if status >= 500:
        raise ProviderError(ProviderOutcome.UNKNOWN, "HEYKOALA_UNAVAILABLE", 503, status)
    if not 200 <= status < 300:
        raise ProviderError(ProviderOutcome.REJECTED, "HEYKOALA_REQUEST_REJECTED", 502, status)
    try:
        data = response.json()
    except ValueError:
        data = None
    return parse_phone_call_response(data, body["phone_numbers"][0])


# ---------------------------------------------------------------------------------------------
# Provider capability discovery (B7). Read-only GETs; used by the diagnostic script and the
# operator-triggered verification, never on normal page loads.
# Response shapes verified against the live API: /providers?type=&provider= -> {"models":[{id,label,languages}]};
# /providers/tts/{provider}/voices?model= -> {"voices":[{id,label}],"total":N} (its `language` filter does not
# work for static providers such as Sarvam, so language compatibility is derived from the voice id).
# ---------------------------------------------------------------------------------------------
class DiscoveryError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def discover_provider(settings: Settings, provider: str = "sarvam", tts_models: list[str] | None = None,
                      transport: httpx.BaseTransport | None = None) -> dict:
    """Returns {"stt_models": [...], "tts_models": [...], "voices": {model: [voice ids...]}}.
    Raises DiscoveryError on any failure; never includes the API key in anything it returns or logs."""
    base = settings.heykoala_web_call_url.rsplit("/", 1)[0]
    headers = {"X-API-Key": settings.heykoala_api_key.get_secret_value()}
    try:
        with httpx.Client(timeout=httpx.Timeout(settings.heykoala_web_call_timeout_seconds), transport=transport) as c:
            def get(path: str, **params):
                r = c.get(base + path, params=params, headers=headers)
                if r.status_code in (401, 403):
                    raise DiscoveryError("HEYKOALA_AUTHENTICATION_FAILED")
                if r.status_code != 200:
                    raise DiscoveryError("HEYKOALA_DISCOVERY_FAILED")
                try:
                    return r.json()
                except ValueError:
                    raise DiscoveryError("HEYKOALA_INVALID_RESPONSE")

            stt = get("/providers", type="stt", provider=provider)
            tts = get("/providers", type="tts", provider=provider)
            if not isinstance(stt.get("models"), list) or not isinstance(tts.get("models"), list):
                raise DiscoveryError("HEYKOALA_INVALID_RESPONSE")
            wanted = tts_models if tts_models is not None else [m.get("id") for m in tts["models"]]
            voices = {}
            for model in dict.fromkeys(m for m in wanted if m):
                data = get(f"/providers/tts/{provider}/voices", model=model)
                if not isinstance(data.get("voices"), list):
                    raise DiscoveryError("HEYKOALA_INVALID_RESPONSE")
                voices[model] = [v.get("id") for v in data["voices"] if isinstance(v, dict) and v.get("id")]
    except httpx.TimeoutException:
        raise DiscoveryError("HEYKOALA_TIMEOUT")
    except httpx.HTTPError:
        raise DiscoveryError("HEYKOALA_UNAVAILABLE")

    def codes(entries) -> list[str]:
        # Live shape: [{"code": "kn-IN", "label": "Kannada (India)"}, ...]; plain strings are tolerated too.
        out = []
        for e in entries or []:
            code = e.get("code") if isinstance(e, dict) else e
            if isinstance(code, str):
                out.append(code)
        return out

    def models(block):
        return {m["id"]: codes(m.get("languages"))
                for m in block["models"] if isinstance(m, dict) and isinstance(m.get("id"), str)}

    return {"stt_models": models(stt), "tts_models": models(tts), "voices": voices}

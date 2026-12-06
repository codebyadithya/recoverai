# Outbound telephony (B6)

**Status:** implemented and tested against a **mocked** Hey Koala. **No real telephone call has been placed or verified.** Mocked tests do not count as live verification; see "Live test procedure" and "Remaining provider verification".

## Browser WebCall vs outbound PSTN
| | Browser WebCall (B3) | Outbound PSTN (B6) |
|---|---|---|
| Provider endpoint | `POST /webCall` | `POST /call` |
| Who talks | a person in a browser (microphone) | a **real person on a telephone line** |
| RecoverAI route | `POST /api/voice/sessions` | `POST /api/outbound/calls` |
| Authorization | none (demo) | **server-side dispatch token + allowlist + explicit confirmation**, disabled by default |
| Correlation | `metadata.session_id` in the config callback | per-call id in the callback URL path (`/call` has **no `metadata` field**) |
| Agent prompt | `heykoala_agent.md` (says it is *not* a phone call) | `heykoala_outbound_agent.md` (identity check before any invoice detail) |
| Transcript | frontend SDK posts final entries | **no automatic source yet** (see below) |

The two are independent: `/api/voice/*` behaviour is unchanged (all B3 tests still pass).

## Configuration (backend/.env only)
| Variable | Meaning |
|---|---|
| `HEYKOALA_OUTBOUND_ENABLED` | **default `false`**. Master switch; also stops live config callbacks. |
| `HEYKOALA_FROM_NUMBER` | caller ID, E.164 |
| `HEYKOALA_SIP_TRUNK_ID` | SIP trunk id issued by Hey Koala |
| `HEYKOALA_OUTBOUND_ALLOWED_NUMBERS` | comma-separated exact E.164 allowlist; empty = nothing can be called |
| `HEYKOALA_OUTBOUND_DISPATCH_TOKEN` | 32-128 chars `[A-Za-z0-9_-]`; required header value for dispatch. Never in React/Vite. |
| `HEYKOALA_API_KEY`, `PUBLIC_BASE_URL`, `HEYKOALA_AGENT_CONFIG_SECRET`, `HEYKOALA_EVENTS_SECRET` | existing B3 settings (also required) |
| `HEYKOALA_CALL_URL` | default `https://worker.heykoala.ai/call` |
| `HEYKOALA_OUTBOUND_RECORDING_DISCLOSURE` | default `true` (provider plays its fixed recording notice after answer) |
| `HEYKOALA_OUTBOUND_ACTIVE_CALL_TTL_MINUTES` | default 60; a silent live record is closed as `EXPIRED` after this |
| `HEYKOALA_NOISE_CANCELLATION*` | existing settings are reused. `krisp_viva` is billed extra by LiveKit and its provisioning for this account is **unverified**; if the engine cannot load the provider still connects the call with raw audio. Set `krisp` if unsure. |

No identifier or credential is hardcoded in source; `.env` is git-ignored and `.env.example` holds blanks.

## Endpoints
`POST /api/outbound/calls` — headers `Idempotency-Key` and `X-RecoverAI-Call-Token`:
```json
{"invoice_id": "<invoice uuid>", "destination_number": "+91XXXXXXXXXX", "confirm": true}
```
`201` new / `200` replay (`reused: true`, **no provider request**):
```json
{"outbound_call_id": "...", "invoice_id": "...", "voice_session_id": "...", "state": "ACCEPTED",
 "destination_masked": "+91******1234", "room_name": "...", "participant_id": "...", "sip_call_id": "...",
 "dispatch_id": "...", "failure_code": null, "failure_message": null, "dispatched_at": "...Z",
 "callback_received_at": null, "completed_at": null, "created_at": "...Z", "updated_at": "...Z",
 "answered_confirmed": false, "reused": false}
```
Checks, in order: token (401 `CALL_TOKEN_REQUIRED` / `CALL_TOKEN_INVALID`, before body validation) -> `Idempotency-Key` (422) -> replay of a known key -> `OUTBOUND_DISABLED` 403 -> `OUTBOUND_CONFIG_MISSING` 503 (names only) -> `DESTINATION_NOT_ALLOWED` 403 -> invoice 404 / `INVOICE_NOT_ELIGIBLE_FOR_VOICE` 409 (paid, cancelled, zero balance) -> `OUTBOUND_CALL_IN_PROGRESS` 409. Body: exactly one E.164 number, `confirm: true`, no unknown fields; max 64 KB.
Provider-side errors use the standard envelope with `details.outbound_call_id` and `details.state`: `HEYKOALA_AUTHENTICATION_FAILED` / `HEYKOALA_REQUEST_REJECTED` (502, FAILED), `HEYKOALA_UNAVAILABLE` (503), `HEYKOALA_TIMEOUT` (504, OUTCOME_UNKNOWN), `HEYKOALA_INVALID_RESPONSE` (502, OUTCOME_UNKNOWN), `OUTBOUND_CALL_FAILED` (502: HTTP 200 but the per-number result was unsuccessful).

`GET /api/outbound/calls/{id}` and `GET /api/outbound/calls?invoice_id=&limit=&offset=` — read-only, no token, **numbers always masked**.
`POST /api/outbound/calls/{id}/resolve-unknown` (token) `{"resolution": "NOT_PLACED"|"PLACED", "confirm": true}` — an operator settles an `OUTCOME_UNKNOWN` call after checking with the provider.
`POST /api/outbound/agent-config/{HEYKOALA_AGENT_CONFIG_SECRET}/{call_id}` — provider callback (not for the frontend).

## State machine
```
CREATED -> DISPATCHING -> ACCEPTED -> ROOM_ACTIVE -> COMPLETED
                      \-> FAILED (confirmed: provider 4xx/429, unsuccessful result, connection never made)
                      \-> OUTCOME_UNKNOWN (timeout, transport error, 5xx, unparsable 200)
OUTCOME_UNKNOWN -> ACCEPTED (provider callback proves the call exists) | FAILED / COMPLETED (operator) | EXPIRED (TTL)
ACCEPTED / ROOM_ACTIVE -> COMPLETED (room_finished) | EXPIRED (TTL, no end event)
```
- **ACCEPTED** = the provider said it initiated the call. **ROOM_ACTIVE** = a lifecycle event showed room activity. **Neither proves anyone answered**; the API always returns `answered_confirmed: false`. `RINGING`/`CONNECTED` do not exist because no documented event supports them.
- Terminal states never regress (a late `room_started` cannot reopen a `COMPLETED` call). `EXPIRED` means "no end event within the TTL; outcome not confirmed".

## Safety controls
1. Disabled by default; authenticated dispatch (constant-time token compare); exact allowlist; explicit `confirm`; single destination; no batch.
2. **Persist before dispatch**: the call record and a linked voice session are committed before the provider is contacted; `idempotency_key` is UNIQUE.
3. **One request per record, never retried.** Ambiguous outcomes become `OUTCOME_UNKNOWN` and block that number until resolved, expired or settled by an operator.
4. **Database-enforced exclusivity**: a partial unique index allows only one live record (`CREATED`..`OUTCOME_UNKNOWN`) per destination, so concurrent requests cannot ring a number twice (tested with simultaneous requests).
5. Numbers are masked in every API response and never logged; keys, callback secrets and the token are never logged or returned.
6. A phone conversation never changes an invoice and never creates a task. The only path to work is the existing B4 analysis -> B5 policy -> human approval.

## How an outbound conversation enters the analysis pipeline
Dispatch creates a linked `voice_session`. The provider's room lifecycle events (the same unverified-payload adapter as B3, matched by `room_name`) move that session to `ACTIVE`/`ENDED` and mirror onto the call. When the session is `ENDED` and has final transcript entries, run `POST /api/voice/sessions/{id}/analyze` (B4), then the B5 policy/review endpoints. **Gap:** nothing delivers the *phone* transcript automatically. The browser flow gets it from the frontend SDK; for a phone call it must come from the provider. The provider documents `GET /recordings?room_name=` (signed URLs for recording and transcript) but its response schema and the transcript file format are **not specified** in the OpenAPI, so no importer was built. Until that is verified, entries can only be added through `POST /api/voice/sessions/{id}/transcript` by a trusted operator process.

## Provider facts used (official OpenAPI v2.0.0) vs unverified
Verified: `POST /call` request fields (`phone_numbers`, `from_number`, `sip_trunk_id`, `webhook_url`, `noise_cancellation*`, `recording_disclosure`), per-number `results[]` (`success`, `message`, `room_name`, `participant_id`, `sip_call_id`, `dispatch_id`, `error`), 400/422/500 responses, `X-API-Key`.
**Unverified:** the lifecycle-event payload field names (`event_type`, ...), whether a `participant_joined` means the callee answered, how `participant_id` relates to room participants, the exact `phone_number` format in the callback, whether `krisp_viva` is provisioned, how a call that rings out/busy appears in events, and the transcript format.

## Live test procedure (one authorised call)
Only to a phone controlled by the team whose owner agreed to receive a test call. Never a synthetic/demo contact or a real customer.
1. In `backend/.env` set `HEYKOALA_API_KEY`, `PUBLIC_BASE_URL` (public https tunnel), `HEYKOALA_AGENT_CONFIG_SECRET`, `HEYKOALA_EVENTS_SECRET`, `HEYKOALA_FROM_NUMBER`, `HEYKOALA_SIP_TRUNK_ID`, `HEYKOALA_OUTBOUND_ALLOWED_NUMBERS=<your test number only>`, `HEYKOALA_OUTBOUND_DISPATCH_TOKEN=<generated>`, and `HEYKOALA_OUTBOUND_ENABLED=true`. Consider `HEYKOALA_NOISE_CANCELLATION_PROVIDER=krisp` for the first call.
2. Start the backend and the tunnel; confirm `https://<tunnel>/api/health` works from outside.
3. Seed a synthetic invoice (`POST /api/invoices/seed`); pick its UUID.
4. Dispatch once:
   ```powershell
   $h = @{ "Idempotency-Key" = [guid]::NewGuid().ToString(); "X-RecoverAI-Call-Token" = $env:CALL_TOKEN }
   Invoke-RestMethod -Method Post http://127.0.0.1:8000/api/outbound/calls -Headers $h -ContentType application/json `
     -Body (@{ invoice_id = "<uuid>"; destination_number = "<your test number>"; confirm = $true } | ConvertTo-Json)
   ```
5. Answer; expect the recording notice, then the AI greeting identifying itself as an AI. Check `GET /api/outbound/calls/{id}`: ids stored, `callback_received_at` set. Watch the log for the config callback and events (rejected events log only key names).
6. If events are rejected with `UNKNOWN_VOICE_EVENT`, copy the logged key names to the Hey Koala mentor and adjust `voice_event_service.py` constants.
7. Do **not** re-send on a timeout; check the provider, then use `resolve-unknown`.
8. Set `HEYKOALA_OUTBOUND_ENABLED=false` afterwards.

## Language (B7)
`POST /api/outbound/calls` accepts `language_code` (`en-IN` default, `kn-IN`, `hi-IN` when enabled). It is validated before anything is stored, persisted on the call (and its linked session) **before dispatch**, and read by the per-call config callback, because `/call` carries no metadata. The request sent to HeyKoala is unchanged; no language field is added to it. The callback returns that language's Sarvam STT/TTS configuration and an outbound greeting in the same language (the AI introduces itself as calling on behalf of the supplier). A call whose stored language is unknown or has been disabled is denied (`{"allow": false}`) rather than defaulting. **Mock-tested only:** a live outbound call in Kannada/Hindi has not been made; live-test it separately with a consenting number after the browser checklist in `docs/MULTILINGUAL_VOICE.md`. Phone transcripts still have no automatic source, so Kannada/Hindi phone analysis needs entries supplied by an operator.

## Reliability (B8)
The outbound `/call` request takes its noise-cancellation fields from the same function as the browser `/webCall` request (reference unchanged: enabled, `krisp_viva`, level 75; the request's key set is unchanged), and the outbound callback serves the same validated `vad_config` and confirmation/uncertainty prompt as the browser channel. Phone-specific limits are unchanged: `participant_joined` still does not prove the customer answered, there is still no automatic phone-transcript source, and no live outbound call has been verified. `krisp_viva` is billed extra by LiveKit and its provisioning is unverified; set `HEYKOALA_NOISE_CANCELLATION_PROVIDER=krisp` to avoid it. See `docs/VOICE_RELIABILITY_TEST.md` (Test G for the live phone check).

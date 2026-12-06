# RecoverAI Architecture

## Purpose
RecoverAI helps B2B suppliers learn why customers have not paid overdue invoices and converts the identified blockers into actionable resolution tasks.

## Implementation status
| Component | Status |
|---|---|
| FastAPI backend, SQLite database, SQLAlchemy models | **IMPLEMENTED (B1)** |
| Health, invoices (list/detail/seed), tasks (create/list) APIs | **IMPLEMENTED (B1)** |
| Invoice activity log (written on seed, CSV import and task creation) | **IMPLEMENTED**; readable via timeline endpoint (B2) |
| Versioned SQLite migrations (`schema_migrations`) | **IMPLEMENTED (B2)** |
| CSV invoice import, search/filter/sort, due-date logic, dashboard summary, invoice timeline | **IMPLEMENTED (B2)** |
| Hey Koala browser voice sessions: create (`/webCall`), session/transcript persistence, agent-config callback, lifecycle webhook | **IMPLEMENTED + mock-tested (B3)**. **Not yet verified against a live provider session.** |
| AI invoice analysis via ForgeX model gateway (prompt, validation, persistence, endpoints) | **IMPLEMENTED + mock-tested (B4)**. **Live gateway not yet verified** |
| Hey Koala event-webhook payload field names | **ASSUMED / UNVERIFIED** (provider blocker; see below) |
| Outbound PSTN phone calling | **NOT SUPPORTED** (the `/webCall` API only creates browser rooms) |
| Amazon Bedrock reasoning (via ForgeX gateway) | PLANNED |
| Deterministic policy engine + human approval | PLANNED |
| Zespan integration | PLANNED, subject to supported access |
| Frontend (React/Vite/TS) | Owned by Darshan; not part of B1 |

## High-level architecture
Modular monolith: React SPA -> REST/JSON (`/api`) -> FastAPI -> SQLAlchemy -> SQLite.

```
Frontend (Darshan) --HTTP/JSON--> FastAPI routes -> repositories/services -> SQLite
```
- **Frontend**: dashboards, voice UI, analysis views, task screens. Formats paise into rupees.
- **Backend**: validation, persistence, business rules, (later) provider integrations. Holds all credentials.
- **Database**: single SQLite file, system of record for invoices, tasks and activity history.

## Current data flow
1. Client calls `POST /api/invoices/seed` to load 8 synthetic invoices (idempotent; writes activity logs).
2. Client reads invoices via `GET /api/invoices[/{id}]`.
3. Client creates a resolution task via `POST /api/tasks`; the backend validates the invoice reference, stores the task and logs `TASK_CREATED`.

## B2 flows
- **CSV import**: route reads the upload with a 5 MB cap -> `csv_import_service` decodes UTF-8(-BOM), parses with the stdlib `csv` module (strict), validates headers, then validates each row independently (Decimal INR -> paise, ISO dates, `InvoiceCreate`). Duplicates are detected in-file and against the DB (one `IN` query, case-insensitive). Each valid row is inserted with its `INVOICE_IMPORTED` activity inside a savepoint; the unique constraint is the final guard. A per-row report is returned. Note (found in B5): with Python's `sqlite3` driver, releasing a SAVEPOINT commits, so each created row (invoice + its activity, written together) is durable as soon as its row finishes; this is consistent with the documented partial-import behaviour, but it means a crash mid-file leaves the earlier rows imported rather than rolling the whole file back. Re-uploading the same file is safe (duplicates are skipped).
- **Invoice queries**: `invoice_service` validates filters/sort against whitelists and calls `repositories.list_invoices`, which builds one filtered SQL query (search via escaped `ILIKE`, count + page). Derived fields (`balance_due_paise`, `days_overdue`, ...) are computed per row in Python from the business date.
- **Business date**: `app/api/deps.py` derives "today" from a UTC clock and `BUSINESS_TIMEZONE` (zoneinfo). Tests inject `app.state.clock`.
- **Dashboard**: `dashboard_service` calls one conditional-aggregation SQL statement for all invoice metrics and ageing buckets, plus one task count query. No per-metric round trips.
- **Timeline**: invoice existence check, then a paginated query over `activity_logs` ordered newest first; sensitive-looking metadata keys are filtered.

## B3 voice flow (browser session)
1. Frontend `POST /api/voice/sessions` (+ `Idempotency-Key`). The backend validates the invoice (open balance), inserts a `CREATING` session and **commits**, then calls Hey Koala `POST /webCall` with `X-API-Key` (no retries). Metadata is built from the database only.
2. On success the room fields are saved (never the token), the session becomes `READY`, activity `VOICE_SESSION_CREATED` is written, and the token is returned once to the frontend (`no-store`).
3. The frontend joins the room with the Hey Koala SDK using the token. The Hey Koala agent, dispatched into the room, **POSTs to our agent-config callback** (`/api/voice/agent-config/{secret}`) with `{room_name, phone_number, metadata}`; we look the session up by `metadata.session_id`, re-read the invoice from the DB and return the system prompt (`app/prompts/heykoala_agent.md`), STT/LLM/TTS/VAD config, no tools, and the event-webhook URL. The callback may arrive before step 2 finishes, which is why the session is committed first.
4. Hey Koala posts room lifecycle events to `/api/voice/events/{secret}`; they are deduplicated, stored, and applied to the session (`ACTIVE`, `ENDED`, joined/left timestamps) atomically with activity logging. Events for a not-yet-matched room are kept and applied when the room is saved.
5. The frontend posts each **final** SDK transcript entry to `/api/voice/sessions/{id}/transcript` (idempotent by `client_entry_id`). B4 will read these entries.

Failure handling: a confirmed provider failure -> `FAILED`; a timeout/dropped connection after the request was sent -> `CREATION_UNKNOWN` (a room may exist; never retried automatically). Callback secrets are path segments compared in constant time because the OpenAPI spec documents no signature scheme.

**Integration blockers for the Hey Koala mentor**: (1) the call-event webhook payload (event-type field name, participant identity field, event id, timestamp, any signature header) is undocumented; (2) the config-callback *response* schema is documented only in the organiser guide; (3) which STT/LLM/TTS providers are enabled for our account (`GET /providers`).

## B4 analysis flow (implemented, mock-tested)
`POST /api/voice/sessions/{id}/analyze` -> `analysis_service`:
1. Validate `Idempotency-Key`; reuse an existing result for the same key (no model call).
2. Require an `ENDED` session, its invoice (from the DB, never the request) and >= 1 **final** transcript entry, ordered by `sequence`; enforce `FORGEX_MODEL_MAX_TRANSCRIPT_ENTRIES/_CHARS` (no silent truncation).
3. Sanitise an inference copy (`transcript_privacy`: emails, phones, OTPs, PAN/Aadhaar-like, bank accounts, Luhn-valid cards, credentials; invoice numbers/amounts/dates kept). Originals are untouched. Fingerprint the sanitised transcript (SHA-256).
4. Commit a `PROCESSING` `voice_analyses` row, then make **one** request through `model_gateway_service` (OpenAI SDK, custom base URL, JSON-Schema structured output, no tools, SDK retries off). System instructions come from `prompts/invoice_analysis.md`; invoice + transcript travel as a JSON data block in the user message.
5. Validate: strict Pydantic (`extra=forbid`) -> evidence verification (ids, speakers, exact quotes) -> contradiction checks (rejected, never repaired) -> downgrade to `UNDETERMINED` when a blocker has no evidence -> backend human-review rules.
6. Commit `COMPLETED` + result + usage + `VOICE_ANALYSIS_COMPLETED` activity atomically; any failure commits `FAILED` + `VOICE_ANALYSIS_FAILED`.
The analysis never writes invoice payment fields, tasks or any external action. **B5 (policy engine) will consume `result.human_review_required`, `detected_blocker` and `recommended_action_type`** to create approval-gated resolution tasks; B4 deliberately does not.

Status: tested end to end with a mocked gateway. The live ForgeX gateway has **not** been exercised from this environment (no key configured); run `backend/scripts/smoke_test_bedrock_analysis.py` with a key.

## B5 policy and approval flow (implemented, mock-tested)
analysis (B4) -> `policy_engine.evaluate_policy` (pure Python rules P1-P15, versioned) -> human decision via `POST /api/analyses/{id}/review` -> `review_service` re-loads analysis + invoice, **re-evaluates the policy**, and in one transaction writes the review, the resolution task (linked to analysis / review / session / invoice) and the audit events -> task lifecycle via `PATCH /api/tasks/{id}`.
Authority split: the model recommends; **Python enforces**; a human approves; the **database** owns payment status and balances (no B5 code path writes them). Duplicate protection is layered: `Idempotency-Key`, partial unique indexes (one terminal decision per analysis; one task per analysis and per review), application checks. Webhook delivery is idempotent and atomic (see `docs/DATA_MODEL.md`). **Zespan is not integrated** (no documentation or credentials were available; see `docs/POLICY_ENGINE.md`). **No authentication yet**: reviewer identity is an unverified label.

## B6 outbound telephony (implemented, mock-tested, NOT live-verified)
Separate from browser WebCall. `POST /api/outbound/calls` (server-side token + allowlist + explicit confirm + eligible invoice) -> commit an `outbound_calls` row and a linked `voice_session` -> **one** non-retried `POST /call` to Hey Koala with a per-call callback URL -> state `ACCEPTED`/`FAILED`/`OUTCOME_UNKNOWN` from the per-number result. The provider agent then calls `POST /api/outbound/agent-config/{secret}/{call_id}` (phone-call prompt) and posts room events to the existing events endpoint; events update the linked session and mirror onto the call (`ROOM_ACTIVE`, `COMPLETED`), never regressing terminal states. After the session is `ENDED` and has transcript entries the call enters the unchanged B4 analysis -> B5 policy -> human approval pipeline; phone conversations never alter invoices or create tasks by themselves. Known gap: no automatic phone-transcript source (the provider's `/recordings` response format is unspecified). See `docs/OUTBOUND_TELEPHONY.md`.

## B7 multilingual voice (implemented, mock-tested, provider-capability-verified, NOT live-verified)
One typed `LanguageProfile` layer (`language_profiles.py`) drives both channels: the language chosen at session/call creation is persisted (before any provider call), and the browser (`/api/voice/agent-config`) and outbound (`/api/outbound/agent-config/.../{call_id}`) callbacks read it **only from the persisted record**, build HeyKoala's `stt_config` / `tts_config` (Sarvam, via HeyKoala), and deny rather than default when the language is unknown or disabled. The prompts get a language section plus an uncertain-speech/confirmation section. Transcripts keep their original script; B4 quotes must be exact original-language text (Unicode NFC + whitespace matching). `GET /api/voice/languages` reports readiness from config + a cached, operator-triggered provider check (`scripts/diagnose_heykoala_languages.py` runs the same check). Not built: automatic language switching, a direct Sarvam integration. See `docs/MULTILINGUAL_VOICE.md`.

## Planned integrations (not implemented)## Planned integrations (not implemented)
- **Hey Koala**: implemented in B3 (see above); outbound PSTN calling remains unsupported.
- **Bedrock**: transcript/invoice analysis -> blocker classification -> recommended actions. Model output is validated before use.
- **Policy engine**: deterministic Python rules decide what needs human approval. Verbal payment promises never mark an invoice paid.
- **Zespan**: only where supported access exists.

## Error handling
Consistent envelope `{"error": {"code", "message", "details"}}`. Validation -> 422, missing resources -> 404, database failures -> 503, unexpected -> 500 with a generic message. Details are logged server-side only; no stack traces are returned.

## Security assumptions
Single trusted business, local development, no authentication. CORS restricted to configured origins. Secrets come only from environment variables.

## Hackathon limitations
No authentication/authorisation, no user or role management, no multi-tenant isolation, lightweight custom migrations only (no Alembic), no production hardening, no comprehensive privacy controls, the seed endpoint is open, SQLite only.

## Future production improvements
Authentication and role-based access, tenant isolation, Alembic migrations, PostgreSQL, disabling/protecting the seed endpoint, audit-log read API, background job processing, rate limiting, observability, data-retention and privacy controls.

## B8 voice reliability (implemented, mock-tested, NOT live-verified)
`app/core/voice_reliability.py` centralises (a) the noise-cancellation fields, used by BOTH the browser `/webCall` and outbound `/call` request builders so they cannot drift (reference unchanged: enabled, `krisp_viva`, 75; a provider is never substituted), and (b) the validated VAD configuration (`HEYKOALA_VAD_PROFILE` + JSON overrides; the reference profile is the pre-B8 value set and the default; three candidate profiles are untested). Both callbacks serve the same `vad_config`. The agent prompts carry a confirmation/uncertainty protocol, and B4 downgrades blockers supported only by the assistant's own lines. The browser SDK exposes no microphone-constraint option, so browser-side noise suppression cannot be controlled from RecoverAI (open question for HeyKoala). See `docs/VOICE_RELIABILITY_TEST.md`.

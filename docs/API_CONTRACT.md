# RecoverAI API Contract (B1 + B2 + B3 + B4)

**This is the canonical source of truth for frontend integration.** Endpoint or field changes must update this file and notify the frontend owner (Darshan).

Base URL (local): `http://127.0.0.1:8000` — all endpoints are under `/api`. Interactive docs: `/docs`.
No authentication in B1. Content type: JSON.

## Conventions
- **Money**: integer **paise** (`amount_paise`). ₹1,25,000 = `12500000`. The frontend formats to rupees; never use floats.
- **Dates** (`invoice_date`, `due_date`): `YYYY-MM-DD`.
- **Timestamps** (`created_at`, `updated_at`, `due_at`, `timestamp_utc`): ISO 8601 UTC with `Z`, e.g. `2026-12-05T08:30:00.123456Z`. When sending `due_at`, a timezone is **required** (`Z` or offset); it is normalised to UTC. Naive values are rejected (422).
- **IDs**: UUID strings.
- **Business date / timezone**: "today" for overdue logic is the current date in `BUSINESS_TIMEZONE` (default `Asia/Kolkata`), never the server's local time. Date-only fields are never converted to timestamps.
- **Invoice numbers** are stored trimmed and **upper-case** (`inv-1 ` -> `INV-1`); uniqueness and CSV duplicate checks are case-insensitive.
- **Pagination**: query `limit` (default 50, 1–100) and `offset` (default 0, >= 0). Responses: `{"items": [...], "total": N, "limit": L, "offset": O}`. Invoices are ordered by `invoice_number`; tasks by `created_at` descending.
- **Errors**: `{"error": {"code": "STRING", "message": "text", "details": null | [{"field","message"}]}}`

| Status | code | Meaning |
|---|---|---|
| 404 | `INVOICE_NOT_FOUND` | Unknown invoice id (path, or `invoice_id` in a task body) |
| 403 | `SEED_DISABLED` | Seeding disabled via config |
| 422 | `VALIDATION_ERROR` | Invalid body/query; `details` lists fields |
| 422 | `INVALID_FILTER` | Bad enum filter / `sort_by` / `sort_order`; `details` = `{field, allowed[]}` |
| 422 | `INVALID_DATE_RANGE` | `due_date_from` is after `due_date_to` |
| 400 | `INVALID_CSV_FILE` | Not a `.csv`, empty, binary, or no header row |
| 400 | `CSV_INVALID_ENCODING` | Not UTF-8 / UTF-8-BOM |
| 400 | `CSV_MALFORMED` | CSV syntax error (e.g. unterminated quote) |
| 413 | `CSV_FILE_TOO_LARGE` | Upload over 5 MB |
| 422 | `CSV_MISSING_HEADERS` | `details.missing[]` lists absent required columns |
| 422 | `CSV_DUPLICATE_HEADERS` | `details.duplicates[]` |
| 422 | `CSV_TOO_MANY_ROWS` | More than 1,000 data rows |
| 404 | `VOICE_SESSION_NOT_FOUND` | Unknown voice session id |
| 422 | `VOICE_SESSION_INVALID` | Missing/invalid `Idempotency-Key` |
| 409 | `VOICE_SESSION_ALREADY_CREATED` | Same `Idempotency-Key` already used; `details.session_id`/`status` returned, never a token |
| 409 | `INVOICE_NOT_ELIGIBLE_FOR_VOICE` | Invoice has no outstanding balance (paid / cancelled / settled) |
| 503 | `HEYKOALA_CONFIG_MISSING` | Server lacks voice settings; `details.missing_settings` lists names only |
| 502 | `HEYKOALA_AUTHENTICATION_FAILED` / `HEYKOALA_REQUEST_REJECTED` / `HEYKOALA_INVALID_RESPONSE` | Provider refused / rejected / returned unusable data |
| 503 | `HEYKOALA_UNAVAILABLE` | Provider 429/5xx or unreachable (nothing was sent) |
| 504 | `HEYKOALA_TIMEOUT` | Timed out after sending; session is `CREATION_UNKNOWN`, not retried |
| 404 | `CALLBACK_AUTHENTICATION_FAILED` | Wrong callback secret (deliberately looks like "not found") |
| 422 | `CALLBACK_INVALID_PAYLOAD` / `UNKNOWN_VOICE_EVENT` | Bad callback body / unsupported event type |
| 409 | `TRANSCRIPT_INVALID` | Session state does not accept transcript entries (e.g. `FAILED`) |
| 413 | `REQUEST_TOO_LARGE` | `/api/voice/*` body over 64 KB |

Duplicate webhook events and duplicate transcript entries are **not errors**: they return `200` with `status: "duplicate"` / `result: "DUPLICATE"` (so `DUPLICATE_VOICE_EVENT` and `TRANSCRIPT_DUPLICATE` codes are intentionally unused).
| 503 | `DATABASE_ERROR` | Database failure |
| 500 | `INTERNAL_ERROR` | Unexpected error |

## Enums
- `payment_status`: `UNPAID`, `PARTIALLY_PAID`, `PAID`, `CANCELLED`
- `workflow_status`: `NOT_STARTED`, `IN_PROGRESS`, `ACTION_REQUIRED`, `AWAITING_CUSTOMER`, `CLOSED`
- `source`: `DEMO`, `CSV`, `MANUAL`
- `blocker_type`: `MISSING_PO`, `MISSING_GRN`, `INVOICE_MISMATCH`, `QUANTITY_DISPUTE`, `APPROVAL_PENDING`, `PROMISE_TO_PAY`, `CLAIMED_ALREADY_PAID`, `WRONG_CONTACT`, `NO_COMMITMENT`, `OTHER` (nullable)
- `task_type`: `VERIFY_AND_SEND_DOCUMENT`, `REVIEW_INVOICE_DISPUTE`, `VERIFY_PAYMENT`, `SCHEDULE_FOLLOW_UP`, `CONTACT_CORRECT_PERSON`, `MANUAL_REVIEW`
- `priority`: `LOW`, `MEDIUM`, `HIGH`, `URGENT`
- task `status`: `OPEN`, `IN_PROGRESS`, `AWAITING_APPROVAL`, `COMPLETED`, `CANCELLED`

`payment_status` and `workflow_status` are separate; a promise to pay never means `PAID`.

---

## IMPLEMENTED

### GET /api/health
`200` (or `503` with `status: "degraded"`, `database: "unavailable"` if the DB check fails)
```json
{"status": "ok", "service": "recoverai-api", "database": "ok", "timestamp_utc": "2026-12-05T08:30:00.000000Z"}
```

### POST /api/invoices/seed
Development/demo only; must be protected or disabled before production. No body. Inserts the 8 synthetic invoices INV-1042 … INV-1049 that are missing; never overwrites existing invoices; idempotent. All have `is_demo: true`, `source: "DEMO"`, due dates relative to today. INV-1042 = ABC Foods Pvt. Ltd., `12500000` paise.
```json
{"inserted_count": 8, "skipped_count": 0, "total_count": 8}
```
A repeat call returns `{"inserted_count": 0, "skipped_count": 8, "total_count": 8}`.

### GET /api/invoices
Paginated, filterable, sortable list. All parameters optional and combinable.

| Param | Values |
|---|---|
| `search` | case-insensitive substring of `invoice_number`, `customer_name` or `contact_name` (max 100 chars) |
| `payment_status` | `UNPAID` `PARTIALLY_PAID` `PAID` `CANCELLED` |
| `workflow_status` | see enums |
| `blocker_type` | see enums |
| `source` | `DEMO` `CSV` `MANUAL` |
| `overdue_only` | `true` = only invoices with an open balance and `due_date` before today (business date) |
| `due_date_from`, `due_date_to` | `YYYY-MM-DD`, inclusive; from > to -> `INVALID_DATE_RANGE` |
| `sort_by` | `due_date` `invoice_date` `amount_paise` `customer_name` `invoice_number` (default) `created_at` |
| `sort_order` | `asc` (default) / `desc` |
| `limit` / `offset` | default 50 (max 100) / 0 |

Ties are broken by `invoice_number`, then `id`, so pagination is stable. `total` is the count **after** filtering.
```json
{"items": [ <Invoice> ], "total": 8, "limit": 50, "offset": 0}
```
Example: `GET /api/invoices?payment_status=UNPAID&overdue_only=true&sort_by=due_date&limit=20`

### GET /api/invoices/{invoice_id}
`200` Invoice (expanded shape below), or `404 INVOICE_NOT_FOUND`.

**Invoice object**
```json
{
  "id": "9d9aaa0e-25b3-4f83-822a-e4ae28153621",
  "invoice_number": "INV-1042",
  "customer_name": "ABC Foods Pvt. Ltd.",
  "contact_name": "Ravi Kulkarni",
  "contact_email": "accounts@abcfoods.example",
  "contact_phone": "+91 90000 00001",
  "amount_paise": 12500000,
  "paid_amount_paise": 2500000,
  "balance_due_paise": 10000000,
  "currency": "INR",
  "invoice_date": "2026-09-21",
  "due_date": "2026-11-05",
  "payment_status": "UNPAID",
  "workflow_status": "NOT_STARTED",
  "blocker_type": null,
  "source": "DEMO",
  "is_demo": true,
  "created_at": "2026-12-05T07:57:46.357751Z",
  "updated_at": "2026-12-05T07:57:46.357754Z",
  "days_overdue": 30,
  "is_overdue": true,
  "is_due_soon": false
}
```
`contact_*` and `blocker_type` may be `null`.

**New in B2** (additive; no B1 field changed): `paid_amount_paise`, `balance_due_paise`, `days_overdue`, `is_overdue`, `is_due_soon`.
- `balance_due_paise = amount_paise - paid_amount_paise` (derived, not stored).
- Payment invariants: `UNPAID` -> paid 0; `PARTIALLY_PAID` -> 0 < paid < amount; `PAID` -> paid = amount; `CANCELLED` keeps its recorded paid amount but is excluded from all outstanding/overdue figures.
- An invoice is **overdue** only if it is `UNPAID`/`PARTIALLY_PAID` with balance > 0 and `due_date` < today (business date). Due today is *not* overdue. `days_overdue = today - due_date` when overdue, else `0`.
- `is_due_soon`: open balance and `due_date` from today through today + 7 days inclusive.

### POST /api/tasks
`201` with the created Task. Writes a `TASK_CREATED` activity record.
```json
{
  "invoice_id": "<invoice uuid>",
  "title": "Send PO copy",
  "description": "optional",
  "task_type": "VERIFY_AND_SEND_DOCUMENT",
  "priority": "MEDIUM",
  "status": "OPEN",
  "assigned_to": null,
  "due_at": "2026-12-10T10:00:00+05:30",
  "requires_approval": false
}
```
Required: `invoice_id`, `title` (non-blank), `task_type`. Defaults: `priority=MEDIUM`, `status=OPEN`, `requires_approval=false`. Unknown invoice -> `404 INVOICE_NOT_FOUND`; invalid enum / blank title / naive `due_at` -> `422`.

**Task object**
```json
{
  "id": "94a1721e-6f21-46c0-9cdd-9e8a35bc5d01",
  "invoice_id": "<invoice uuid>",
  "title": "Send PO copy",
  "description": null,
  "task_type": "VERIFY_AND_SEND_DOCUMENT",
  "priority": "MEDIUM",
  "status": "OPEN",
  "assigned_to": null,
  "due_at": "2026-12-10T04:30:00Z",
  "requires_approval": false,
  "created_at": "2026-12-05T07:57:46.769702Z",
  "updated_at": "2026-12-05T07:57:46.769704Z"
}
```

### GET /api/tasks?limit=50&offset=0
`{"items": [ <Task> ], "total": N, "limit": L, "offset": O}`

### POST /api/invoices/import
`multipart/form-data` with one field `file` (a `.csv`, UTF-8 or UTF-8-BOM, max 5 MB, max 1,000 data rows).

**Columns** (header names are trimmed and case-insensitive; order is free):
- Required: `invoice_number`, `customer_name`, `amount_inr`, `invoice_date`, `due_date`
- Optional: `contact_name`, `contact_email`, `contact_phone`, `paid_amount_inr`
- Any other column is ignored and listed in `ignored_columns`. A `payment_status` column is **not** accepted: status is derived from `paid_amount_inr` (empty/0 -> `UNPAID`; 0 < paid < amount -> `PARTIALLY_PAID`; paid = amount -> `PAID`).

```csv
invoice_number,customer_name,amount_inr,invoice_date,due_date,contact_name,contact_email,contact_phone,paid_amount_inr
INV-2001,ABC Foods Pvt Ltd,125000.00,2026-11-01,2026-11-30,Rahul,test@example.com,+919876543210,25000.00
INV-2002,Udupi Packaging Works,92000.00,2026-11-02,2026-11-25,Anil,anil@example.com,+919876543211,0
```
**Rules**: amounts are plain INR decimals with at most 2 decimals (no currency symbols or thousands separators), converted exactly to paise (`125000.00` -> `12500000`); invoice amount > 0; paid >= 0 and <= amount; dates `YYYY-MM-DD` (past due dates are fine, due date may not precede invoice date); email validated when present; phone kept as a string. Imported invoices get `source=CSV`, `is_demo=false`, `workflow_status=NOT_STARTED`, `blocker_type=null`.

**Partial import**: each row is validated independently; valid rows are imported even if others fail. Row numbers are physical CSV line numbers (header = 1, first data row = 2). One `INVOICE_IMPORTED` activity is written per created invoice (atomically with it); none for skipped/rejected rows.

**Row statuses**: `CREATED`, `SKIPPED_EXISTING` (invoice number already in DB; existing record never modified), `SKIPPED_DUPLICATE_IN_FILE` (same number earlier in the file; first occurrence wins), `REJECTED`. Re-uploading the same file creates nothing new.

Response `200` (file-level failures use the error envelope instead):
```json
{
  "status": "completed_with_errors",
  "total_rows": 3,
  "created_count": 2,
  "skipped_existing_count": 0,
  "skipped_duplicate_in_file_count": 0,
  "rejected_count": 1,
  "ignored_columns": [],
  "results": [
    {"row_number": 2, "invoice_number": "INV-2001", "status": "CREATED", "message": "Invoice imported successfully", "errors": []},
    {"row_number": 4, "invoice_number": "INV-2003", "status": "REJECTED",
     "message": "Invalid invoice_date: is not a valid calendar date",
     "errors": [{"field": "invoice_date", "message": "Invalid invoice_date: is not a valid calendar date"}]}
  ]
}
```
`status` is `completed` when `rejected_count` is 0, otherwise `completed_with_errors`. Skips are not errors.

### GET /api/invoices/{invoice_id}/timeline?limit=50&offset=0
Activity history for one invoice, **newest first** (`created_at` desc). `404 INVOICE_NOT_FOUND` if unknown.
```json
{"items": [{"id": "...", "invoice_id": "...", "event_type": "INVOICE_IMPORTED",
            "description": "Invoice INV-2001 imported from CSV.",
            "metadata": {"source": "CSV", "invoice_number": "INV-2001", "row_number": 2},
            "created_at": "2026-12-05T09:00:59.590974Z"}],
 "total": 1, "limit": 50, "offset": 0}
```
Current `event_type` values: `INVOICE_SEEDED`, `INVOICE_IMPORTED`, `TASK_CREATED`. `metadata` may be `null`; keys that look like contact/secret data are never returned.

### GET /api/dashboard/summary
Every figure is computed from the database at request time. All `*_paise` values are integers.
```json
{
  "as_of_date": "2026-12-05", "business_timezone": "Asia/Kolkata",
  "total_invoice_count": 8, "active_invoice_count": 8,
  "unpaid_invoice_count": 6, "partially_paid_invoice_count": 1,
  "paid_invoice_count": 1, "cancelled_invoice_count": 0,
  "total_invoiced_amount_paise": 0, "total_paid_amount_paise": 0,
  "total_outstanding_amount_paise": 0, "total_overdue_amount_paise": 0,
  "overdue_invoice_count": 0, "due_soon_invoice_count": 0,
  "open_task_count": 0, "unresolved_blocker_count": 0,
  "ageing_buckets": [
    {"bucket": "1-30", "min_days_overdue": 1, "max_days_overdue": 30, "invoice_count": 0, "outstanding_amount_paise": 0},
    {"bucket": "31-60", "min_days_overdue": 31, "max_days_overdue": 60, "invoice_count": 0, "outstanding_amount_paise": 0},
    {"bucket": "61-90", "min_days_overdue": 61, "max_days_overdue": 90, "invoice_count": 0, "outstanding_amount_paise": 0},
    {"bucket": "90+", "min_days_overdue": 91, "max_days_overdue": null, "invoice_count": 0, "outstanding_amount_paise": 0}
  ]
}
```
(Values above are placeholders to show the shape.)

| Metric | Definition |
|---|---|
| `total_invoice_count` | all invoices; `active_invoice_count` excludes `CANCELLED` |
| `*_invoice_count` by status | invoices with that `payment_status` |
| `total_invoiced_amount_paise` | sum of `amount_paise`, non-cancelled |
| `total_paid_amount_paise` | sum of `paid_amount_paise`, non-cancelled |
| `total_outstanding_amount_paise` | sum of `amount - paid` for `UNPAID`/`PARTIALLY_PAID` |
| `total_overdue_amount_paise` / `overdue_invoice_count` | outstanding balance / count of those with `due_date` < today |
| `due_soon_invoice_count` | open-balance invoices due today through today + 7 days, inclusive |
| `open_task_count` | tasks `OPEN`, `IN_PROGRESS` or `AWAITING_APPROVAL` |
| `unresolved_blocker_count` | open-balance invoices with non-null `blocker_type` |
| `ageing_buckets` | overdue open balances grouped by days overdue; bucket amounts sum to `total_overdue_amount_paise` |

## IMPLEMENTED — Voice (B3, Hey Koala Web Call)

This is a **browser voice room**, not a phone call: RecoverAI does **not** dial customers (no PSTN/outbound calling).
Verification legend used below: **[SPEC]** verified against the official OpenAPI (`https://worker.heykoala.ai/openapi.json`, v2.0.0); **[GUIDE]** taken from the ForgeX organiser guide, not defined in the OpenAPI; **[ASSUMED]** unverified, awaiting the Hey Koala mentor. Nothing here has yet been verified against a live provider session.

### POST /api/voice/sessions
Creates a real Hey Koala web-call room for one invoice and returns the browser token.

Headers: `Idempotency-Key: <unique string, 8-128 chars [A-Za-z0-9_.:-]>` (**required**; generate a fresh one for each genuinely new session, e.g. a UUID; reuse the same key only to *replay*, which returns 409 and never a second room).
```json
{"invoice_id": "<invoice UUID, not the invoice number>", "participant_name": "RecoverAI Demo Participant"}
```
`participant_name` is optional (default shown). Unknown fields (including `participant_identity` or any invoice data) are rejected with 422: the backend generates the identity (`recoverai-user-<uuid>`) and builds all invoice metadata from the database.

`201`:
```json
{
  "session_id": "<uuid>", "provider": "HEYKOALA",
  "room_name": "webcall-heykoala-...", "agent_name": "...",
  "participant_identity": "recoverai-user-<uuid>", "participant_name": "RecoverAI Demo Participant",
  "status": "READY", "token": "<ephemeral provider token>", "created_at": "2026-12-05T09:00:00.000000Z"
}
```
- **`token` is returned only in this response.** It is never stored, never returned by any other endpoint, and the response is `Cache-Control: no-store`. Pass it to the Hey Koala browser SDK immediately; do not persist it in `localStorage`, logs or analytics. If the page reloads, create a new session (new `Idempotency-Key`).
- `status` is normally `READY`; it can already be `ACTIVE` if the provider's lifecycle events arrived before the response was assembled. Handle both.
- Errors: 404 `INVOICE_NOT_FOUND`; 409 `INVOICE_NOT_ELIGIBLE_FOR_VOICE`; 409 `VOICE_SESSION_ALREADY_CREATED`; 422 validation / `VOICE_SESSION_INVALID`; 503 `HEYKOALA_CONFIG_MISSING`; 502/503/504 provider failures (see error table). Provider failure bodies are never passed through.

### GET /api/voice/sessions/{session_id}
```json
{"session_id": "...", "invoice_id": "...", "provider": "HEYKOALA", "room_name": "...", "agent_name": "...",
 "participant_identity": "...", "participant_name": "...", "status": "ACTIVE",
 "started_at": null, "ended_at": null, "participant_joined_at": null, "participant_left_at": null,
 "created_at": "...Z", "updated_at": "...Z", "failure_code": null, "failure_message": null}
```
Never contains the token. Timestamps are UTC (`Z`), nullable until the event occurs.

### POST /api/voice/sessions/{session_id}/transcript
Persist one **final** SDK transcript entry. Generate a fresh UUID `client_entry_id` per entry; resubmitting the same id is safe.
```json
{"client_entry_id": "<uuid>", "speaker": "user", "text": "We have not received the goods receipt note.", "is_final": true}
```
- `speaker`: 1-50 chars `[A-Za-z0-9_.:- ]` (use the SDK's label, e.g. `user`/`agent`). `text`: 1-4000 chars after trimming.
- `201 {"result": "CREATED", "entry": {...}}` — stored.
- `200 {"result": "DUPLICATE", "entry": {...}}` — id already stored for this session; the original is kept unchanged.
- `200 {"result": "IGNORED_NON_FINAL", "entry": null}` — `is_final: false` is never stored.
- `404 VOICE_SESSION_NOT_FOUND`; `409 TRANSCRIPT_INVALID` if the session is `CREATING`, `FAILED` or `CREATION_UNKNOWN` (accepted in `READY`, `ACTIVE`, `ENDED`; late finals after `room_finished` are allowed); `422` validation.
- `entry` = `{id, client_entry_id, sequence, speaker, text, is_final, created_at}`; `sequence` is the backend-assigned per-session order (1, 2, 3, …).

### GET /api/voice/sessions/{session_id}/transcript?limit=100&offset=0
`limit` 1-500 (default 100), `offset` >= 0. Ordered by `sequence` ascending (arrival order).
```json
{"session_id": "...", "items": [ <entry> ], "total": 7, "limit": 100, "offset": 0}
```

### Voice session statuses
| Status | Meaning | Set by |
|---|---|---|
| `CREATING` | local record created, provider call in flight | `POST /api/voice/sessions` |
| `READY` | provider created the room and returned a token | successful `/webCall` response |
| `ACTIVE` | room started, or **this session's** participant joined | `room_started` / `participant_joined` (own identity) |
| `ENDED` | room finished | `room_finished` |
| `FAILED` | provider confirmed failure; no usable token | provider 4xx/5xx/429, invalid 2xx body, connection refused |
| `CREATION_UNKNOWN` | timeout / dropped connection after the request was sent; a room may exist | request timeout, read error. **Never retried automatically** — create a new session with a new `Idempotency-Key` |

`ENDED` is terminal (late/out-of-order `room_started` or `participant_joined` never reopen it). `participant_left` only sets `participant_left_at`.

### Provider callbacks (called by Hey Koala, not by the frontend)
Callback URLs contain a high-entropy secret **path segment** (no signature scheme is documented). Compared in constant time; wrong secret -> `404`. Never expose these URLs or secrets to the browser.

**POST `/api/voice/agent-config/{HEYKOALA_AGENT_CONFIG_SECRET}`** — request **[SPEC]**: `{"room_name": "...", "phone_number": null, "metadata": {"session_id": "...", ...}}` (metadata is what we sent to `/webCall`). Only `metadata.session_id` is used (to find the session); every invoice fact is re-read from the database. Response **[GUIDE]**: `system_prompt`, `model_type`, `first_message`, `uninterruptible_greeting`, `stt_config`, `llm_config`, `tts_config`, `tools` (`[]`), `mcp_servers` (`""`), `vad_config`, `call_event_webhook {webhook_url, call_events[4]}`. To refuse (unknown/ended session, room mismatch, invoice no longer payable) it returns `200 {"allow": false}` **[SPEC]**.

**POST `/api/voice/events/{HEYKOALA_EVENTS_SECRET}`** — events `room_started`, `room_finished`, `participant_joined`, `participant_left`. The payload field names `event_type`, `participant_identity`, `event_id`, `timestamp` are **[ASSUMED]** (only `room_name` is documented, **[SPEC]**) and live in one adapter (`voice_event_service.parse_event_payload`). Responses: `200 {"status": "processed"|"duplicate"|"unmatched"}`; `422 UNKNOWN_VOICE_EVENT` / `CALLBACK_INVALID_PAYLOAD`. Duplicates are deduplicated by `event_id` when present, else by a SHA-256 fingerprint of the scrubbed payload. Events for a room not yet matched are stored as `unmatched` and applied when the session's `room_name` is saved.

### New activity-timeline event types
`VOICE_SESSION_CREATED`, `VOICE_SESSION_STARTED`, `VOICE_SESSION_ENDED`, `VOICE_SESSION_FAILED` (also used for `CREATION_UNKNOWN`). Metadata contains only `voice_session_id` and, on failure, `failure_code`/`status`. Transcript text, tokens and secrets never appear in the timeline.

### F3 frontend checklist
1. Create a fresh `Idempotency-Key` (UUID) per "Start voice session" click; send `invoice_id` (UUID).
2. Use `room_name`/`token` from the 201 response to join through the Hey Koala SDK; keep the token in memory only.
3. For every SDK transcript event with `final == true`, generate a UUID and `POST .../transcript`; it is safe to retry the same UUID on network errors.
4. Poll `GET /api/voice/sessions/{id}` to show `status` (`READY`/`ACTIVE`/`ENDED`).
5. On 409 `INVOICE_NOT_ELIGIBLE_FOR_VOICE`, show "invoice has no outstanding balance". On `HEYKOALA_TIMEOUT`, tell the user the session state is uncertain and offer "start a new session".

## IMPLEMENTED — AI invoice analysis (B4)

Analyses a **completed** voice session's final transcript against its invoice using the ForgeX model gateway (OpenRouter-compatible, routed via Amazon Bedrock; default model `anthropic/claude-haiku-5.5`). See `docs/AI_ANALYSIS.md`. All model calls are server-side; the frontend never sees keys or prompts. **Tested with a mocked gateway only; see `AI_ANALYSIS.md` for the live-gateway status.**

### POST /api/voice/sessions/{session_id}/analyze
Headers: `Idempotency-Key: <unique string, 8-128 chars [A-Za-z0-9_.:-]>` (**required**). No request body: invoice context comes from the database, never from the client. One call = at most one model request.

- `201` — newly generated. `200` — the same key was used before: the stored result is returned with `"reused": true` and **no new model call** is made (this includes a stored `FAILED` result: retrying after a failure needs a **new** key).
- Requirements: the session must be `ENDED` and have at least one final transcript entry (B3).

```json
{
  "analysis_id": "<uuid>", "voice_session_id": "<uuid>", "invoice_id": "<uuid>",
  "status": "COMPLETED", "reused": false,
  "provider_gateway": "FORGEX_OPENROUTER",
  "requested_model": "anthropic/claude-haiku-5.5", "model": "anthropic/claude-haiku-5.5",
  "provider_response_id": "gen-...", "prompt_version": "1.0.0", "schema_version": "1.0.0",
  "result": {
    "detected_blocker": "MISSING_GRN",
    "conversation_outcome": "MISSING_DOCUMENT",
    "customer_reported_payment_status": "NOT_PAID",
    "recorded_invoice_payment_status": "UNPAID",
    "customer_explanation_summary": "...",
    "evidence": [{"transcript_entry_id": "<uuid>", "speaker": "user", "exact_quote": "..."}],
    "recommended_action_type": "VERIFY_AND_SEND_DOCUMENT",
    "recommended_action": "...",
    "promised_payment_date": null,
    "confidence_score": 0.92,
    "model_human_review_required": true,
    "human_review_required": true,
    "human_review_reason": "...",
    "human_review_triggers": ["external_document_handling"],
    "missing_information": ["..."],
    "validation_notes": []
  },
  "usage": {"input_tokens": 500, "output_tokens": 250, "total_tokens": 750, "latency_ms": 1800},
  "error": null,
  "created_at": "2026-12-05T09:00:00.000000Z", "completed_at": "2026-12-05T09:00:02.000000Z"
}
```
(values illustrative.) `model` is the model the provider *reported* (may be `null`); `provider_response_id`/`usage` are provider-reported and may be `null`. For `status: "FAILED"`: `result` is `null` and `error` is `{"code": "...", "message": "..."}`.

**Field meanings**
- `detected_blocker`: `MISSING_PO` `MISSING_GRN` `INVOICE_MISMATCH` `QUANTITY_DISPUTE` `APPROVAL_PENDING` `PROMISE_TO_PAY` `CLAIMED_ALREADY_PAID` `WRONG_CONTACT` `NO_COMMITMENT` `OTHER` `UNDETERMINED`. **`UNDETERMINED` is analysis-only** and is never a valid invoice `blocker_type`; the analysis does **not** write `blocker_type` on the invoice.
- `conversation_outcome`: `PROMISE_TO_PAY` `CLAIMED_ALREADY_PAID` `MISSING_DOCUMENT` `INVOICE_DISPUTE` `APPROVAL_PENDING` `WRONG_CONTACT` `DISCOUNT_REQUEST` `REQUESTED_HUMAN` `NO_COMMITMENT` `OTHER` `UNCLEAR`.
- `customer_reported_payment_status`: what the **customer said** — `CUSTOMER_CLAIMS_PAID` `PROMISE_TO_PAY` `NOT_PAID` `NOT_STATED` `UNCLEAR`. **Never** an authoritative payment status.
- `recorded_invoice_payment_status`: the invoice's **current** `payment_status` read from the database at request time (`UNPAID`, `PARTIALLY_PAID`, `PAID`, `CANCELLED`). Show the two statuses side by side and label the first "reported by customer".
- `recommended_action_type`: `VERIFY_AND_SEND_DOCUMENT` `REVIEW_INVOICE_DISCREPANCY` `VERIFY_DELIVERY_RECORD` `CHECK_PAYMENT_LEDGER` `CHECK_APPROVAL_STATUS` `SCHEDULE_FOLLOW_UP` `CONTACT_CORRECT_PERSON` `ESCALATE_TO_FINANCE` `MANUAL_REVIEW` `NO_ACTION_RECOMMENDED`. **Explanatory only: nothing is executed automatically.**
- `evidence`: up to 5 items; each `exact_quote` is verified server-side to appear verbatim (whitespace-normalised) in the referenced transcript entry of the named speaker. Unverifiable evidence fails the whole analysis.
- `confidence_score` (0-1): the **model's self-assessment**, not a calibrated probability or a verified accuracy. Do not display it as "92% accurate"; label it e.g. "model confidence".
- `promised_payment_date`: ISO date or `null`; only set for an explicit, determinable commitment. A promise never changes invoice payment fields.
- `model_human_review_required`: what the model asked for. `human_review_required`: the **final** value; the backend forces it to `true` for low confidence (< 0.75), `UNDETERMINED`/`OTHER`, payment claims, disputes, discount requests, wrong contact, human requested, document handling, incomplete evidence, ambiguous results, manual/escalated actions and suspected prompt injection. `human_review_triggers` lists which rules fired. Use `human_review_required`, not the model flag.
- `validation_notes`: non-empty when the backend downgraded or flagged the result (e.g. a blocker with no evidence is downgraded to `UNDETERMINED`).

**Errors** (standard envelope)
| Status | code | Meaning |
|---|---|---|
| 404 | `VOICE_SESSION_NOT_FOUND` | unknown session |
| 409 | `VOICE_SESSION_NOT_ENDED` | session is not `ENDED`; `details.status` |
| 409 | `TRANSCRIPT_NOT_AVAILABLE` | no final transcript entries |
| 422 | `TRANSCRIPT_TOO_LARGE` | over `FORGEX_MODEL_MAX_TRANSCRIPT_ENTRIES` / `_CHARS`; nothing is sent or truncated |
| 422 | `VALIDATION_ERROR` | missing/invalid `Idempotency-Key` |
| 409 | `ANALYSIS_IDEMPOTENCY_CONFLICT` | key already used for a different session |
| 409 | `ANALYSIS_ALREADY_PROCESSING` | an analysis for this key/session is still running |
| 409 | `ANALYSIS_CONTEXT_INVALID` | session's invoice could not be loaded |
| 503 | `MODEL_CONFIGURATION_MISSING` | server has no model key (rest of the API still works) |
| 502 | `MODEL_AUTHENTICATION_FAILED` | gateway rejected the server key |
| 429 | `MODEL_RATE_LIMITED` | gateway rate limit |
| 503 | `MODEL_PROVIDER_UNAVAILABLE` | gateway unreachable / 5xx / rejected request |
| 504 | `MODEL_TIMEOUT` | model request timed out (not retried automatically) |
| 502 | `MODEL_EMPTY_RESPONSE` / `MODEL_INVALID_JSON` / `MODEL_OUTPUT_VALIDATION_FAILED` | unusable model output |
| 502 | `ANALYSIS_EVIDENCE_INVALID` | model quotes/ids could not be verified against the transcript |
| 404 | `ANALYSIS_NOT_FOUND` | no such analysis (GET endpoints) |

Failures after the analysis row exists return `details.analysis_id`; the failed record is retrievable. A failure never produces a fallback summary.

### GET /api/voice/sessions/{session_id}/analysis
The **most recent** analysis record for the session (it can be `FAILED`). `reused` is always `true` on GET. `404 ANALYSIS_NOT_FOUND` if none; `404 VOICE_SESSION_NOT_FOUND` for an unknown session.

### GET /api/analyses/{analysis_id}
The stored analysis; never re-runs the model. Same response shape. `404 ANALYSIS_NOT_FOUND`.

### New activity-timeline event types
`VOICE_ANALYSIS_COMPLETED` (metadata: `analysis_id`, `voice_session_id`, `blocker_type`, `recommended_action_type`, `confidence_score`, `human_review_required`, `model`) and `VOICE_ANALYSIS_FAILED` (`analysis_id`, `voice_session_id`, `error_code`). No transcript text or raw model output.

### F4 frontend checklist
1. After a session reaches `ENDED`, call `POST .../analyze` with a fresh UUID `Idempotency-Key`; retry a *network-level* failure with the **same** key (safe, no double spend); use a **new** key only for a deliberate re-analysis after `FAILED`.
2. Analysis can take several seconds; show a pending state and disable repeat clicks.
3. Show `customer_reported_payment_status` and `recorded_invoice_payment_status` separately; never imply the invoice is paid because the customer said so.
4. Show evidence quotes with their speaker; show `human_review_required` + `human_review_reason`; treat `recommended_action` as advice for staff, not a button that acts.
5. Handle `status: "FAILED"` / error codes above (especially `MODEL_CONFIGURATION_MISSING`, `MODEL_RATE_LIMITED`, `TRANSCRIPT_NOT_AVAILABLE`).

## IMPLEMENTED — Policy, human review and resolution tasks (B5)

The Python policy engine decides what is permitted; a human approves; only then does a task exist. **The API is unauthenticated: `reviewer_label` / `updated_by` are unverified free text, and `reviewer_verified` is always `false`. This is not production-grade authorization.** Full rules: `docs/POLICY_ENGINE.md`, `docs/REVIEW_WORKFLOW.md`. Tested with mocks only; nothing here is live-verified against Hey Koala or the ForgeX gateway.

### GET /api/analyses/{analysis_id}/policy  (read-only)
Live evaluation from current database state. Writes nothing.
```json
{
  "analysis_id": "<uuid>", "invoice_id": "<uuid>", "analysis_status": "COMPLETED",
  "review_state": "PENDING",
  "allowed_next_decisions": ["APPROVE", "REJECT", "REQUEST_MANUAL_REVIEW"],
  "policy": {
    "policy_version": "1.0.0", "policy_status": "REQUIRES_REVIEW", "permitted": true,
    "human_review_required": true, "requires_human_confirmation": true,
    "proposed_task_type": "VERIFY_AND_SEND_DOCUMENT", "proposed_priority": "MEDIUM",
    "allowed_task_types": ["VERIFY_AND_SEND_DOCUMENT"],
    "blocked_task_types": ["REVIEW_INVOICE_DISPUTE", "VERIFY_PAYMENT", "SCHEDULE_FOLLOW_UP", "CONTACT_CORRECT_PERSON", "MANUAL_REVIEW"],
    "restricted_actions": ["CREATE_PAYMENT_RECORD", "MARK_INVOICE_PAID", "MODIFY_INVOICE_AMOUNT", "REDUCE_OUTSTANDING_BALANCE", "SEND_DOCUMENT_EXTERNALLY"],
    "policy_reasons": [{"rule_id": "P10", "code": "DOCUMENT_HANDLING_REQUIRES_REVIEW", "severity": "REVIEW", "message": "..."}],
    "evaluated_at": "2026-12-05T09:00:00.000000Z"
  },
  "reviews": [ <ReviewRecord> ],
  "task": null
}
```
`review_state`: `PENDING` | `APPROVED` | `REJECTED` | `MANUAL_REVIEW_REQUIRED`. `policy_status`: `ALLOWED` | `REQUIRES_REVIEW` | `BLOCKED`. Never compute policy in the frontend; display this. After a task exists the policy becomes `BLOCKED` (`TASK_ALREADY_CREATED`) which is expected: use `review_state`/`task` to render the final state. `404 ANALYSIS_NOT_FOUND`.

### POST /api/analyses/{analysis_id}/review
Headers: `Idempotency-Key` (**required**, 8-128 chars `[A-Za-z0-9_.:-]`).
```json
{"decision": "APPROVE", "confirm": true, "comment": "GRN confirmed missing; finance to locate it.", "reviewer_label": "Asha"}
```
```json
{"decision": "REJECT", "rejection_reason": "Customer already has the GRN."}
```
```json
{"decision": "REQUEST_MANUAL_REVIEW", "comment": "Need the PO number first"}
```
Rules: `decision` is `APPROVE` | `REJECT` | `REQUEST_MANUAL_REVIEW`; `APPROVE` needs `confirm: true`, and a `comment` of >= 10 chars when the policy status is `REQUIRES_REVIEW`; `REJECT` needs `rejection_reason` (>= 5 chars); unknown fields are rejected. The server recomputes the policy; nothing policy-related is accepted from the client.

`201` (new) / `200` (same key replayed, `reused: true`, nothing new written):
```json
{
  "review_id": "<uuid>", "analysis_id": "<uuid>", "invoice_id": "<uuid>",
  "decision": "APPROVE", "status": "APPROVED", "comment": "...", "rejection_reason": null,
  "reviewer_label": "Asha", "reviewer_verified": false,
  "policy_version": "1.0.0", "policy_status": "REQUIRES_REVIEW",
  "created_at": "...Z", "decided_at": "...Z", "reused": false,
  "policy": { <PolicyEvaluation snapshot at decision time> },
  "task": { <Task> }   // only for APPROVE, otherwise null
}
```
Errors: `404 ANALYSIS_NOT_FOUND`; `409 ANALYSIS_NOT_COMPLETED`; `409 ANALYSIS_CONTEXT_INVALID`; `409 POLICY_BLOCKED` (`details.reasons[]` = reason codes; nothing created); `422 REVIEW_COMMENT_REQUIRED`; `409 REVIEW_ALREADY_DECIDED` (`details.review_id`, `status`); `409 INVALID_REVIEW_TRANSITION`; `409 REVIEW_IDEMPOTENCY_CONFLICT` (key reused for a different decision/analysis); `409 TASK_ALREADY_CREATED`; `422 VALIDATION_ERROR`; `503 DATABASE_ERROR` (everything rolled back; the same key may be retried).

State machine: `PENDING -> APPROVED | REJECTED | MANUAL_REVIEW_REQUIRED`; `MANUAL_REVIEW_REQUIRED -> APPROVED | REJECTED`; `APPROVED`/`REJECTED` are final. A rejected analysis cannot later be approved; run a new analysis.

### Tasks (extended)
`Task` gains three **nullable, additive** fields: `analysis_id`, `review_id`, `voice_session_id` (null for manually created tasks). AI-derived tasks are only created through the review endpoint above (they have `due_at: null`; priority comes from policy, not the model). `POST /api/tasks` remains for manually created tasks.

`GET /api/tasks?invoice_id=&analysis_id=&status=&limit=&offset=` — filters are exact-match, authoritative and combinable; the usual `{items,total,limit,offset}` pagination (default 50, max 100) applies; `total` is the filtered count; `status` is a `TaskStatus` value (`422` otherwise).

**PATCH /api/tasks/{task_id}**
```json
{"status": "IN_PROGRESS", "note": "optional (not copied to the audit log)", "updated_by": "Asha"}
```
`200` Task. Transitions: `OPEN -> IN_PROGRESS | COMPLETED | CANCELLED`; `IN_PROGRESS -> OPEN | COMPLETED | CANCELLED`; `AWAITING_APPROVAL -> OPEN | CANCELLED`; `COMPLETED` and `CANCELLED` are final (`409 INVALID_TASK_TRANSITION`, `details.from/to/allowed`). Same status = `200` no-op. `404 TASK_NOT_FOUND`. Completing a task never changes the invoice's payment status or balance.

### How the frontend finds things (no guessing)
- Task from an analysis: `GET /api/tasks?analysis_id=` or `task` in the policy/review responses.
- Tasks of an invoice: `GET /api/tasks?invoice_id=`.
- Timeline events now carry navigation IDs in `metadata`: `analysis_id`, `review_id`, `task_id`, `voice_session_id`.

### New activity-timeline event types
`POLICY_EVALUATED`, `REVIEW_APPROVED`, `REVIEW_REJECTED`, `MANUAL_REVIEW_REQUIRED`, `RESOLUTION_TASK_CREATED`, `TASK_STATUS_CHANGED`, `POLICY_BLOCKED_ACTION`, `WEBHOOK_DUPLICATE_IGNORED`, `WEBHOOK_PROCESSING_FAILED`. Metadata: IDs, enums, reason codes, `actor_label` + `actor_verified: false`. Never comments or transcript text. (`REVIEW_REQUESTED` is not emitted; see `docs/REVIEW_WORKFLOW.md`.)

### F5 frontend checklist
1. Per analysis, call `GET .../policy` and render `policy_status`, `policy_reasons`, `restricted_actions`, `review_state`, `allowed_next_decisions` and any `task`.
2. Offer only the decisions in `allowed_next_decisions`; require a comment (>= 10 chars) when `policy_status` is `REQUIRES_REVIEW`; require a reason to reject; send a fresh UUID `Idempotency-Key` per decision click and reuse it only to retry the same click.
3. Treat `409 POLICY_BLOCKED` / `REVIEW_ALREADY_DECIDED` as normal outcomes; refresh the policy view.
4. Never show "paid" because of a claim; show `customer_reported_payment_status` (customer statement) next to `recorded_invoice_payment_status`.
5. Label reviewer inputs as unverified until authentication exists.

## IMPLEMENTED — Outbound phone calls (B6, Hey Koala `/call`)

**Real telephone calls to real people. Not the browser WebCall.** Disabled by default and **not for the frontend**: dispatch requires a server-side token (`X-RecoverAI-Call-Token`) that must never reach React/Vite code. No call button should be built. Tested with a mocked provider only; **no real call has been placed or verified**. Full details: `docs/OUTBOUND_TELEPHONY.md`.

### POST /api/outbound/calls  (server-side / operator use)
Headers: `X-RecoverAI-Call-Token` (**required**), `Idempotency-Key` (**required**, 8-128 chars `[A-Za-z0-9_.:-]`).
```json
{"invoice_id": "<invoice uuid>", "destination_number": "+91XXXXXXXXXX", "confirm": true}
```
`destination_number` must be E.164 **and** exactly on the server allowlist; `confirm` must be `true`; unknown fields rejected; exactly one number (no batches). `201` new, `200` replay of the same key (`reused: true`, no second provider call).
```json
{"outbound_call_id": "<uuid>", "invoice_id": "<uuid>", "voice_session_id": "<uuid>", "state": "ACCEPTED",
 "destination_masked": "+91******1234", "room_name": "...", "participant_id": "...", "sip_call_id": "...",
 "dispatch_id": "...", "failure_code": null, "failure_message": null, "dispatched_at": "...Z",
 "callback_received_at": null, "completed_at": null, "created_at": "...Z", "updated_at": "...Z",
 "answered_confirmed": false, "reused": false}
```
`state`: `CREATED` `DISPATCHING` `ACCEPTED` `ROOM_ACTIVE` `COMPLETED` `FAILED` `OUTCOME_UNKNOWN` `EXPIRED`. **`ACCEPTED` and `ROOM_ACTIVE` never mean "answered"** (`answered_confirmed` is always `false`). Numbers are always masked in responses.

| Status | code | Meaning |
|---|---|---|
| 401 | `CALL_TOKEN_REQUIRED` / `CALL_TOKEN_INVALID` | missing/wrong dispatch token (checked before anything else) |
| 403 | `OUTBOUND_DISABLED` | outbound calling is switched off |
| 503 | `OUTBOUND_CONFIG_MISSING` | `details.missing_settings` lists names only |
| 403 | `DESTINATION_NOT_ALLOWED` | number not on the allowlist |
| 422 | `VALIDATION_ERROR` | bad number format, `confirm` not true, bad key, unknown fields |
| 404 / 409 | `INVOICE_NOT_FOUND` / `INVOICE_NOT_ELIGIBLE_FOR_VOICE` | unknown invoice; paid, cancelled or zero balance |
| 409 | `OUTBOUND_CALL_IN_PROGRESS` | another live record exists for that number |
| 409 | `OUTBOUND_IDEMPOTENCY_CONFLICT` | key already used for a different request |
| 502/503/504 | `HEYKOALA_AUTHENTICATION_FAILED`, `HEYKOALA_REQUEST_REJECTED`, `HEYKOALA_UNAVAILABLE`, `HEYKOALA_TIMEOUT`, `HEYKOALA_INVALID_RESPONSE`, `OUTBOUND_CALL_FAILED` | provider problems; `details.outbound_call_id` + `details.state` (`FAILED` or `OUTCOME_UNKNOWN`). **Never retried automatically.** |
| 404 / 409 | `OUTBOUND_CALL_NOT_FOUND` / `INVALID_OUTBOUND_TRANSITION` | read / resolve errors |

### GET /api/outbound/calls/{id}  and  GET /api/outbound/calls?invoice_id=&limit=&offset=
Read-only, no token, masked numbers. Same object without `reused`; list is `{items,total,limit,offset}` (default 50, max 100).

### POST /api/outbound/calls/{id}/resolve-unknown  (token)
`{"resolution": "NOT_PLACED" | "PLACED", "confirm": true}` — only from `OUTCOME_UNKNOWN`; `NOT_PLACED` -> `FAILED`, `PLACED` -> `COMPLETED`.

### Provider callback (not for the frontend)
`POST /api/outbound/agent-config/{HEYKOALA_AGENT_CONFIG_SECRET}/{call_id}` — request `{room_name, phone_number, metadata}` per the Hey Koala spec; returns the agent configuration (phone-call prompt) or `{"allow": false}` if the call is unknown, disabled, finished, for another number/room, or the invoice is no longer payable. Lifecycle events use the existing `POST /api/voice/events/{secret}` (matched by `room_name`; payload field names remain **unverified**, see B3).

### Activity-timeline event types
`OUTBOUND_CALL_REQUESTED`, `OUTBOUND_CALL_ACCEPTED`, `OUTBOUND_CALL_FAILED`, `OUTBOUND_CALL_OUTCOME_UNKNOWN`, `OUTBOUND_CALL_ROOM_ACTIVE`, `OUTBOUND_CALL_COMPLETED`, `OUTBOUND_CALL_EXPIRED`. Metadata: `outbound_call_id`, `voice_session_id`, `state`, `destination_masked`, `failure_code`.

### Frontend impact (for Darshan)
None required. Do **not** add a call button or any call token to the frontend. Later, the invoice screen may show outbound-call history through the read-only GET endpoints; an outbound call's conversation appears as a normal `voice_session` (`voice_session_id`) and flows through the existing analysis (`/analyze`) and review screens once it is `ENDED` and has transcript entries.

## IMPLEMENTED — Multilingual voice (B7: English, Kannada, Hindi)

HeyKoala runs Sarvam STT/TTS; RecoverAI selects the language per session/call. The language is **fixed for the whole conversation** (no automatic switching). Provider-capability verified, **not live-conversation verified**. Details: `docs/MULTILINGUAL_VOICE.md`.

### GET /api/voice/languages
Languages the UI may offer. Reads configuration and a cached provider check; **never calls HeyKoala**.
```json
{"default_language": "en-IN", "languages": [
  {"language_code": "kn-IN", "display_name": "Kannada", "native_name": "ಕನ್ನಡ", "enabled": true, "selectable": true,
   "validation_status": "CONFIGURED", "stt_model": "saaras:v3", "tts_model": "bulbul:v3",
   "provider_check": {"checked_at": null, "ok": null, "problems": [], "last_error": null}}]}
```
Offer only `selectable: true` languages. `validation_status`: `DISABLED`, `INCOMPLETE`, `CONFIGURED`, `PROVIDER_VERIFIED`, `PROVIDER_MISMATCH` (not selectable), `LIVE_VERIFIED`. Hindi (`hi-IN`) is disabled until the server enables it.

### POST /api/voice/languages/verify  (operator, header `X-RecoverAI-Call-Token`)
Re-checks every language against the live HeyKoala catalogue and returns the same shape. `401 CALL_TOKEN_*` without the token. Not for the frontend.

### Language on sessions and calls (additive)
- `POST /api/voice/sessions` body gains `language_code`: `"en-IN"` (default when omitted), `"kn-IN"`, `"hi-IN"`. Response and `GET /api/voice/sessions/{id}` gain `language_code` (`null` on sessions created before B7 = English).
- `POST /api/outbound/calls` body gains `language_code` (same values/default); responses gain `language_code`. A replayed `Idempotency-Key` with a different language is `409 OUTBOUND_IDEMPOTENCY_CONFLICT`.
- `POST /api/voice/sessions/{id}/transcript` accepts optional `detected_language_code` (`kn-IN` form or `unknown`) and `language_probability` (0-1); stored entries return both (null unless the client supplied them from a real provider event; never invented).
- Errors: `422 LANGUAGE_NOT_ENABLED` (valid code, not enabled/complete; `details.enabled_languages`), `422 VALIDATION_ERROR` for an unsupported code. Nothing is stored or sent to HeyKoala when refused.
- Transcript text is served as real UTF-8 characters, exactly as stored.

### Frontend impact (for Darshan)
The voice readiness dialog has a language selector fed by `GET /api/voice/languages` (English only while loading/failed); it sends `language_code` only for non-English; the session page shows the saved language. No credentials or callback secrets are involved.

---

## PLANNED---

## PLANNED (not implemented; names may change)
- Task update / approval endpoints
- Outbound phone (PSTN) calling — **not planned for this stage and not implemented**
- Transcript and Bedrock analysis endpoints
- Policy-engine / approval endpoints

---

## B8 (voice reliability): no API changes
B8 adds **no endpoints and no request/response fields**. It changes backend configuration only (`HEYKOALA_VAD_PROFILE`, `HEYKOALA_VAD_OVERRIDES`; noise-cancellation settings now nullable) and agent/analysis behaviour: analysis `prompt_version` is now `1.2.0`, and an analysis whose blocker is supported only by the assistant's lines is returned as `UNDETERMINED` with `human_review_required: true` and a `validation_notes` entry. **Frontend:** nothing required for F6. One open item for the frontend owner and HeyKoala: whether the SDK can disable browser `noiseSuppression` (see `docs/VOICE_RELIABILITY_TEST.md`).

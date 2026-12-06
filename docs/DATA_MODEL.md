# Data Model

SQLite via SQLAlchemy 2.x. Schema created with `create_all` at startup (Alembic is to be introduced once the schema stabilises or before production). Single-business prototype: **no multi-tenancy** — tenant isolation and role-level security are future production requirements.

```mermaid
erDiagram
    INVOICES ||--o{ RESOLUTION_TASKS : has
    INVOICES ||--o{ ACTIVITY_LOGS : has
    INVOICES {
        string id PK
        string invoice_number UK
        int amount_paise
        date due_date
        string payment_status
        string workflow_status
    }
    RESOLUTION_TASKS {
        string id PK
        string invoice_id FK
        string task_type
        string status
    }
    ACTIVITY_LOGS {
        string id PK
        string invoice_id FK
        string event_type
    }
```

## invoices
| Field | Type | Notes |
|---|---|---|
| id | String(36) PK | UUID |
| invoice_number | String(64) | required, **unique**, indexed |
| customer_name | String(200) | required |
| contact_name / contact_email / contact_phone | String | optional |
| amount_paise | Integer | required, CHECK > 0 |
| paid_amount_paise | Integer | NOT NULL, default 0 (B2). Amount received so far |
| currency | String(3) | default `INR` |
| invoice_date, due_date | Date | required, `YYYY-MM-DD` |
| payment_status | String | required, enum, indexed |
| workflow_status | String | required, enum, indexed |
| blocker_type | String | nullable, enum |
| source | String | required, enum |
| is_demo | Boolean | default false |
| created_at, updated_at | UTC timestamp | |

Indexes: `invoice_number` (unique), `due_date`, `payment_status`, `workflow_status`, `source`, `customer_name`, `created_at` (last three added in B2).

**Derived, never stored** (computed in the API layer): `balance_due_paise = amount_paise - paid_amount_paise`, `days_overdue`, `is_overdue`, `is_due_soon` (relative to the business date in `BUSINESS_TIMEZONE`).

**Payment-state invariants (B2)** — enforced by Pydantic (`InvoiceCreate`, CSV import) and by DB CHECK constraints on new databases (`ck_invoices_paid_nonneg`, `ck_invoices_paid_lte_amount`, `ck_invoices_payment_consistency`):
- `UNPAID`: paid = 0. `PARTIALLY_PAID`: 0 < paid < amount. `PAID`: paid = amount. `CANCELLED`: any valid paid amount (0..amount), excluded from receivable totals.
- A conversation or promise never changes `payment_status`.

**Invoice numbers** are normalised trimmed + upper-case on write; duplicate lookups are case-insensitive.

## resolution_tasks
id (PK), invoice_id (FK -> invoices.id, indexed), title, description (Text, optional), task_type, priority, status (indexed), assigned_to (optional), due_at (UTC, optional), requires_approval (default false), created_at, updated_at. An invoice has many tasks. No cascade deletes; nothing is deleted automatically.

## activity_logs
id (PK), invoice_id (FK -> invoices.id, indexed), event_type, description (Text), `metadata` (JSON, optional; Python attribute `metadata_`), created_at. Metadata must not contain secrets or unnecessary personal data. Current events: `INVOICE_SEEDED`, `INVOICE_IMPORTED`, `TASK_CREATED`. Index `ix_activity_logs_invoice_created (invoice_id, created_at)` supports the timeline query. Relationship: one invoice has many activity logs; timeline reads them newest first.

## voice_sessions (B3)
One Hey Koala browser session per row. **The provider token is never stored.**
`id` (PK uuid), `invoice_id` (FK -> invoices.id, required), `provider` (default `HEYKOALA`), `client_request_id` (unique; the `Idempotency-Key`), `room_name` (unique, nullable until provider responds), `agent_name`, `participant_identity` (unique, backend generated `recoverai-user-<uuid>`), `participant_name`, `status` (CHECK: CREATING, READY, ACTIVE, ENDED, FAILED, CREATION_UNKNOWN), `started_at`, `ended_at`, `participant_joined_at`, `participant_left_at`, `last_event_at` (UTC, nullable), `failure_code`, `failure_message` (static sanitised text, never provider output), `created_at`, `updated_at`. Indexes: `invoice_id`, `status`, unique `room_name`.

## voice_events (B3)
`id`, `voice_session_id` (FK -> voice_sessions.id, **nullable** for events that arrived before their room was matched; filled in later), `provider_event_id` (nullable), `deduplication_key` (unique; `id:<sha256 of event id>` or `fp:<sha256 of scrubbed payload>`), `room_name`, `event_type` (room_started | room_finished | participant_joined | participant_left), `participant_identity`, `provider_occurred_at` (nullable), `received_at`, `payload_metadata` (JSON; sensitive keys removed, sizes bounded). Indexes: `voice_session_id`, `room_name`, unique `deduplication_key`.

## voice_transcript_entries (B3)
`id`, `voice_session_id` (FK, required), `client_entry_id` (uuid from the frontend), `sequence` (backend-assigned per-session order; added beyond the original field list because timestamps can tie), `speaker`, `text`, `is_final` (always true when stored), `created_at`. Unique: `(voice_session_id, client_entry_id)` and `(voice_session_id, sequence)`. Indexes: `voice_session_id`, `created_at`. This table is the input for B4.

Relationships: invoice 1-N voice_sessions; voice_session 1-N voice_events (nullable link) and 1-N voice_transcript_entries. Foreign keys are enforced; nothing is deleted automatically.

Migration 3 (`add_voice_tables`) creates these three tables with `checkfirst`; it is additive and idempotent and is tested against a copy of the B2 schema.

## voice_analyses (B4)
One AI analysis of one `ENDED` voice session. Stores the **validated structured result only**: no prompt, no transcript copy, no raw model output, no credentials.

| Field | Type | Notes |
|---|---|---|
| id | String(36) PK | UUID |
| invoice_id | FK -> invoices.id | required, indexed |
| voice_session_id | FK -> voice_sessions.id | required, indexed. The session's own invoice is always the one used |
| status | String | CHECK `PROCESSING` / `COMPLETED` / `FAILED`, indexed |
| idempotency_key | String(128) | **unique**; one model call per key |
| provider_gateway | String | `FORGEX_OPENROUTER` |
| requested_model / reported_model | String / nullable | configured model id / model id the provider reported |
| provider_response_id | String, nullable | provider-reported |
| prompt_version / schema_version | String | from `VOICE_ANALYSIS_PROMPT_VERSION` / `_SCHEMA_VERSION` |
| transcript_hash | String(64) | SHA-256 of the exact **sanitised** transcript sent (not the transcript itself) |
| result_json | JSON, nullable | validated `AnalysisResult` (model fields + backend review fields). The recorded invoice payment status is **not** stored; it is read live |
| input_tokens / output_tokens / total_tokens | Integer, nullable | provider-reported; kept on failed attempts too, for budget tracking |
| latency_ms | Integer, nullable | measured by the backend |
| error_code | String, nullable | e.g. `MODEL_TIMEOUT`; no provider text |
| created_at / completed_at | UTC timestamp | `completed_at` is set for both COMPLETED and FAILED |

Indexes: `invoice_id`, `voice_session_id`, `status`, `created_at`, unique `idempotency_key`. Relationships: invoice 1-N voice_analyses; voice_session 1-N voice_analyses (explicit re-analysis uses a new key). Lifecycle: `PROCESSING` is committed **before** the external call; `COMPLETED` and its `VOICE_ANALYSIS_COMPLETED` activity are committed together; any failure becomes `FAILED` (+ `VOICE_ANALYSIS_FAILED`). A `PROCESSING` row older than `2 x FORGEX_MODEL_TIMEOUT_SECONDS + 30 s` is marked `FAILED` / `ANALYSIS_ABANDONED`. `UNDETERMINED` (analysis-only blocker) is never written to `invoices.blocker_type`.

Migration 4 (`add_voice_analyses`) is additive and idempotent and is tested against a copy of the B3 schema.

## analysis_reviews (B5)
Persisted human decisions on an analysis. **Append-only**: the application never updates or deletes rows.
`id` (PK uuid), `analysis_id` (FK -> voice_analyses.id), `invoice_id` (FK -> invoices.id), `decision` (CHECK APPROVE / REJECT / REQUEST_MANUAL_REVIEW), `status` (CHECK APPROVED / REJECTED / MANUAL_REVIEW_REQUIRED; `PENDING` is derived, never stored), `idempotency_key` (**unique**), `comment`, `rejection_reason`, `reviewer_label` (**unverified** free text), `policy_version`, `policy_status` (CHECK), `policy_snapshot` (JSON of the evaluation used), `created_at`, `decided_at` (UTC).
Indexes: `analysis_id`, `invoice_id`, `status`; **partial unique** `uq_reviews_one_terminal_per_analysis` (`analysis_id` where status in APPROVED/REJECTED) and `uq_reviews_one_manual_per_analysis` (where MANUAL_REVIEW_REQUIRED).

## resolution_tasks changes (B5, migration 5)
Added nullable columns `analysis_id` (FK -> voice_analyses.id), `review_id` (FK -> analysis_reviews.id), `voice_session_id` (FK -> voice_sessions.id). Added **partial unique indexes** `uq_tasks_analysis_id` and `uq_tasks_review_id` (where the column is not null), so at most one task can exist per analysis and per review decision, while any number of manual tasks (NULL) remain allowed. Existing tasks are untouched (all three new columns NULL). Index `ix_resolution_tasks_voice_session_id`.

SQLite limitation: columns can be added with a `REFERENCES` clause (nullable) but constraints cannot be added to existing tables otherwise; the partial unique indexes plus application checks provide the protection.

Migration 5 (`add_policy_reviews_and_task_links`) is additive and idempotent and is tested against a populated copy of the B4 schema.

## Webhook idempotency (unchanged storage, extended audit)
`voice_events.deduplication_key` (unique) remains the processed-event record. B5: an event row is committed **only together with** its business effect (a failed apply rolls both back, so a provider retry is processed normally), and a duplicate delivery writes a `WEBHOOK_DUPLICATE_IGNORED` activity without repeating any effect. Note: Python's `sqlite3` driver COMMITS when a SAVEPOINT is released, so `begin_nested()` is not a rollback boundary on SQLite; the event path therefore does not use one.

## outbound_calls (B6, migration 6)
One real outbound PSTN call attempt. Persisted **before** the provider is contacted.
`id` (PK uuid), `invoice_id` (FK -> invoices.id), `voice_session_id` (FK -> voice_sessions.id; the linked session through which events, transcript, B4 analysis and B5 review are reused), `idempotency_key` (**unique**), `destination_number` and `from_number` (E.164; **masked in every API response and never logged**), `state` (CHECK: CREATED, DISPATCHING, ACCEPTED, ROOM_ACTIVE, COMPLETED, FAILED, OUTCOME_UNKNOWN, EXPIRED), `room_name` (unique, nullable), `participant_id`, `sip_call_id`, `dispatch_id`, `provider_response` (JSON; bounded, sanitised subset of the per-number result: no headers, no secrets), `failure_code`, `failure_message` (static text), `dispatched_at`, `callback_received_at`, `completed_at`, `created_at`, `updated_at` (UTC).
Indexes: `invoice_id`, `state`, `destination_number`, `voice_session_id`, `created_at`; **partial unique** `uq_outbound_one_live_per_destination` on `destination_number` where state is CREATED / DISPATCHING / ACCEPTED / ROOM_ACTIVE / OUTCOME_UNKNOWN, so a number can never have two live records (database-enforced, concurrency-tested). `RINGING`/`CONNECTED` states do not exist because no documented provider event supports them.
Migration 6 (`add_outbound_calls`) is additive and idempotent; it is tested against a populated copy of the B5 schema. The linked `voice_sessions` row for a phone call uses `client_request_id = "outbound:<idempotency key>"` and a generated `recoverai-phone-<uuid>` identity.

## Language columns (B7, migration 7)
All nullable and additive; existing rows are untouched (NULL language == English).
- `voice_sessions.language_code` (selected at creation; the callback's only source of truth), `served_stt_provider`, `served_stt_model`, `served_tts_model`, `served_tts_speaker` (the speech configuration HeyKoala was actually served; NULL until the config callback runs).
- `voice_transcript_entries.detected_language_code`, `language_probability` (only if supplied by the client from a real provider event).
- `outbound_calls.language_code` (stored before dispatch; read by the per-call callback).
Migration 7 (`add_language_columns`) is idempotent and tested against a populated copy of the B6 schema. Transcript text columns store Unicode as-is (UTF-8).

## schema_migrations (B2)## schema_migrations (B2)
`version` (PK int), `name`, `applied_at` (UTC). Bookkeeping for the migration runner below.

## Schema migration (B2)
`app/database/migrations.py` is a small, explicit, forward-only runner executed at startup:
- **New database**: `create_all` builds the full current schema; all migrations are stamped as applied.
- **Existing (B1) database**: pending migrations run in order, each idempotent (it inspects the schema first) and recorded in `schema_migrations`. Nothing is dropped or recreated.
  1. `add_invoice_paid_amount_paise`: `ALTER TABLE ... ADD COLUMN paid_amount_paise INTEGER NOT NULL DEFAULT 0`; backfills `PAID` rows to `paid = amount`. B1 never recorded how much a `PARTIALLY_PAID` invoice had received, so such rows are set to **half the amount** to satisfy the invariant (B1 contained only synthetic demo data); a warning is logged.
  2. `add_b2_indexes`: `CREATE INDEX IF NOT EXISTS` for the new indexes.
- **Limitation**: SQLite cannot add CHECK constraints to an existing table without rebuilding it, so migrated databases lack the new CHECK constraints and rely on application validation. Recreating the dev database (or a future Alembic table rebuild) gives full constraints.
- Alembic remains the recommended replacement once the schema stabilises.

## Enums (enforced by Pydantic and DB CHECK constraints)
- **payment_status**: UNPAID, PARTIALLY_PAID, PAID, CANCELLED
- **workflow_status**: NOT_STARTED, IN_PROGRESS, ACTION_REQUIRED, AWAITING_CUSTOMER, CLOSED
- **source**: DEMO, CSV, MANUAL
- **blocker_type**: MISSING_PO, MISSING_GRN, INVOICE_MISMATCH, QUANTITY_DISPUTE, APPROVAL_PENDING, PROMISE_TO_PAY, CLAIMED_ALREADY_PAID, WRONG_CONTACT, NO_COMMITMENT, OTHER
- **task_type**: VERIFY_AND_SEND_DOCUMENT, REVIEW_INVOICE_DISPUTE, VERIFY_PAYMENT, SCHEDULE_FOLLOW_UP, CONTACT_CORRECT_PERSON, MANUAL_REVIEW
- **priority**: LOW, MEDIUM, HIGH, URGENT
- **task status**: OPEN, IN_PROGRESS, AWAITING_APPROVAL, COMPLETED, CANCELLED

Payment status and workflow status are independent: a promise to pay never changes `payment_status`.

## Conventions
- Money: integer paise.
- Timestamps: stored as naive UTC in SQLite via a `UTCDateTime` type, always returned timezone-aware UTC, serialised ISO 8601 with `Z`. Naive datetimes are rejected on write.
- SQLite foreign keys are enforced (`PRAGMA foreign_keys=ON` per connection).

## Synthetic data rules
Demo data uses fictional businesses, fictional contact names, `.example` email domains and obviously fake phone numbers (`+91 90000 000xx`). Every seed row has `is_demo=true`, `source=DEMO`. Due dates are relative to the seeding date. No fake voice records or AI analysis.

## Future additions (not implemented)
Voice sessions, transcripts, analysis results, webhook events, approvals, users/roles, tenants.

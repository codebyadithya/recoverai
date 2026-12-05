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
| currency | String(3) | default `INR` |
| invoice_date, due_date | Date | required, `YYYY-MM-DD` |
| payment_status | String | required, enum, indexed |
| workflow_status | String | required, enum, indexed |
| blocker_type | String | nullable, enum |
| source | String | required, enum |
| is_demo | Boolean | default false |
| created_at, updated_at | UTC timestamp | |

Indexes: `invoice_number` (unique), `due_date`, `payment_status`, `workflow_status`.

## resolution_tasks
id (PK), invoice_id (FK -> invoices.id, indexed), title, description (Text, optional), task_type, priority, status (indexed), assigned_to (optional), due_at (UTC, optional), requires_approval (default false), created_at, updated_at. An invoice has many tasks. No cascade deletes; nothing is deleted automatically.

## activity_logs
id (PK), invoice_id (FK -> invoices.id, indexed), event_type, description (Text), `metadata` (JSON, optional; Python attribute `metadata_`), created_at. Metadata must not contain secrets or unnecessary personal data. Current events: `INVOICE_SEEDED`, `TASK_CREATED`.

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

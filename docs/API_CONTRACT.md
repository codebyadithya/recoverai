# RecoverAI API Contract (B1)

**This is the canonical source of truth for frontend integration.** Endpoint or field changes must update this file and notify the frontend owner (Darshan).

Base URL (local): `http://127.0.0.1:8000` — all endpoints are under `/api`. Interactive docs: `/docs`.
No authentication in B1. Content type: JSON.

## Conventions
- **Money**: integer **paise** (`amount_paise`). ₹1,25,000 = `12500000`. The frontend formats to rupees; never use floats.
- **Dates** (`invoice_date`, `due_date`): `YYYY-MM-DD`.
- **Timestamps** (`created_at`, `updated_at`, `due_at`, `timestamp_utc`): ISO 8601 UTC with `Z`, e.g. `2026-12-05T08:30:00.123456Z`. When sending `due_at`, a timezone is **required** (`Z` or offset); it is normalised to UTC. Naive values are rejected (422).
- **IDs**: UUID strings.
- **Pagination**: query `limit` (default 50, 1–100) and `offset` (default 0, >= 0). Responses: `{"items": [...], "total": N, "limit": L, "offset": O}`. Invoices are ordered by `invoice_number`; tasks by `created_at` descending.
- **Errors**: `{"error": {"code": "STRING", "message": "text", "details": null | [{"field","message"}]}}`

| Status | code | Meaning |
|---|---|---|
| 404 | `INVOICE_NOT_FOUND` | Unknown invoice id (path, or `invoice_id` in a task body) |
| 403 | `SEED_DISABLED` | Seeding disabled via config |
| 422 | `VALIDATION_ERROR` | Invalid body/query; `details` lists fields |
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

### GET /api/invoices?limit=50&offset=0
```json
{"items": [ <Invoice> ], "total": 8, "limit": 50, "offset": 0}
```

### GET /api/invoices/{invoice_id}
`200` Invoice, or `404 INVOICE_NOT_FOUND`.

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
  "currency": "INR",
  "invoice_date": "2026-09-21",
  "due_date": "2026-11-05",
  "payment_status": "UNPAID",
  "workflow_status": "NOT_STARTED",
  "blocker_type": null,
  "source": "DEMO",
  "is_demo": true,
  "created_at": "2026-12-05T07:57:46.357751Z",
  "updated_at": "2026-12-05T07:57:46.357754Z"
}
```
`contact_*` and `blocker_type` may be `null`.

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

---

## PLANNED (not implemented; names may change)
- CSV invoice import (B2)
- Invoice search/filtering
- Task update / approval endpoints
- Invoice activity history endpoint
- Voice session / Hey Koala endpoints and webhooks
- Transcript and Bedrock analysis endpoints
- Policy-engine / approval endpoints

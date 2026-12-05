# RecoverAI Architecture

## Purpose
RecoverAI helps B2B suppliers learn why customers have not paid overdue invoices and converts the identified blockers into actionable resolution tasks.

## Implementation status
| Component | Status |
|---|---|
| FastAPI backend, SQLite database, SQLAlchemy models | **IMPLEMENTED (B1)** |
| Health, invoices (list/detail/seed), tasks (create/list) APIs | **IMPLEMENTED (B1)** |
| Invoice activity log (written on seed and task creation) | **IMPLEMENTED (B1)**, no read API yet |
| CSV import | PLANNED (B2) |
| Hey Koala voice integration | PLANNED |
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

## Planned integrations (not implemented)
- **Hey Koala**: contextual voice sessions and transcript capture; webhook handling must be idempotent.
- **Bedrock**: transcript/invoice analysis -> blocker classification -> recommended actions. Model output is validated before use.
- **Policy engine**: deterministic Python rules decide what needs human approval. Verbal payment promises never mark an invoice paid.
- **Zespan**: only where supported access exists.

## Error handling
Consistent envelope `{"error": {"code", "message", "details"}}`. Validation -> 422, missing resources -> 404, database failures -> 503, unexpected -> 500 with a generic message. Details are logged server-side only; no stack traces are returned.

## Security assumptions
Single trusted business, local development, no authentication. CORS restricted to configured origins. Secrets come only from environment variables.

## Hackathon limitations
No authentication/authorisation, no user or role management, no multi-tenant isolation, no migrations (`create_all` only), no production hardening, no comprehensive privacy controls, the seed endpoint is open, SQLite only.

## Future production improvements
Authentication and role-based access, tenant isolation, Alembic migrations, PostgreSQL, disabling/protecting the seed endpoint, audit-log read API, background job processing, rate limiting, observability, data-retention and privacy controls.


# RecoverAI — Development Rules

## Product
RecoverAI is an AI-powered B2B invoice resolution
platform. It identifies overdue invoice blockers through
voice conversations and creates trackable resolution
workflows.

## Stack
Frontend: React, Vite, TypeScript.
Backend: Python, FastAPI.
Database: SQLite.
Voice: Hey Koala Web Call API.
Voice client: @heykoalaai/client.
Reasoning: ForgeX model gateway routed through AWS
Bedrock.
Trust: Python policy engine; Zespan where supported.

## Collaboration
Backend owner: Adithya.
Frontend owner: Darshan.
Never work directly on main.
Do not edit the other developer's assigned modules
unless explicitly asked.

## Engineering
1. Inspect existing code before making changes.
2. Implement only the requested prompt scope.
3. Follow docs/API_CONTRACT.md.
4. Never invent provider endpoints or request fields.
5. Use official integration documentation.
6. Use environment variables for all credentials.
7. Never expose API keys in frontend code.
8. Validate all external and model-generated data.
9. Record important business actions.
10. Make webhook handling idempotent.
11. Handle timeouts and provider failures.
12. Do not mark verbal payment promises as paid.
13. Sensitive financial actions require human approval.
14. Never fake successful provider responses.
15. Keep dependencies and architecture minimal.
16. Add or update tests for every major feature.
17. Run relevant tests before reporting completion.

## Completion report
After each prompt report:
- Files changed.
- Dependencies added.
- Routes or components created.
- Tests executed and results.
- Environment variables required.
- Known limitations.
- Commands to run.

---

# Extended Engineering Standards (added in B1)

## Repository structure
```
AGENTS.md  README.md  .gitignore
docs/      ARCHITECTURE.md  API_CONTRACT.md  DATA_MODEL.md
backend/   app/{core,database,schemas,api/routes,services}  tests/  requirements.txt  .env.example
frontend/  (Darshan; React + Vite + TypeScript)
```

## Ownership
- **Adithya** — backend, database, Hey Koala integration, Bedrock integration, policy engine, backend reliability.
- **Darshan** — frontend, dashboard, voice interface, analysis views, resolution task screens, frontend testing.
- Both developers use the same shared API contract: `docs/API_CONTRACT.md` is the source of truth.

## API-contract discipline
- Never rename or remove an endpoint or field without updating `docs/API_CONTRACT.md` and notifying the frontend owner.
- Planned endpoints are marked PLANNED in the contract until implemented.
- Error responses always use `{"error": {"code", "message", "details"}}`.

## Coding standards
- Python 3.12-compatible, FastAPI, SQLAlchemy 2.x (synchronous sessions), Pydantic v2.
- Layering: routes -> repositories/services -> models. Routes own commits.
- Use parameterised SQLAlchemy operations only; no string-built SQL.
- Use enums for all status/type fields; keep them in `app/schemas/common.py`.

## Validation and errors
- Validate all input with Pydantic; reject unknown enum values.
- Never return stack traces; log unexpected exceptions server-side without secrets.

## Time and money
- Money is **integer paise** everywhere (₹1,25,000 = 12500000). Never floats.
- Dates are `YYYY-MM-DD`. Timestamps are timezone-aware UTC, serialised as ISO 8601 with `Z`.
- `payment_status` and `workflow_status` are separate. Never set `PAID` from a conversation or promise.

## Secrets
- Credentials only via environment variables / `backend/.env` (git-ignored). Only `.env.example` with placeholders is committed.
- Never print settings, never log keys, never put keys in frontend code.

## Git discipline
- Work on the assigned feature branch; never commit to `main` directly.
- Do not commit, push or merge without the human owner's instruction.

## Testing
- `cd backend; pytest -q` must pass before reporting completion.
- Tests use isolated temporary SQLite databases, never the local dev DB.

## Prohibited shortcuts
- No fake provider responses, fake transcripts or fake AI analysis.
- No wildcard CORS with credentials.
- No speculative infrastructure (Docker, Redis, Celery, Postgres) unless requested.
- No claiming an integration works before it exists.

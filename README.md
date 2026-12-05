# RecoverAI

AI-powered B2B invoice resolution platform (ForgeX 2026). RecoverAI doesn't just remind customers to pay — it identifies *why* invoices are delayed and turns the blockers into trackable resolution workflows.

**Status: B1 foundation + B2 invoice management (CSV import, filtering, dashboard, timeline) (hackathon prototype). Not production-ready** — no authentication, multi-tenancy, migrations or privacy controls yet. Hey Koala, Bedrock and Zespan are not integrated yet.

## Docs
- [`docs/API_CONTRACT.md`](docs/API_CONTRACT.md) — **source of truth for frontend integration**
- [`docs/DATA_MODEL.md`](docs/DATA_MODEL.md)
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)
- [`AGENTS.md`](AGENTS.md) — engineering rules

## Run the backend (Windows PowerShell)
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
# optional: copy .env.example .env
uvicorn app.main:app --reload --port 8000
```
No external credentials are needed.

- Health: http://127.0.0.1:8000/api/health
- Docs: http://127.0.0.1:8000/docs
- Seed demo data: `POST http://127.0.0.1:8000/api/invoices/seed` (e.g. `Invoke-RestMethod -Method Post http://127.0.0.1:8000/api/invoices/seed`)
- List invoices: `GET http://127.0.0.1:8000/api/invoices`

## B2 quick examples
```powershell
# Import a CSV (see docs/API_CONTRACT.md for the format)
curl.exe -F "file=@invoices.csv;type=text/csv" http://127.0.0.1:8000/api/invoices/import
# Search + filter + sort
Invoke-RestMethod "http://127.0.0.1:8000/api/invoices?search=abc&payment_status=UNPAID&overdue_only=true&sort_by=due_date"
# Dashboard and timeline
Invoke-RestMethod http://127.0.0.1:8000/api/dashboard/summary
Invoke-RestMethod http://127.0.0.1:8000/api/invoices/<invoice_id>/timeline
```
Existing databases are upgraded automatically at startup (additive migration). Optional setting: `BUSINESS_TIMEZONE` (default `Asia/Kolkata`).

## Voice (B3, Hey Koala)
Needs real credentials in `backend/.env` (git-ignored). See `docs/VOICE_SMOKE_TEST.md` for the full authorised real-provider test. Required settings: `HEYKOALA_API_KEY`, `PUBLIC_BASE_URL` (public **https** URL, e.g. a tunnel), `HEYKOALA_AGENT_CONFIG_SECRET`, `HEYKOALA_EVENTS_SECRET` (generate each with `python -c "import secrets; print(secrets.token_urlsafe(48))"`). Without them the rest of the API works and `POST /api/voice/sessions` returns a safe `HEYKOALA_CONFIG_MISSING`.

| Status | What |
|---|---|
| Implemented and tested | session create/get, agent-config callback, lifecycle webhook, transcript submit/get, migration, activity logging |
| Mocked in automated tests | all Hey Koala HTTP traffic (`httpx.MockTransport`); no key is needed for `pytest` |
| Verified through a real provider session | **not yet** |
| Not supported | outbound phone (PSTN) calls; Bedrock analysis (B4) |

## AI analysis (B4, ForgeX model gateway)
Set `FORGEX_MODEL_API_KEY` in `backend/.env` (optional: `FORGEX_MODEL_ID`, default `anthropic/claude-haiku-5.5`; see `.env.example`). Without it the rest of the app works and `POST /api/voice/sessions/{id}/analyze` returns `MODEL_CONFIGURATION_MISSING`. Details: `docs/AI_ANALYSIS.md`.

| Status | What |
|---|---|
| Implemented and tested | analyze/get endpoints, sanitisation, evidence + consistency validation, human-review rules, persistence, idempotency, migration 4 |
| Mocked in automated tests | the ForgeX model gateway (no budget is used by `pytest`) |
| Verified against the live gateway | **not yet** — run `python scripts/smoke_test_bedrock_analysis.py` (synthetic data, one call) |
| Not supported | task creation / policy engine (B5), any automatic financial or external action |

## Policy, review and tasks (B5)
`GET /api/analyses/{id}/policy`, `POST /api/analyses/{id}/review`, `PATCH /api/tasks/{id}`, `GET /api/tasks?invoice_id=&analysis_id=`. No new environment variables or dependencies (uses `ANALYSIS_CONFIDENCE_THRESHOLD` from B4). Docs: `docs/POLICY_ENGINE.md`, `docs/REVIEW_WORKFLOW.md`.

| Status | What |
|---|---|
| Implemented and tested | policy engine, review state machine, transactional task creation, duplicate/concurrency protection, task updates, audit events, webhook reliability, migration 5 |
| Mocked in automated tests | the ForgeX model gateway and all Hey Koala traffic |
| Not integrated | **Zespan** (no documentation/credentials available), authentication/RBAC (reviewer identity is unverified) |

## Run tests
```powershell
cd backend
pytest -q
```

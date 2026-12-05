# RecoverAI

AI-powered B2B invoice resolution platform (ForgeX 2026). RecoverAI doesn't just remind customers to pay — it identifies *why* invoices are delayed and turns the blockers into trackable resolution workflows.

**Status: B1 backend foundation (hackathon prototype). Not production-ready** — no authentication, multi-tenancy, migrations or privacy controls yet. Hey Koala, Bedrock and Zespan are not integrated yet.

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

## Run tests
```powershell
cd backend
pytest -q
```

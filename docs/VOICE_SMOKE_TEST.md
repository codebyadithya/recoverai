# Real Hey Koala smoke test (authorised, synthetic data only)

Automated tests mock the provider. **B3 is not provider-verified until this checklist passes.** Use a consenting teammate (e.g. Darshan) and synthetic invoices only; never real customers. If anything below fails, record the actual error and ask the Hey Koala mentor — do not simulate success.

## Setup (PowerShell)
```powershell
cd backend
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env        # then edit .env (it is git-ignored)
python -c "import secrets; print(secrets.token_urlsafe(48))"   # run twice: agent-config and events secrets
```
In `backend/.env` set `HEYKOALA_API_KEY`, `HEYKOALA_AGENT_CONFIG_SECRET`, `HEYKOALA_EVENTS_SECRET`, and `PUBLIC_BASE_URL` (step 2). Never paste these into chat, commits or any `VITE_` variable.

## Steps
1. `uvicorn app.main:app --reload --port 8000`, then `POST http://127.0.0.1:8000/api/invoices/seed`.
2. Start a public HTTPS tunnel to port 8000 (e.g. `cloudflared tunnel --url http://localhost:8000` or `ngrok http 8000`), put its `https://...` origin in `PUBLIC_BASE_URL`, restart uvicorn. Check `https://<tunnel>/api/health` from another network/phone.
3. (Optional, needs the key) confirm the configured providers/models are enabled for the account: `GET https://worker.heykoala.ai/providers` and `/providers/{type}/{provider}/models` with header `X-API-Key`. Adjust `HEYKOALA_*` model settings in `.env` if not.
4. Pick an invoice id from `GET /api/invoices` (e.g. INV-1042) and create a session:
   ```powershell
   $inv = (Invoke-RestMethod http://127.0.0.1:8000/api/invoices?search=INV-1042).items[0].id
   $r = Invoke-RestMethod -Method Post http://127.0.0.1:8000/api/voice/sessions -ContentType application/json `
        -Headers @{"Idempotency-Key"=[guid]::NewGuid().ToString()} -Body (@{invoice_id=$inv} | ConvertTo-Json)
   $r | Select-Object session_id, room_name, agent_name, status   # do not print $r.token
   ```
   Expect `status: READY`, a real `room_name`, a non-empty token. Verify the token is absent from the DB and logs.
5. Join the room from the frontend through the Hey Koala SDK (token from step 4), allow the microphone, speak a short test conversation (e.g. "We haven't received the GRN").
6. Verify in the uvicorn log (no transcript text, no tokens): the agent-config callback hit `/api/voice/agent-config/…` (200) and event callbacks arrived.
7. `GET /api/voice/sessions/{session_id}` — `status` should move to `ACTIVE`, then `ENDED` after leaving; `started_at`/`ended_at` populated.
8. If events are rejected with 422 `UNKNOWN_VOICE_EVENT`, the log line "Unrecognised voice event payload (keys=[...])" lists the real field names (values are never logged). Send those key names to the mentor and update the adapter in `app/services/voice_event_service.py` (constants `F_*`) plus its tests.
9. `POST .../transcript` for each final SDK entry (frontend), then `GET /api/voice/sessions/{id}/transcript` — entries present in order.
10. `git status` / `git grep` for the key, secrets and token — nothing found; `.env` untracked.

## Reliability add-on (B8)
After the basic checks above, run the reliability matrix in `docs/VOICE_RELIABILITY_TEST.md` (noise, competing voices, short replies, confirmation of important statements). Confirm the served configuration with the diagnostic and note the active `HEYKOALA_VAD_PROFILE` and noise provider in your results. Nothing about B8 is live-verified until this has been done with real people.

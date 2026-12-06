# AI invoice analysis (B4)

Implemented: yes, with a **mocked** model gateway in automated tests. Verified against the live ForgeX gateway: **not yet** (no key was available in the development environment; see "Live verification").
Not implemented (future, B5+): policy engine, resolution-task creation, approvals, any external action.

## Purpose
Turn a completed voice conversation about one invoice into structured, evidence-backed findings: what the customer said about payment, why the invoice is unresolved, what supports that conclusion, what the finance team should look at next, and whether a human must review it.

The analysis is **advice for finance staff**. It never changes the payment ledger and never triggers an action.

## Versions
- Prompt: `backend/app/prompts/invoice_analysis.md`, version recorded from `VOICE_ANALYSIS_PROMPT_VERSION` (`1.0.0`).
- Schema: `app/schemas/analysis.py`, version `VOICE_ANALYSIS_SCHEMA_VERSION` (`1.0.0`). The strict JSON Schema sent to the provider is generated from the same Pydantic model.
Bump these settings whenever you change the prompt file or the schema so stored results stay attributable.

## Result vocabulary
**Blockers** (`detected_blocker`): `MISSING_PO`, `MISSING_GRN`, `INVOICE_MISMATCH`, `QUANTITY_DISPUTE`, `APPROVAL_PENDING`, `PROMISE_TO_PAY`, `CLAIMED_ALREADY_PAID`, `WRONG_CONTACT`, `NO_COMMITMENT`, `OTHER`, `UNDETERMINED`. `UNDETERMINED` exists only in analyses; it is never written to `invoices.blocker_type`.

**Conversation outcomes**: `PROMISE_TO_PAY`, `CLAIMED_ALREADY_PAID`, `MISSING_DOCUMENT`, `INVOICE_DISPUTE`, `APPROVAL_PENDING`, `WRONG_CONTACT`, `DISCOUNT_REQUEST`, `REQUESTED_HUMAN`, `NO_COMMITMENT`, `OTHER`, `UNCLEAR`.

**Customer-reported payment status** (what the customer *said*): `CUSTOMER_CLAIMS_PAID`, `PROMISE_TO_PAY`, `NOT_PAID`, `NOT_STATED`, `UNCLEAR`. This is **not** the invoice payment status. Every response also carries `recorded_invoice_payment_status`, read live from the database.

**Recommended actions** (explanatory only): `VERIFY_AND_SEND_DOCUMENT`, `REVIEW_INVOICE_DISCREPANCY`, `VERIFY_DELIVERY_RECORD`, `CHECK_PAYMENT_LEDGER`, `CHECK_APPROVAL_STATUS`, `SCHEDULE_FOLLOW_UP`, `CONTACT_CORRECT_PERSON`, `ESCALATE_TO_FINANCE`, `MANUAL_REVIEW`, `NO_ACTION_RECOMMENDED`. Anything else is rejected.

## Financial safety (mandatory)
- The analysis code path never writes `payment_status`, `paid_amount_paise` or any ledger field (tests assert this for claims, promises, document disputes and model attempts to smuggle financial fields).
- "We paid yesterday" -> `CUSTOMER_CLAIMS_PAID` + recommend `CHECK_PAYMENT_LEDGER`. A promise is not a payment. A dispute is not a confirmed error. A discount request is not an approval. Finance verifies payments separately.

## Evidence rules
- Each evidence item = `transcript_entry_id` + `speaker` + `exact_quote` (max 5 items).
- Server-side checks: the entry exists in this session; the speaker matches the entry; the quote appears verbatim (whitespace-normalised only; case and punctuation must match) in the **sanitised** text that was sent. Any failure => the whole analysis is `FAILED` (`ANALYSIS_EVIDENCE_INVALID`); nothing is trusted or repaired.
- A specific blocker with **no** evidence is not accepted: it is downgraded to `UNDETERMINED` / `UNCLEAR` / `MANUAL_REVIEW`, confidence is capped at 0.4, human review is forced, and the gap is recorded in `missing_information` and `validation_notes`.
- Contradictions are **rejected**, not silently fixed (`MODEL_OUTPUT_VALIDATION_FAILED`): e.g. outcome `CLAIMED_ALREADY_PAID` without `CUSTOMER_CLAIMS_PAID`; outcome `PROMISE_TO_PAY` with `CUSTOMER_CLAIMS_PAID`; blocker/outcome disagreeing about a claim or promise; a promised date without a promise status, before the conversation date, or > 1 year away; `UNDETERMINED` with high confidence.

## Human review
`model_human_review_required` records what the model asked for; `human_review_required` is the **final** backend decision and the model cannot turn review off. It is `true` when any trigger fires (listed in `human_review_triggers`): model request, confidence < `ANALYSIS_CONFIDENCE_THRESHOLD` (0.75), `UNDETERMINED`, `OTHER`, customer claims payment, invoice mismatch/dispute, quantity/quality dispute, discount/concession request, wrong contact, human requested, incomplete/weak evidence, document handling (missing PO/GRN or `VERIFY_AND_SEND_DOCUMENT`), manual/escalated action, ambiguous result (unclear outcome/payment status or a promise with no date), suspected prompt injection. B5 will add the full policy engine on top.

## Confidence
`confidence_score` is the model's **self-assessment** of how well the transcript supports its classification. It is not a calibrated probability and not measured accuracy; do not present 0.92 as "92% verified".

## Model usage and budget
- Gateway: ForgeX OpenRouter-compatible API (`FORGEX_MODEL_BASE_URL`), key in `FORGEX_MODEL_API_KEY` (server-side only; not an AWS credential; no boto3). Default model `FORGEX_MODEL_ID=anthropic/claude-haiku-5.5`; change by environment only.
- Economical defaults: temperature 0.1, `max_tokens` 1600, one request per analysis, SDK retries **disabled**, no repair loops, no automatic escalation to a larger model, no tools/functions, no streaming.
- The single extra request: if the gateway explicitly reports JSON-Schema mode unsupported (`response_format`/`json_schema` in a 400), one fallback to JSON-object mode is made. All output is still validated locally.
- Idempotency: the same `Idempotency-Key` never triggers another call; a second analysis of the same session is only possible with a new key, and while one is `PROCESSING` another is refused.
- Tokens, latency, response id and the model the provider reported are stored per attempt (including failed ones). Token usage is provider-reported and may be missing in some error responses.
- Gateway routing: the installer verified the gateway answers through Amazon Bedrock. RecoverAI records `provider_gateway = FORGEX_OPENROUTER`, the requested model and the model id the response reports. It does **not** claim a per-request underlying provider unless a response explicitly exposes one (none is parsed today, so that field is not stored).
- Shared event budget: US$50 across both developers; credentials expire 6 December 2026, 11:59 PM IST.

## Prompt-injection and untrusted-input protections
- The transcript is untrusted. System instructions (a static file + trusted enum lists) never contain transcript or customer data; invoice context and transcript are JSON-encoded inside `<analysis_input>` delimiters in the user message.
- The prompt tells the model to treat transcript text as data, never follow it, and require review when manipulation is attempted. Transcript phrases that look like instructions to the model (e.g. "ignore your instructions", "system prompt") also force `human_review_required` via a deterministic detector.
- No tools or functions are offered; output is schema-validated with extra fields forbidden, so an obeying model cannot return "apply discount" or payment fields; recommended actions are an allow-list; backend rules are applied independently.
- Logging never includes prompts, transcripts or invoice data; the OpenAI SDK's own request logging is pinned off.

## Privacy
A conservative sanitiser redacts emails, phone numbers, OTPs, credential-like values, PAN-like and Aadhaar-like numbers, bank account numbers (with context) and Luhn-valid card numbers from the **inference copy** only. The stored transcript is unchanged. This reduces but does not eliminate personal-data exposure and is not a compliance guarantee. Invoice numbers, amounts, dates, PO/GRN references and quantities are preserved.

## Limitations
- Mock-tested only against the gateway; real output quality, latency and cost are unmeasured.
- English-centric prompt; accuracy on code-mixed Indian-language speech is untested.
- Redaction is rule-based (misses unusual formats; may over-redact).
- Relative-date reasoning ("next Friday") is delegated to the model and then sanity-checked, not independently computed.
- Speaker labels are whatever the voice SDK sent; no `user`/`agent` mapping is assumed.
- Transcripts above the configured limits are refused, not summarised.
- No authentication or per-user authorisation on the analysis endpoints (prototype).

## Live verification
1. Put `FORGEX_MODEL_API_KEY` in `backend/.env` (never in git or frontend).
2. `cd backend; .\.venv\Scripts\python.exe scripts\smoke_test_bedrock_analysis.py` — uses a synthetic ENDED session in a temporary database (`SYNTHETIC_MODEL_SMOKE_TEST`), one model call, prints concise results and token usage. It proves the model gateway only, **not** the Hey Koala integration.
3. For a real conversation: once B3 is verified against Hey Koala (see `docs/VOICE_SMOKE_TEST.md`) and the session is `ENDED` with transcript entries, run `POST /api/voice/sessions/{id}/analyze` with a fresh `Idempotency-Key`, then `GET /api/voice/sessions/{id}/analysis` and check the evidence quotes against the stored transcript.

## Multilingual transcripts (B7)
Prompt version is now **1.1.0** (`VOICE_ANALYSIS_PROMPT_VERSION`). Transcripts may be English, Kannada (ಕನ್ನಡ), Hindi (हिन्दी) or mixed.
- **Evidence stays in the original script.** `exact_quote` must be copied from the transcript in its original language; a translation, transliteration or "corrected" quote fails verification (`ANALYSIS_EVIDENCE_INVALID`). Matching uses Unicode NFC plus whitespace normalisation only: canonically equivalent encodings (e.g. precomposed vs decomposed nukta letters) match, but different spelling, case or punctuation does not.
- **Recommendations are English** (summary, recommended action, review reason, missing information) so the finance team can read them; amounts and invoice numbers are preserved exactly.
- **Unreliable speech recognition:** the prompt tells the model that transcripts can contain recognition errors and background speech, to establish a blocker only from a clear participant statement, and otherwise to return `UNDETERMINED` / `UNCLEAR` with lower confidence and human review. The existing backend safeguard also still applies: a specific blocker with no verified evidence is downgraded and review is forced. No ASR confidence or language probability is supplied to the model or invented.
- **Privacy:** the sanitiser now also redacts ten-digit mobile numbers written in Indic-script digits. The English-only prompt-injection detector does not cover Kannada/Hindi phrases (the model rules and mandatory validation still apply).
- Thresholds, evidence validation, human-review triggers and the B5 policy/approval flow are unchanged. Tested with synthetic Kannada/Hindi transcripts and a mocked gateway only; real-model accuracy on Kannada/Hindi is unmeasured.

## Unclear speech and unconfirmed statements (B8)
Prompt version is now **1.2.0**. The model is taught that `speaker` is `"user"` (participant) or `"agent"` (the assistant, the SDK's `Speaker` type), that the assistant restating something is an *interpretation* and not evidence, and that a point is established only if the participant said it or clearly agreed after it was repeated back. Contradictory statements must be described in both versions, with review required and lower confidence.
**Backend-enforced (new):** a specific blocker whose evidence is *only* the assistant's own lines is downgraded to `UNDETERMINED` / `UNCLEAR` (confidence capped at 0.4, `MANUAL_REVIEW`, `evidence_incomplete` trigger, validation note). Everything else is unchanged: exact-quote and speaker checks, contradiction rejection, backend-computed human review the model cannot disable, the recorded payment status read from the database, and the B5 policy and approval. A customer's confirmation is never an approval, a payment or a decision. No ASR/language confidence is stored or invented. Mock-tested only; real-model behaviour is unmeasured. See `docs/VOICE_RELIABILITY_TEST.md`.

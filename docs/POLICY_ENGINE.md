# Policy engine (B5)

**Status:** implemented and tested with a mocked model gateway and mocked Hey Koala traffic. Not verified against the live ForgeX gateway or a real Hey Koala session.

The Python policy engine (`backend/app/services/policy_engine.py`) is the **enforcement authority**. It is a pure function: no database, no clock, no network, no model. The AI recommends; Python decides what may happen; a human approves; the database remains the source of truth for money.

## Inputs (all validated B4 / database values)
Stored analysis status and validated result (`detected_blocker`, `conversation_outcome`, `customer_reported_payment_status`, `recommended_action_type`, `confidence_score`, `evidence`, `promised_payment_date`, B4's `human_review_required`), the invoice's **current** `payment_status` and balance (read live from SQLite), days overdue (business timezone), whether a task already exists for this analysis, and which task types are already active on the invoice. Fields the model might add (e.g. `policy_status`, `approved`) are ignored.

## Output (`PolicyEvaluation`)
`policy_version`, `policy_status` (`ALLOWED` | `REQUIRES_REVIEW` | `BLOCKED`), `permitted`, `human_review_required`, `requires_human_confirmation` (always `true` in B5), `proposed_task_type`, `proposed_priority`, `allowed_task_types`, `blocked_task_types`, `restricted_actions`, `policy_reasons[]` (`rule_id`, `code`, `severity`, `message`), `evaluated_at`. Identical inputs give identical output (only `evaluated_at` is supplied by the caller).

Strictest outcome wins: any `BLOCK` reason => `BLOCKED`; else any `REVIEW` reason => `REQUIRES_REVIEW`; else `ALLOWED`. **Even `ALLOWED` needs an explicit human approval** before a task exists; `REQUIRES_REVIEW` additionally needs a written justification (>= 10 characters).

## Rules (policy version 1.0.0)
| Rule | Condition | Effect |
|---|---|---|
| P1 | invoice `CANCELLED` / `PAID` / zero balance | **BLOCK** (`INVOICE_CANCELLED`, `INVOICE_PAID`, `NO_OUTSTANDING_BALANCE`). No administrative exception is defined in B5. |
| P2 | analysis not `COMPLETED` or no result | **BLOCK** `ANALYSIS_NOT_COMPLETED` |
| P3 | recommended action maps to no task (`NO_ACTION_RECOMMENDED`) | **BLOCK** `NO_TASK_FOR_ACTION` |
| P4 | confidence missing / not a finite number in [0,1] | REVIEW `CONFIDENCE_INVALID` |
| P4 | confidence < `ANALYSIS_CONFIDENCE_THRESHOLD` (default 0.75) | REVIEW `CONFIDENCE_BELOW_THRESHOLD`. Model confidence is a self-assessment, not measured accuracy. |
| P5 | no verified evidence | REVIEW `EVIDENCE_MISSING`; task type forced to `MANUAL_REVIEW` |
| P6 | **customer claims payment** | REVIEW `PAYMENT_CLAIM_REQUIRES_VERIFICATION`; task forced to `VERIFY_PAYMENT`. Recorded only as an unverified claim. |
| P7 | **payment promise** | with validated date: INFO `PAYMENT_PROMISE_RECORDED`; without: REVIEW. A promise is not a payment. |
| P8 | **discount / concession request** | REVIEW `DISCOUNT_REQUIRES_FINANCE_REVIEW`; task forced to `MANUAL_REVIEW`; `APPROVE_DISCOUNT`, `GRANT_PAYMENT_EXTENSION` restricted |
| P9 | invoice mismatch / quantity dispute / invoice dispute | REVIEW; task `REVIEW_INVOICE_DISPUTE` |
| P10 | missing PO/GRN / document handling | REVIEW; `SEND_DOCUMENT_EXTERNALLY` restricted (B5 never sends anything) |
| P11 | wrong contact | REVIEW |
| P12 | `UNDETERMINED` / `OTHER` / `UNCLEAR` / human requested | REVIEW; task forced to `MANUAL_REVIEW` |
| P13 | B4's own `human_review_required` | REVIEW |
| P14 | a task already exists for this analysis | **BLOCK** `TASK_ALREADY_CREATED` |
| P15 | an active task of the same type exists on the invoice | **BLOCK** `DUPLICATE_ACTIVE_TASK` |

Task-type override priority: discount (P8) > payment claim (P6) > weak evidence / uncertain (P5, P12) > the action's natural mapping.

Action -> task type: `VERIFY_AND_SEND_DOCUMENT`->`VERIFY_AND_SEND_DOCUMENT`; `REVIEW_INVOICE_DISCREPANCY`, `VERIFY_DELIVERY_RECORD`->`REVIEW_INVOICE_DISPUTE`; `CHECK_PAYMENT_LEDGER`->`VERIFY_PAYMENT`; `CHECK_APPROVAL_STATUS`, `SCHEDULE_FOLLOW_UP`->`SCHEDULE_FOLLOW_UP`; `CONTACT_CORRECT_PERSON`->`CONTACT_CORRECT_PERSON`; `ESCALATE_TO_FINANCE`, `MANUAL_REVIEW`->`MANUAL_REVIEW`.

Priority (deterministic, never from model text): `URGENT` if > 90 days overdue; `HIGH` if a payment claim / dispute / discount or > 30 days overdue; `LOW` for a validated promise follow-up; else `MEDIUM`.

**Financial restrictions (always listed in `restricted_actions`):** `MARK_INVOICE_PAID`, `REDUCE_OUTSTANDING_BALANCE`, `CREATE_PAYMENT_RECORD`, `MODIFY_INVOICE_AMOUNT`. No B5 code path writes `payment_status`, `paid_amount_paise` or any invoice amount; tests assert the ledger is unchanged after analysis, approval, task creation and task completion.

## What B5 does not do
No discount approval, payment processing, invoice edits, document sending or customer commitments. Tasks have **no due date** (B5 does not derive deadlines from customer statements); a validated promised date appears in the task description only.

## Authentication limitation
The API has **no authentication**. `reviewer_label` is free text and `reviewer_verified` is always `false`. Policy + transaction integrity are fully enforced server-side, but this is **not production-grade financial authorization**. Real roles/RBAC (reviewer vs viewer) are future work; the services take the reviewer as a parameter so identity can be injected later.

## Zespan evaluation
**Outcome: not implementable with the information available. No integration exists and none is claimed.**
Evidence: the repository and environment contain no Zespan documentation, SDK reference, endpoint list, credentials or event instructions (the only mentions are the project notes "Zespan where supported"). No adapter, endpoint or SDK method was invented. The Python engine above does not depend on Zespan.
To proceed, obtain from the ForgeX organisers: whether Zespan is server-side (REST/SDK/MCP) or dashboard-only, its auth scheme and credentials, and its capabilities. If it is server-side, add a small adapter under `backend/app/integrations/zespan/` (timeouts, idempotent calls, mocked tests, secrets in env) strictly as an *additional* signal; Python must remain the authority. If it is dashboard-only, use it for visibility and keep this engine as the enforcement layer.

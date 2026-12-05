# Human review workflow (B5)

An AI analysis is a recommendation. A task exists only after a persisted human decision and a fresh server-side policy check.

## State machine
Derived from stored decisions (`PENDING` is never a stored row):
```
PENDING -> APPROVED | REJECTED | MANUAL_REVIEW_REQUIRED
MANUAL_REVIEW_REQUIRED -> APPROVED | REJECTED
APPROVED, REJECTED: terminal
```
- Decisions are append-only rows in `analysis_reviews`; nothing is overwritten (a manual-review request followed by an approval keeps both rows).
- A rejected or approved analysis cannot be decided again (`REVIEW_ALREADY_DECIDED`); a changed mind needs a **new analysis**. A second manual-review request is `INVALID_REVIEW_TRANSITION`.
- The database enforces it too: partial unique indexes allow one terminal decision and one manual-review row per analysis; one task per analysis and per review.

## Approving
`POST /api/analyses/{id}/review` with `decision: APPROVE` and `confirm: true`:
1. Reload the analysis and invoice; reject if not `COMPLETED` (`ANALYSIS_NOT_COMPLETED`) or if the analysis, session and invoice do not match (`ANALYSIS_CONTEXT_INVALID`).
2. Re-run the policy from current data. `BLOCKED` => `409 POLICY_BLOCKED` (the refusal is audited as `POLICY_EVALUATED` + `POLICY_BLOCKED_ACTION`, nothing else is written).
3. `REQUIRES_REVIEW` => a `comment` of at least 10 characters is required (`422 REVIEW_COMMENT_REQUIRED`).
4. In **one transaction**: insert the review, insert the task (linked to analysis, review, voice session, invoice), write `POLICY_EVALUATED`, `REVIEW_APPROVED`, `RESOLUTION_TASK_CREATED`, commit. Any failure rolls everything back and the `Idempotency-Key` stays unused.

Rejecting needs `rejection_reason` (>= 5 chars) and works even when policy would block approval. Requesting manual review is allowed from `PENDING`.

## Idempotency and concurrency
`Idempotency-Key` is required. Same key + same decision => the stored result (`200`, `reused: true`, no new rows or events). Same key with a different decision or analysis => `409 REVIEW_IDEMPOTENCY_CONFLICT`. Concurrent approvals: unique constraints let exactly one commit; the others get `REVIEW_ALREADY_DECIDED` (or the stored result when they used the same key).

## Task lifecycle (`PATCH /api/tasks/{id}`)
`OPEN -> IN_PROGRESS | COMPLETED | CANCELLED`; `IN_PROGRESS -> OPEN | COMPLETED | CANCELLED`; `AWAITING_APPROVAL -> OPEN | CANCELLED`; `COMPLETED` and `CANCELLED` are terminal. Same status again is a no-op. Completing a task means the operational work is done; it never changes invoice payment fields and is not proof of payment. Each change writes `TASK_STATUS_CHANGED` (with `from_status`, `to_status`, unverified actor label).

## Audit events (activity log)
Written: `POLICY_EVALUATED`, `REVIEW_APPROVED`, `REVIEW_REJECTED`, `MANUAL_REVIEW_REQUIRED`, `RESOLUTION_TASK_CREATED`, `TASK_STATUS_CHANGED`, `POLICY_BLOCKED_ACTION`, `WEBHOOK_DUPLICATE_IGNORED`, `WEBHOOK_PROCESSING_FAILED`. Metadata holds IDs, enums and reason codes only: never comments, transcripts or secrets. `REVIEW_REQUESTED` is **not** emitted: no "pending" row is stored (pending is derived), so there is no moment to record; the first persisted fact is the decision itself. Audit rows are never updated or deleted by the application; `WEBHOOK_PROCESSING_FAILED` is best-effort (it cannot be saved if the database itself is down).

## Limits
Unauthenticated demo: reviewer identity is an unverified label. See `docs/POLICY_ENGINE.md`.

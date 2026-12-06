import { request } from "../../lib/api";
import type { OperatorCallPayload, OutboundCall, OutboundCallList, OutboundDispatchResult, OutboundReadinessInfo } from "./outboundCallTypes";

/** Read-only, no token: GET /api/outbound/calls?invoice_id=&limit=&offset= (default 50, max 100). */
export function listOutboundCalls(invoiceId: string, opts: { limit?: number; offset?: number; signal?: AbortSignal } = {}) {
  return request<OutboundCallList>("/api/outbound/calls", {
    query: { invoice_id: invoiceId, limit: opts.limit ?? 20, offset: opts.offset },
    signal: opts.signal,
  });
}

/** Safe configuration summary used to decide whether Place Phone Call may be offered. */
export function getOutboundReadiness(signal?: AbortSignal) {
  return request<OutboundReadinessInfo>("/api/outbound/readiness", { signal });
}

/** One persisted call. Polled after dispatch; never infers an answer. */
export function getOutboundCall(id: string, signal?: AbortSignal) {
  return request<OutboundCall>(`/api/outbound/calls/${encodeURIComponent(id)}`, { signal });
}

// Backend waits up to 30 s for the provider; allow a little longer so a slow-but-successful answer is not cut off.
const DISPATCH_TIMEOUT_MS = 45_000;

/**
 * Places ONE real phone call. The operator token is passed in by the caller for this single request and is
 * never stored here. Not retried automatically: a repeat with the same `idempotencyKey` is a safe replay.
 */
export function placeOperatorCall(payload: OperatorCallPayload, idempotencyKey: string, operatorToken: string, signal?: AbortSignal) {
  return request<OutboundDispatchResult>("/api/outbound/operator/calls", {
    method: "POST",
    body: payload,
    headers: { "Idempotency-Key": idempotencyKey, "X-RecoverAI-Operator-Token": operatorToken },
    signal,
    timeoutMs: DISPATCH_TIMEOUT_MS,
  });
}

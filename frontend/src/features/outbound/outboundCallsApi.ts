import { request } from "../../lib/api";
import type { OutboundCallList } from "./outboundCallTypes";

/** Read-only, no token: GET /api/outbound/calls?invoice_id=&limit=&offset= (default 50, max 100). */
export function listOutboundCalls(invoiceId: string, opts: { limit?: number; offset?: number; signal?: AbortSignal } = {}) {
  return request<OutboundCallList>("/api/outbound/calls", {
    query: { invoice_id: invoiceId, limit: opts.limit ?? 20, offset: opts.offset },
    signal: opts.signal,
  });
}

import { useApiQuery } from "../../hooks/useApiQuery";
import { OutboundCallHistory } from "./OutboundCallHistory";
import type { OutboundHistoryState } from "./OutboundCallHistory";
import { OutboundStatusNotice } from "./OutboundStatusBadge";
import { listOutboundCalls } from "./outboundCallsApi";

/** Persisted outbound calls for one invoice, straight from the backend. Nothing is inferred beyond `state`. */
export function InvoiceOutboundCalls({ invoiceId, refreshKey = 0 }: { invoiceId: string; refreshKey?: number }) {
  const { state, retry } = useApiQuery((signal) => listOutboundCalls(invoiceId, { signal }), [invoiceId, refreshKey]);

  let view: OutboundHistoryState;
  if (state.status === "loading") view = { kind: "loading" };
  else if (state.status === "error") view = { kind: "error", message: state.error.userMessage, onRetry: retry };
  else
    view = {
      kind: "loaded",
      onRefresh: retry,
      rows: state.data.items.map((c) => ({
        id: c.outbound_call_id,
        createdAt: c.created_at,
        maskedDestination: c.destination_masked,
        status: c.state,
        language: c.language_code ?? "en-IN",
        failureCode: c.state === "FAILED" ? c.failure_code : null,
        failureMessage: c.state === "FAILED" || c.state === "OUTCOME_UNKNOWN" ? c.failure_message : null,
        dispatchedAt: c.dispatched_at,
        completedAt: c.completed_at,
      })),
    };
  const unresolved = state.status === "success" && state.data.items.some((c) => c.state === "OUTCOME_UNKNOWN");
  return <div id="outbound-calls"><OutboundCallHistory state={view} banner={unresolved ? <OutboundStatusNotice status="OUTCOME_UNKNOWN" /> : undefined} /></div>;
}

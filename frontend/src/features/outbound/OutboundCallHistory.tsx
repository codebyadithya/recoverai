import type { ReactNode } from "react";
import { Card } from "../../components/ui/Card";
import { Skeleton } from "../../components/ui/Skeleton";
import { Button } from "../../components/ui/Button";
import { formatTimestamp } from "../../lib/formatters";
import { OutboundStatusBadge } from "./OutboundStatusBadge";

/** Presentation row. The destination must already be masked by the caller. */
export interface OutboundCallRowView {
  id: string;
  createdAt: string;
  maskedDestination: string;
  status: string;
  language?: string | null;
  failureCode?: string | null;
  failureMessage?: string | null;
  dispatchedAt?: string | null;
  completedAt?: string | null;
  detailHref?: string;
}

export type OutboundHistoryState =
  | { kind: "unavailable" }
  | { kind: "loading" }
  | { kind: "error"; message: string; onRetry: () => void }
  | { kind: "loaded"; rows: OutboundCallRowView[]; onRefresh?: () => void };

export function OutboundCallHistory({ state, banner }: { state: OutboundHistoryState; banner?: ReactNode }) {
  return (
    <Card title="Outbound calls" description="Telephone calls placed about this invoice. Separate from browser voice sessions." action={state.kind === "loaded" && state.onRefresh ? <Button size="sm" variant="outline" onClick={state.onRefresh}>Refresh</Button> : undefined}>
      {banner && <div className="mb-3">{banner}</div>}
      {state.kind === "loading" && <div role="status" aria-label="Loading outbound calls" className="space-y-2"><Skeleton className="h-9 w-full" /><Skeleton className="h-9 w-full" /></div>}
      {state.kind === "unavailable" && <p role="status" className="text-sm text-muted">Outbound call history will appear here once phone calling is connected to the backend.</p>}
      {state.kind === "error" && (
        <div role="alert" className="flex flex-wrap items-center justify-between gap-3 text-sm">
          <span>{state.message}</span><Button size="sm" variant="outline" onClick={state.onRetry}>Retry</Button>
        </div>
      )}
      {state.kind === "loaded" && state.rows.length === 0 && <p role="status" className="text-sm text-muted"><span className="font-medium text-ink">No outbound calls yet.</span> Calls placed about this invoice will be listed here.</p>}
      {state.kind === "loaded" && state.rows.length > 0 && (
        <ul className="divide-y divide-line">
          {state.rows.map((r) => (
            <li key={r.id} className="flex flex-wrap items-center gap-x-4 gap-y-1.5 py-2.5 text-sm first:pt-0 last:pb-0">
              <time dateTime={r.createdAt} className="w-40 shrink-0 tabular-nums">{formatTimestamp(r.createdAt)}</time>
              <span className="tabular-nums text-muted"><span className="sr-only">Destination </span>{r.maskedDestination}</span>
              {r.language && <span className="text-muted"><span className="sr-only">Language </span>{r.language}</span>}
              {r.dispatchedAt && <span className="text-xs text-muted">Dispatched <time dateTime={r.dispatchedAt} className="tabular-nums">{formatTimestamp(r.dispatchedAt)}</time></span>}
              {r.completedAt && <span className="text-xs text-muted">Completed <time dateTime={r.completedAt} className="tabular-nums">{formatTimestamp(r.completedAt)}</time></span>}
              {(r.failureMessage || r.failureCode) && <span className="text-xs text-muted">{r.failureMessage ?? r.failureCode}</span>}
              <span className="ml-auto flex items-center gap-3"><OutboundStatusBadge status={r.status} />{r.detailHref && <a href={r.detailHref} className="font-medium text-brand hover:underline">View details</a>}</span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

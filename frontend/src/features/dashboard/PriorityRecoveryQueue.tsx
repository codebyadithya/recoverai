import { Link } from "react-router-dom";
import { ArrowRight, History, Inbox } from "lucide-react";
import { Card } from "../../components/ui/Card";
import { Badge } from "../../components/ui/Badge";
import { Skeleton } from "../../components/ui/Skeleton";
import { formatDate, formatPaise, formatTimestamp } from "../../lib/formatters";
import { toApiError } from "../../lib/api-error";
import { CATEGORY, EVENT_LABELS, categoryOf } from "../activity/eventMeta";
import { useDemo } from "../demo/demoStore";
import { RISK_VARIANT, daysOverdue, nextAction, outstanding, riskLevel } from "../receivables/recovery";
import { useRecoveryQueue } from "../receivables/useRecoveryQueue";

export function PriorityRecoveryQueue() {
  const { state, retry, timelines } = useRecoveryQueue(6);
  const { rules } = useDemo();
  return (
    <div className="grid gap-6 xl:grid-cols-3">
      <Card className="xl:col-span-2" title="Priority recovery queue" description="Oldest overdue invoices first (live). Next actions are rule-based suggestions, not approved actions."
        action={<Link to="/invoices?overdue_only=true" className="inline-flex items-center gap-1 text-xs font-medium text-brand hover:underline">All overdue <ArrowRight className="size-3.5" aria-hidden="true" /></Link>}>
        {state.status === "loading" && <div role="status" aria-label="Loading recovery queue" className="space-y-2">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-10 w-full" />)}</div>}
        {state.status === "error" && (
          <div role="alert" className="flex flex-wrap items-center justify-between gap-3 text-sm"><span>{toApiError(state.error).userMessage}</span><button type="button" onClick={retry} className="font-medium text-brand hover:underline">Retry</button></div>
        )}
        {state.status === "success" && state.data.items.length === 0 && <p className="flex items-center gap-2 text-sm text-muted"><Inbox className="size-4" aria-hidden="true" />No overdue invoices. Nothing needs chasing right now.</p>}
        {state.status === "success" && state.data.items.length > 0 && (
          <div className="-mx-5 -mb-5 overflow-x-auto">
            <table className="w-full min-w-[760px] text-left text-sm">
              <thead className="bg-page/70 text-xs text-muted">
                <tr>{["Customer", "Invoice", "Outstanding", "Due date", "Days overdue", "Last follow-up", "Suggested next action"].map((h) => <th key={h} scope="col" className="px-5 py-2.5 font-medium">{h}</th>)}</tr>
              </thead>
              <tbody className="divide-y divide-line">
                {state.data.items.map((inv) => {
                  const risk = riskLevel(inv);
                  const last = timelines?.lastFollowUp[inv.id];
                  return (
                    <tr key={inv.id} className="hover:bg-page/50">
                      <td className="max-w-48 truncate px-5 py-3 font-medium">{inv.customer_name}</td>
                      <td className="px-5 py-3"><Link to={`/invoices/${encodeURIComponent(inv.id)}`} className="font-medium text-brand hover:underline">{inv.invoice_number}</Link></td>
                      <td className="px-5 py-3 font-semibold tabular-nums">{formatPaise(outstanding(inv))}</td>
                      <td className="px-5 py-3 tabular-nums">{formatDate(inv.due_date)}</td>
                      <td className="px-5 py-3"><span className="mr-2 tabular-nums">{daysOverdue(inv)}</span><Badge variant={RISK_VARIANT[risk]}>{risk}</Badge></td>
                      <td className="px-5 py-3 text-xs text-muted">{timelines === null ? "…" : last ? formatTimestamp(last) : "None recorded"}</td>
                      <td className="px-5 py-3 text-[13px]">{nextAction(inv, rules.escalateAfterDays, rules.msmeReviewAfterDays)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Card title="Recent activity" description="Latest events on the invoices in the queue (live)." action={<Link to="/activity" className="inline-flex items-center gap-1 text-xs font-medium text-brand hover:underline"><History className="size-3.5" aria-hidden="true" />All</Link>}>
        {state.status !== "success" || timelines === null ? (
          state.status === "error" ? <p className="text-sm text-muted">Activity is unavailable while invoices can't be loaded.</p> : <div role="status" aria-label="Loading activity" className="space-y-2">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-8 w-full" />)}</div>
        ) : timelines.events.length === 0 ? (
          <p className="text-sm text-muted">{timelines.failed ? "Activity couldn't be loaded." : "No activity recorded yet. Imports, voice follow-ups, analyses and approvals will appear here."}</p>
        ) : (
          <ol className="space-y-3">
            {timelines.events.slice(0, 7).map((e) => {
              const cat = CATEGORY[categoryOf(e.event_type)];
              const Icon = cat.icon;
              return (
                <li key={e.id} className="flex gap-3">
                  <span className="mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-lg bg-page text-muted"><Icon className="size-3.5" aria-hidden="true" /></span>
                  <div className="min-w-0">
                    <p className="truncate text-[13px] font-medium">{EVENT_LABELS[e.event_type] ?? e.title}</p>
                    <p className="truncate text-xs text-muted">{e.invoice.invoice_number} · {formatTimestamp(e.created_at)}</p>
                  </div>
                </li>
              );
            })}
          </ol>
        )}
      </Card>
    </div>
  );
}

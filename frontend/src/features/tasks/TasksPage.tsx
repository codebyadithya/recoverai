import { useState } from "react";
import { Link } from "react-router-dom";
import { ClipboardCheck, Info } from "lucide-react";
import { PageContainer } from "../../components/ui/PageContainer";
import { PageHeader } from "../../components/layout/PageHeader";
import { Badge } from "../../components/ui/Badge";
import { Card } from "../../components/ui/Card";
import { StatusBadge } from "../../components/ui/StatusBadge";
import { ApiErrorState } from "../../components/ui/ApiErrorState";
import { LoadingState } from "../../components/ui/LoadingState";
import { EmptyState } from "../../components/ui/EmptyState";
import { useApiQuery } from "../../hooks/useApiQuery";
import { getTasks } from "../../lib/api";
import { formatTimestamp } from "../../lib/formatters";
import { TASK_TYPE_LABELS, labelOrFallback } from "../analysis/analysisLabels";
import { InvoicePagination } from "../invoices/InvoicePagination";
import type { ResolutionTask } from "../../types/task";

const PAGE_SIZE = 25;

function TaskRow({ task: t }: { task: ResolutionTask }) {
  return (
    <li className="min-w-0 py-4 first:pt-0 last:pb-0" data-testid="task-row">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="wrap-anywhere text-sm">{t.title}</h3>
        <StatusBadge kind="task" status={t.status} />
        <StatusBadge kind="priority" status={t.priority} />
        {t.requires_approval && <Badge variant="warning">Approval required</Badge>}
      </div>
      {t.description && <p className="wrap-anywhere mt-1 text-sm text-muted">{t.description}</p>}
      <dl className="mt-2 grid gap-x-6 gap-y-1 text-xs text-muted sm:grid-cols-2 lg:grid-cols-4">
        <div><dt className="inline">Type: </dt><dd className="inline text-ink">{labelOrFallback(TASK_TYPE_LABELS, t.task_type)}</dd></div>
        <div><dt className="inline">Assigned to: </dt><dd className="inline text-ink">{t.assigned_to ?? "Unassigned"}</dd></div>
        <div><dt className="inline">Created: </dt><dd className="inline text-ink">{formatTimestamp(t.created_at)} IST</dd></div>
        <div><dt className="inline">Updated: </dt><dd className="inline text-ink">{formatTimestamp(t.updated_at)} IST</dd></div>
        {t.due_at && <div><dt className="inline">Due: </dt><dd className="inline text-ink">{formatTimestamp(t.due_at)} IST</dd></div>}
      </dl>
      <p className="mt-2 text-xs font-medium">
        <Link to={`/invoices/${encodeURIComponent(t.invoice_id)}`} className="text-brand hover:underline">View invoice</Link>
        <span className="mx-2 text-line" aria-hidden="true">|</span>
        <Link to={`/activity?invoice=${encodeURIComponent(t.invoice_id)}`} className="text-brand hover:underline">Invoice activity</Link>
      </p>
    </li>
  );
}

export function TasksPage() {
  const [offset, setOffset] = useState(0);
  const { state, retry } = useApiQuery((signal) => getTasks({ limit: PAGE_SIZE, offset }, signal), [offset]);
  return (
    <PageContainer>
      <PageHeader title="Resolution Tasks" description="Trackable tasks created from invoice blockers, with human approval where required." />
      <p className="flex items-start gap-2 rounded-[var(--radius-card)] border border-line bg-card px-4 py-3 text-sm text-muted shadow-card">
        <Info className="mt-0.5 size-4 shrink-0 text-info" aria-hidden="true" />
        Tasks are shown read-only. The backend does not provide a way to change a task's status yet, so nothing can be marked in progress or completed from here.
      </p>
      <Card className="overflow-hidden [&>div]:p-0">
        {state.status === "loading" && <div className="p-5"><LoadingState variant="skeleton" label="Loading tasks…" /></div>}
        {state.status === "error" && <div className="p-5"><ApiErrorState error={state.error} title="Couldn't load tasks" onRetry={retry} /></div>}
        {state.status === "success" && state.data.items.length === 0 && (
          <div className="p-5">
            {state.data.total > 0 ? (
              <EmptyState icon={ClipboardCheck} title="No tasks on this page" description="This page is past the last task." action={<button type="button" className="text-sm font-medium text-brand hover:underline" onClick={() => setOffset(0)}>Back to the first page</button>} />
            ) : (
              <EmptyState icon={ClipboardCheck} title="No resolution tasks" description="Tasks appear here once a blocker has been converted into a follow-up action for your team." action={<Link to="/invoices" className="text-sm font-medium text-brand hover:underline">Go to invoices</Link>} />
            )}
          </div>
        )}
        {state.status === "success" && state.data.items.length > 0 && (
          <>
            <ul className="divide-y divide-line p-5">{state.data.items.map((t) => <TaskRow key={t.id} task={t} />)}</ul>
            <InvoicePagination total={state.data.total} limit={state.data.limit} offset={state.data.offset} onPage={setOffset} noun="task" />
          </>
        )}
      </Card>
    </PageContainer>
  );
}

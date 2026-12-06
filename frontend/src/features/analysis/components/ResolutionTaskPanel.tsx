import { Link } from "react-router-dom";
import { ClipboardCheck } from "lucide-react";
import { Card } from "../../../components/ui/Card";
import { StatusBadge } from "../../../components/ui/StatusBadge";
import { formatTimestamp } from "../../../lib/formatters";
import type { ResolutionTask } from "../../../types/task";
import { TASK_TYPE_LABELS, labelOrFallback } from "../analysisLabels";

/** Read-only: lists tasks the backend has actually created. Status updates need a documented task-update endpoint. */
export function ResolutionTaskPanel({ tasks, emptyMessage }: { tasks: ResolutionTask[]; emptyMessage?: string }) {
  return (
    <Card title="Resolution tasks" description="Internal follow-up tasks created by the backend after review.">
      {tasks.length === 0 ? (
        <div className="flex items-start gap-3 text-sm text-muted">
          <ClipboardCheck className="mt-0.5 size-5 shrink-0" aria-hidden="true" />
          <p>{emptyMessage ?? "No resolution task has been created for this analysis."}</p>
        </div>
      ) : (
        <ul className="divide-y divide-line">
          {tasks.map((t) => (
            <li key={t.id} className="py-3 first:pt-0 last:pb-0" data-testid="task-item">
              <div className="flex flex-wrap items-center gap-2">
                <p className="text-sm font-medium">{t.title}</p>
                <StatusBadge kind="task" status={t.status} />
                <StatusBadge kind="priority" status={t.priority} />
              </div>
              <p className="mt-0.5 text-xs text-muted">{labelOrFallback(TASK_TYPE_LABELS, t.task_type)} · Assigned to {t.assigned_to ?? "no one yet"} · Created {formatTimestamp(t.created_at)} IST</p>
              {t.description && <p className="mt-1 text-sm text-muted">{t.description}</p>}
              <Link to="/tasks" className="mt-1 inline-block text-xs font-medium text-brand hover:underline">View in Resolution Tasks</Link>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

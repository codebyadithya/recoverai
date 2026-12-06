import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { ApiErrorState } from "../../components/ui/ApiErrorState";
import { LoadingState } from "../../components/ui/LoadingState";
import { useApiQuery } from "../../hooks/useApiQuery";
import { getInvoiceTimeline } from "../../lib/api";
import { toApiError } from "../../lib/api-error";
import type { ApiError } from "../../lib/api-error";
import { formatTimestamp } from "../../lib/formatters";
import { humanizeEnum } from "../../lib/utils";
import type { InvoiceTimelineEvent } from "../../types/invoice";
import { CATEGORY, EVENT_LABELS, categoryOf, eventLinks } from "./eventMeta";

const SENSITIVE_KEY = /mail|phone|contact|token|secret|key|password|authorization/i;

/** Only primitive, non-sensitive metadata values are displayed; ids are shown as links instead. */
function visibleMetadata(meta: Record<string, unknown> | null | undefined): Array<[string, string]> {
  if (!meta) return [];
  return Object.entries(meta)
    .filter(([k, v]) => !SENSITIVE_KEY.test(k) && !/_id$/.test(k) && (typeof v === "string" || typeof v === "number" || typeof v === "boolean"))
    .map(([k, v]) => [humanizeEnum(k), typeof v === "string" && /^[A-Z][A-Z0-9_]+$/.test(v) ? humanizeEnum(v) : String(v)]);
}

interface Props {
  invoiceId: string;
  title?: string;
  description?: string;
  emptyText?: string;
  errorTitle?: string;
  /** Show only some event types (e.g. analysis/review/task). The footer then says so, so it never implies a complete record. */
  filter?: (eventType: string) => boolean;
  pageSize?: number;
  footer?: React.ReactNode;
}

export function ActivityTimeline({
  invoiceId,
  title = "Activity timeline",
  description = "Events recorded for this invoice.",
  emptyText = "No activity has been recorded for this invoice yet.",
  errorTitle = "Couldn't load the timeline",
  filter,
  pageSize = 25,
  footer,
}: Props) {
  const first = useApiQuery((signal) => getInvoiceTimeline(invoiceId, { limit: pageSize, offset: 0 }, { signal }), [invoiceId, pageSize]);
  const [more, setMore] = useState<InvoiceTimelineEvent[]>([]);
  const [loadingMore, setLoadingMore] = useState(false);
  const [moreError, setMoreError] = useState<ApiError | null>(null);
  useEffect(() => { setMore([]); setMoreError(null); }, [invoiceId, pageSize]);

  const loadMore = async (offset: number) => {
    if (loadingMore) return;
    setLoadingMore(true);
    setMoreError(null);
    try {
      const page = await getInvoiceTimeline(invoiceId, { limit: pageSize, offset });
      setMore((m) => [...m, ...page.items]);
    } catch (e) {
      setMoreError(toApiError(e));
    } finally {
      setLoadingMore(false);
    }
  };

  return (
    <Card title={title} description={description}>
      {first.state.status === "loading" && <LoadingState variant="inline" label="Loading timeline…" />}
      {first.state.status === "error" && <ApiErrorState error={first.state.error} title={errorTitle} onRetry={first.retry} />}
      {first.state.status === "success" && (() => {
        const loaded = [...first.state.data.items, ...more];
        const total = first.state.data.total;
        // Newest first by timestamp, whatever order the pages arrived in.
        const events = loaded.filter((e) => !filter || filter(e.event_type)).sort((a, b) => b.created_at.localeCompare(a.created_at));
        const hasMore = loaded.length < total;
        return (
          <>
            {events.length === 0 ? (
              <p className="text-sm text-muted">{emptyText}</p>
            ) : (
              <ol className="space-y-5 border-l border-line pl-5">
                {events.map((ev) => {
                  const cat = CATEGORY[categoryOf(ev.event_type)];
                  const meta = visibleMetadata(ev.metadata);
                  const links = eventLinks(ev.metadata);
                  return (
                    <li key={ev.id} className="relative min-w-0">
                      <span className="absolute -left-[25px] top-1.5 size-2 rounded-full bg-brand" aria-hidden="true" />
                      <div className="flex flex-wrap items-center gap-2">
                        <p className="wrap-anywhere text-sm font-medium">{EVENT_LABELS[ev.event_type] ?? ev.title}</p>
                        <Badge variant={cat.variant}><cat.icon className="size-3" aria-hidden="true" />{cat.label}</Badge>
                      </div>
                      {ev.description && <p className="wrap-anywhere mt-0.5 text-sm text-muted">{ev.description}</p>}
                      <time dateTime={ev.created_at} className="mt-0.5 block text-xs text-muted">{formatTimestamp(ev.created_at)} IST</time>
                      {meta.length > 0 && (
                        <dl className="mt-1 flex flex-wrap gap-x-4 gap-y-0.5 text-xs text-muted">
                          {meta.map(([k, v]) => <div key={k} className="flex gap-1"><dt>{k}:</dt><dd className="break-words text-ink">{v}</dd></div>)}
                        </dl>
                      )}
                      {links.length > 0 && (
                        <p className="mt-1 flex flex-wrap gap-3 text-xs font-medium">
                          {links.map((l) => <Link key={l.to + l.label} to={l.to} className="text-brand hover:underline">{l.label}</Link>)}
                        </p>
                      )}
                    </li>
                  );
                })}
              </ol>
            )}
            {total > 0 && (
              <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-line pt-3 text-xs text-muted">
                <p>
                  {filter
                    ? `Showing ${events.length} matching ${events.length === 1 ? "event" : "events"} from the ${hasMore ? "latest " : ""}${loaded.length} of ${total} recorded.`
                    : `Showing ${loaded.length} of ${total} ${total === 1 ? "event" : "events"}.`}
                </p>
                {hasMore && <Button variant="outline" size="sm" loading={loadingMore} onClick={() => void loadMore(loaded.length)}>Load older events</Button>}
              </div>
            )}
            {moreError && <div className="mt-3"><ApiErrorState error={moreError} title="Couldn't load older events" onRetry={() => void loadMore(first.state.status === "success" ? first.state.data.items.length + more.length : 0)} /></div>}
            {footer && <div className="mt-3 text-sm">{footer}</div>}
          </>
        );
      })()}
    </Card>
  );
}

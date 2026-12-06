import { useEffect, useState } from "react";
import { useApiQuery } from "../../hooks/useApiQuery";
import { getInvoiceTimeline, getInvoices } from "../../lib/api";
import type { Invoice, InvoiceTimelineEvent } from "../../types/invoice";

export interface TimelineInfo { events: (InvoiceTimelineEvent & { invoice: Invoice })[]; lastFollowUp: Record<string, string | null>; failed: boolean }

const FOLLOW_UP = /^(VOICE_SESSION|OUTBOUND_CALL|FOLLOW_UP|REMINDER)/;

/** Oldest overdue invoices first (real API), plus their real timelines for follow-up and activity. */
export function useRecoveryQueue(limit = 6, refreshKey = 0) {
  const { state, retry } = useApiQuery((signal) => getInvoices({ overdue_only: true, sort_by: "due_date", sort_order: "asc", limit }, signal), [limit, refreshKey]);
  const [timelines, setTimelines] = useState<TimelineInfo | null>(null);
  const items = state.status === "success" ? state.data.items : null;

  useEffect(() => {
    if (!items) { setTimelines(null); return; }
    const ctrl = new AbortController();
    let failed = false;
    Promise.all(items.map((inv) => getInvoiceTimeline(inv.id, { limit: 20 }, { signal: ctrl.signal }).then((r) => r.items.map((e) => ({ ...e, invoice: inv }))).catch(() => { failed = true; return []; })))
      .then((lists) => {
        if (ctrl.signal.aborted) return;
        const events = lists.flat().sort((a, b) => b.created_at.localeCompare(a.created_at));
        const lastFollowUp: Record<string, string | null> = {};
        for (const inv of items) lastFollowUp[inv.id] = events.find((e) => e.invoice.id === inv.id && FOLLOW_UP.test(e.event_type))?.created_at ?? null;
        setTimelines({ events, lastFollowUp, failed });
      });
    return () => ctrl.abort();
  }, [items]);

  return { state, retry, timelines };
}

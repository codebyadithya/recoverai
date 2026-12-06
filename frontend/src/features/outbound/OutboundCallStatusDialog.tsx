import { useEffect, useId, useRef, useState } from "react";
import { PhoneOutgoing } from "lucide-react";
import { Button } from "../../components/ui/Button";
import { useDialogFocus } from "../../hooks/useDialogFocus";
import { formatTimestamp } from "../../lib/formatters";
import { languageLabel } from "../voice/languages";
import { getOutboundCall } from "./outboundCallsApi";
import type { OutboundCall } from "./outboundCallTypes";
import { OutboundStatusBadge, OutboundStatusNotice } from "./OutboundStatusBadge";
import { isOutboundStatus } from "./outboundStatus";

const TERMINAL = new Set(["COMPLETED", "FAILED", "EXPIRED"]);

/**
 * Shows the dispatch result and then polls the persisted call. States are shown as the backend reports them:
 * ACCEPTED / ROOM_ACTIVE never mean the customer answered.
 */
export function OutboundCallStatusDialog({ initial, onClose, pollMs = 3000, maxPolls = 100, onUpdate }: { initial: OutboundCall; onClose: () => void; pollMs?: number; maxPolls?: number; onUpdate?: () => void }) {
  const titleId = useId();
  const ref = useRef<HTMLDivElement>(null);
  const [call, setCall] = useState<OutboundCall>(initial);
  const [pollError, setPollError] = useState(false);
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  const updateRef = useRef(onUpdate);
  updateRef.current = onUpdate;
  useDialogFocus(true, ref);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && closeRef.current();
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => {
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let n = 0;
    const ctrl = new AbortController();
    const tick = async () => {
      if (stopped || n >= maxPolls) return;
      n += 1;
      try {
        const next = await getOutboundCall(initial.outbound_call_id, ctrl.signal);
        if (stopped) return;
        setPollError(false);
        setCall((prev) => { if (prev.state !== next.state) updateRef.current?.(); return next; });
        if (TERMINAL.has(next.state)) return;
      } catch {
        if (stopped) return;
        setPollError(true);
      }
      timer = setTimeout(tick, pollMs);
    };
    timer = setTimeout(tick, pollMs);
    return () => { stopped = true; ctrl.abort(); if (timer) clearTimeout(timer); };
  }, [initial.outbound_call_id, pollMs, maxPolls]);

  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-ink/40 p-0 sm:items-center sm:p-4">
      <div ref={ref} role="dialog" aria-modal="true" aria-labelledby={titleId} className="flex max-h-[92dvh] w-full max-w-xl flex-col rounded-t-lg border border-line bg-card shadow-pop sm:rounded-lg">
        <div className="overflow-y-auto p-5 sm:p-6">
          <div className="flex items-start gap-3">
            <span className="mt-0.5 flex size-9 shrink-0 items-center justify-center rounded-md bg-brand-soft text-brand"><PhoneOutgoing className="size-5" aria-hidden="true" /></span>
            <div className="min-w-0"><h2 id={titleId}>Outbound call status</h2><p className="mt-1 text-sm text-muted">Live status as reported by the backend.</p></div>
          </div>
          <div className="mt-4">{isOutboundStatus(call.state) ? <OutboundStatusNotice status={call.state} /> : <OutboundStatusBadge status={call.state} />}</div>
          <dl className="mt-4 divide-y divide-line text-sm">
            <div className="grid grid-cols-[9rem_1fr] py-1.5"><dt className="text-muted">Destination</dt><dd className="tabular-nums">{call.destination_masked}</dd></div>
            <div className="grid grid-cols-[9rem_1fr] py-1.5"><dt className="text-muted">Language</dt><dd>{languageLabel(call.language_code)}</dd></div>
            {call.dispatched_at && <div className="grid grid-cols-[9rem_1fr] py-1.5"><dt className="text-muted">Dispatched</dt><dd>{formatTimestamp(call.dispatched_at)}</dd></div>}
            {call.completed_at && <div className="grid grid-cols-[9rem_1fr] py-1.5"><dt className="text-muted">Completed</dt><dd>{formatTimestamp(call.completed_at)}</dd></div>}
            {call.failure_message && <div className="grid grid-cols-[9rem_1fr] py-1.5"><dt className="text-muted">Reason</dt><dd>{call.failure_message}</dd></div>}
          </dl>
          <p className="mt-3 text-xs text-muted">Answer by the customer is not confirmed by this status.</p>
          {pollError && <p role="status" className="mt-2 text-xs text-muted">Couldn't refresh the status just now; retrying.</p>}
          <div className="mt-3 flex flex-wrap gap-4 text-sm">
            <a href="#outbound-calls" onClick={onClose} className="font-medium text-brand hover:underline">View call history</a>
            {call.state === "COMPLETED" && call.voice_session_id && <a href={`/calls/${encodeURIComponent(call.voice_session_id)}`} className="font-medium text-brand hover:underline">View saved transcript</a>}
          </div>
        </div>
        <div className="flex justify-end border-t border-line px-5 py-3.5 sm:px-6"><Button variant="outline" onClick={onClose}>Close</Button></div>
      </div>
    </div>
  );
}

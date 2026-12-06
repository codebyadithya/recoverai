import { AlertTriangle, CheckCircle2, CircleDashed, Clock, PhoneCall, PhoneOff, Send, XCircle } from "lucide-react";
import type { ReactNode } from "react";
import { Badge } from "../../components/ui/Badge";
import { OUTBOUND_STATUS_META, isOutboundStatus } from "./outboundStatus";
import type { OutboundCallStatus } from "./outboundStatus";

const ICONS: Record<OutboundCallStatus, ReactNode> = {
  CREATED: <CircleDashed className="size-3.5" aria-hidden="true" />,
  DISPATCHING: <Send className="size-3.5" aria-hidden="true" />,
  ACCEPTED: <CheckCircle2 className="size-3.5" aria-hidden="true" />,
  ROOM_ACTIVE: <PhoneCall className="size-3.5" aria-hidden="true" />,
  COMPLETED: <PhoneOff className="size-3.5" aria-hidden="true" />,
  FAILED: <XCircle className="size-3.5" aria-hidden="true" />,
  OUTCOME_UNKNOWN: <AlertTriangle className="size-3.5" aria-hidden="true" />,
  EXPIRED: <Clock className="size-3.5" aria-hidden="true" />,
};

/** Unrecognised statuses are shown verbatim as neutral rather than guessed at. */
export function OutboundStatusBadge({ status }: { status: string }) {
  if (!isOutboundStatus(status)) return <Badge>{status}</Badge>;
  const meta = OUTBOUND_STATUS_META[status];
  return <Badge variant={meta.variant} title={meta.note}><span className="sr-only">Call status: </span>{ICONS[status]}{meta.label}</Badge>;
}

/** Full explanation for a status, for detail views. OUTCOME_UNKNOWN is always a warning, never a failure. */
export function OutboundStatusNotice({ status, recordHref }: { status: OutboundCallStatus; recordHref?: string }) {
  const meta = OUTBOUND_STATUS_META[status];
  const tone = status === "OUTCOME_UNKNOWN" ? "border-warning/25 bg-warning-soft" : status === "FAILED" ? "border-danger/20 bg-danger-soft" : "border-line bg-page/60";
  return (
    <div role={status === "OUTCOME_UNKNOWN" || status === "FAILED" ? "alert" : "status"} className={`rounded-md border px-3 py-2.5 text-sm ${tone}`}>
      <div className="flex flex-wrap items-center gap-2"><OutboundStatusBadge status={status} /></div>
      <p className="mt-1.5 text-ink">{meta.note}</p>
      {status === "OUTCOME_UNKNOWN" && recordHref && <a href={recordHref} className="mt-1 inline-block text-sm font-medium text-brand hover:underline">Inspect the existing call record</a>}
    </div>
  );
}

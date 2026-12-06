import { useEffect, useId, useRef, useState } from "react";
import { AlertTriangle, Info, PhoneCall, PhoneOutgoing, ShieldAlert } from "lucide-react";
import { Button } from "../../components/ui/Button";
import { StatusBadge } from "../../components/ui/StatusBadge";
import { useDialogFocus } from "../../hooks/useDialogFocus";
import { formatDate, formatPaise } from "../../lib/formatters";
import type { Invoice } from "../../types/invoice";
import { DESTINATION_PROBLEM, assessDestination } from "./destination";

/**
 * What the backend will eventually tell us about outbound calling. Until a capability endpoint exists the page
 * passes `unavailable`; nothing here is guessed, so caller ID and recording status are never shown as facts.
 */
export type OutboundReadiness =
  | { state: "unavailable"; reason: string }
  | { state: "ready"; callerId: string; recordingDisclosure: "enabled" | "disabled" | "unknown" };

export const READINESS_NOT_CONNECTED: OutboundReadiness = {
  state: "unavailable",
  reason: "Calling from the browser isn't enabled. Dispatch needs a server-side operator token that the browser never holds, and the backend doesn't report outbound readiness or caller ID yet.",
};

interface Props {
  invoice: Invoice;
  readiness: OutboundReadiness;
  /** Omit until a secure dispatch path exists: the final button then stays disabled. */
  onConfirm?: () => void;
  submitting?: boolean;
  onClose: () => void;
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="grid grid-cols-[7.5rem_1fr] gap-x-3 py-1.5 sm:grid-cols-[9rem_1fr]">
      <dt className="text-muted">{label}</dt>
      <dd className="min-w-0 wrap-anywhere">{children}</dd>
    </div>
  );
}

export function OutboundCallConfirmDialog({ invoice, readiness, onConfirm, submitting = false, onClose }: Props) {
  const titleId = useId();
  const descId = useId();
  const checkId = useId();
  const blockedId = useId();
  const ref = useRef<HTMLDivElement>(null);
  const [confirmed, setConfirmed] = useState(false);
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  const submittingRef = useRef(submitting);
  submittingRef.current = submitting;

  // Single-flight: one intentional click yields one onConfirm. Released when the parent's `submitting` goes true -> false.
  const fired = useRef(false);
  const wasSubmitting = useRef(false);
  useEffect(() => {
    if (wasSubmitting.current && !submitting) fired.current = false;
    wasSubmitting.current = submitting;
  }, [submitting]);

  useDialogFocus(true, ref);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && !submittingRef.current && closeRef.current();
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  const destination = assessDestination(invoice);
  const destOk = destination.state === "valid";
  const balance = invoice.balance_due_paise;
  const ready = readiness.state === "ready";
  const canPlace = destOk && ready && confirmed && !!onConfirm && !submitting;
  const blockedReason = !destOk ? DESTINATION_PROBLEM[destination.state].message : readiness.state === "unavailable" ? readiness.reason : !onConfirm ? "Phone dispatch isn't connected yet." : null;

  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-ink/40 p-0 sm:items-center sm:p-4">
      <div ref={ref} role="dialog" aria-modal="true" aria-labelledby={titleId} aria-describedby={descId} className="flex max-h-[92dvh] w-full max-w-xl flex-col rounded-t-lg border border-line bg-card shadow-pop sm:rounded-lg">
        <div className="overflow-y-auto p-5 sm:p-6">
          <div className="flex items-start gap-3">
            <span className="mt-0.5 flex size-9 shrink-0 items-center justify-center rounded-md bg-brand-soft text-brand"><PhoneOutgoing className="size-5" aria-hidden="true" /></span>
            <div className="min-w-0">
              <h2 id={titleId}>Confirm outbound call</h2>
              <p id={descId} className="mt-1 text-sm text-muted">RecoverAI is ready to initiate a real telephone call regarding this invoice.</p>
            </div>
          </div>

          {!destOk && (
            <div role="alert" className="mt-4 flex gap-2.5 rounded-md border border-danger/20 bg-danger-soft px-3 py-2.5 text-sm">
              <ShieldAlert className="mt-0.5 size-4 shrink-0 text-danger" aria-hidden="true" />
              <div><p className="font-medium text-danger">{DESTINATION_PROBLEM[destination.state].title}</p><p className="mt-0.5">{DESTINATION_PROBLEM[destination.state].message}</p></div>
            </div>
          )}

          <section aria-label="Invoice" className="mt-4">
            <h3 className="text-muted">Invoice</h3>
            <dl className="mt-1 divide-y divide-line text-sm">
              <Row label="Invoice number"><span className="font-medium">{invoice.invoice_number}</span></Row>
              <Row label="Customer">{invoice.customer_name}</Row>
              <Row label="Outstanding"><span className="font-medium tabular-nums">{balance === null || balance === undefined ? "—" : formatPaise(balance)}</span></Row>
              <Row label="Due date">{formatDate(invoice.due_date)}</Row>
              <Row label="Payment status"><StatusBadge kind="payment" status={invoice.payment_status} /></Row>
              <Row label="Workflow status"><StatusBadge kind="workflow" status={invoice.workflow_status} /></Row>
            </dl>
          </section>

          <section aria-label="Who will be called" className="mt-4 rounded-md border border-line bg-page/60 p-3">
            <dl className="divide-y divide-line text-sm">
              <Row label="Contact">{invoice.contact_name || "—"}</Row>
              <Row label="Calling (destination)">
                {destOk ? <span className="text-base font-semibold tabular-nums" aria-label={`Destination number ${destination.display}`}>{destination.display}</span> : <span className="text-muted">No dialable number</span>}
                <span className="block text-xs text-muted">From the invoice contact record</span>
              </Row>
              <Row label="Calling from (caller ID)">
                {readiness.state === "ready" ? <span className="font-medium tabular-nums">{readiness.callerId}</span> : <span className="text-muted">Not available</span>}
                <span className="block text-xs text-muted">{readiness.state === "ready" ? "Configured on the server" : "Shown once the backend reports it"}</span>
              </Row>
              <Row label="Recording notice">
                {readiness.state === "ready" ? (readiness.recordingDisclosure === "enabled" ? "A recording disclosure is enabled for outbound calls." : readiness.recordingDisclosure === "disabled" ? "No recording disclosure is configured." : "Recording disclosure status isn't reported.") : <span className="text-muted">Not available</span>}
              </Row>
            </dl>
          </section>

          {readiness.state === "unavailable" && (
            <p role="status" id={destOk ? blockedId : undefined} className="mt-3 flex gap-2.5 rounded-md border border-line bg-card px-3 py-2.5 text-sm">
              <Info className="mt-0.5 size-4 shrink-0 text-muted" aria-hidden="true" /><span>{readiness.reason}</span>
            </p>
          )}

          <div className="mt-4 flex items-start gap-3">
            <input id={checkId} type="checkbox" checked={confirmed} disabled={!destOk || submitting} onChange={(e) => setConfirmed(e.target.checked)} aria-describedby={blockedReason ? blockedId : undefined} className="mt-0.5 size-5 shrink-0 cursor-pointer accent-brand disabled:cursor-not-allowed" />
            <label htmlFor={checkId} className="text-sm">I have verified the destination number and authorize RecoverAI to initiate this call.</label>
          </div>
          {blockedReason && !canPlace && !(destOk && readiness.state === "unavailable") && <p id={blockedId} className="mt-2 flex gap-2 text-xs text-muted"><AlertTriangle className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" /><span>{blockedReason}</span></p>}
        </div>

        <div className="flex flex-col-reverse gap-2 border-t border-line px-5 py-3.5 sm:flex-row sm:justify-end sm:px-6">
          <Button variant="outline" onClick={onClose} disabled={submitting}>Cancel</Button>
          <Button icon={<PhoneCall className="size-4" aria-hidden="true" />} disabled={!canPlace} loading={submitting} onClick={() => { if (!canPlace || fired.current) return; fired.current = true; onConfirm!(); }}>Place Phone Call</Button>
        </div>
      </div>
    </div>
  );
}

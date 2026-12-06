import { Link, useParams } from "react-router-dom";
import { useState } from "react";
import { ArrowLeft, AudioLines } from "lucide-react";
import { Button } from "../../components/ui/Button";
import { CallCustomerAction } from "../outbound/CallCustomerAction";
import { InvoiceOutboundCalls } from "../outbound/InvoiceOutboundCalls";
import { VoiceReadinessDialog } from "../voice/VoiceReadinessDialog";
import { PageContainer } from "../../components/ui/PageContainer";
import { Badge } from "../../components/ui/Badge";
import { Card } from "../../components/ui/Card";
import { ErrorState } from "../../components/ui/ErrorState";
import { ApiErrorState } from "../../components/ui/ApiErrorState";
import { LoadingState } from "../../components/ui/LoadingState";
import { StatusBadge } from "../../components/ui/StatusBadge";
import { useApiQuery } from "../../hooks/useApiQuery";
import { getInvoice } from "../../lib/api";
import { formatDate } from "../../lib/formatters";
import type { Invoice } from "../../types/invoice";
import { InvoiceFinancialSummary } from "./InvoiceFinancialSummary";
import { InvoiceJourneyCard } from "./InvoiceJourneyCard";
import { InvoiceTimeline } from "./InvoiceTimeline";
import { SOURCE_LABELS } from "./invoiceQuery";

/** Guidance derived only from backend-supplied fields (payment_status, days_overdue). */
export function paymentGuidance(inv: Invoice): string | null {
  if (inv.payment_status === "PAID") return "Invoice fully paid.";
  if (inv.payment_status === "CANCELLED") return "This invoice has been cancelled.";
  if (inv.days_overdue === null || inv.days_overdue === undefined) return null;
  if (inv.days_overdue > 0) return "Payment is past its due date. Follow-up may be required.";
  return "Payment is not yet overdue.";
}

const WORKFLOW_NOTE: Record<string, string> = {
  NOT_STARTED: "No resolution has been started.",
  IN_PROGRESS: "Resolution is in progress.",
  ACTION_REQUIRED: "Your team needs to act.",
  AWAITING_CUSTOMER: "Waiting for the customer.",
  CLOSED: "Resolution is closed.",
};

const BLOCKER_NOTE: Record<string, string> = {
  PROMISE_TO_PAY: "A promise to pay is not a payment. The invoice stays unpaid until a payment is recorded.",
  CLAIMED_ALREADY_PAID: "The customer says they have paid. This is their claim only and is not verified. Finance must confirm it against the payment ledger.",
};

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="mt-0.5 text-sm">{children}</dd>
    </div>
  );
}

export function InvoiceDetailPage() {
  const { invoiceId = "" } = useParams();
  const { state, retry } = useApiQuery((signal) => getInvoice(invoiceId, { signal }), [invoiceId]);

  return (
    <PageContainer>
      <Link to="/invoices" className="inline-flex items-center gap-1.5 text-sm font-medium text-brand hover:underline">
        <ArrowLeft className="size-4" aria-hidden="true" /> Back to invoices
      </Link>

      {state.status === "loading" && <LoadingState label="Loading invoice…" />}
      {state.status === "error" &&
        (state.error.status === 404 ? (
          <ErrorState title="Invoice not found" message="This invoice doesn't exist or may have been removed." />
        ) : (
          <ApiErrorState error={state.error} title="Couldn't load this invoice" onRetry={retry} />
        ))}
      {state.status === "success" && <Loaded invoice={state.data} />}
    </PageContainer>
  );
}

function Loaded({ invoice: inv }: { invoice: Invoice }) {
  const guidance = paymentGuidance(inv);
  const [voiceOpen, setVoiceOpen] = useState(false);
  const [callsRefresh, setCallsRefresh] = useState(0);
  // UI pre-check only; the backend decides eligibility and may still refuse.
  const voiceBlocked =
    inv.payment_status === "CANCELLED" || inv.payment_status === "PAID" || (inv.balance_due_paise !== null && inv.balance_due_paise !== undefined && inv.balance_due_paise <= 0);
  const overdue = (inv.days_overdue ?? 0) > 0 && inv.payment_status !== "PAID" && inv.payment_status !== "CANCELLED";
  return (
    <>
      <div className="flex flex-wrap items-center gap-3">
        <h1>{inv.invoice_number}</h1>
        {inv.is_demo && <Badge variant="info" title="Synthetic demonstration record">DEMO</Badge>}
        <StatusBadge kind="payment" status={inv.payment_status} />
        <div className="ml-auto flex flex-wrap items-center gap-2">
          <CallCustomerAction invoice={inv} onCallPlaced={() => setCallsRefresh((n) => n + 1)} />
          <Button variant="outline" icon={<AudioLines className="size-4" aria-hidden="true" />} disabled={voiceBlocked} onClick={() => setVoiceOpen(true)} title={voiceBlocked ? "Voice sessions are available for invoices with an outstanding balance." : undefined}>
            Start AI Voice Session
          </Button>
        </div>
      </div>
      {voiceOpen && <VoiceReadinessDialog invoice={inv} onClose={() => setVoiceOpen(false)} />}
      <p className="-mt-3 text-sm text-muted">{inv.customer_name}</p>

      {guidance && (
        <p role="note" className={`rounded-lg border px-4 py-3 text-sm ${overdue ? "border-danger/20 bg-danger-soft" : "border-line bg-card"}`}>{guidance}</p>
      )}

      <section aria-label="Financial position" className="space-y-2">
        <p className="text-xs font-medium uppercase tracking-wide text-muted">Financial position · from the payment record</p>
        <InvoiceFinancialSummary invoice={inv} />
      </section>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Invoice information">
          <dl className="grid grid-cols-2 gap-4">
            <Field label="Invoice number">{inv.invoice_number}</Field>
            <Field label="Customer">{inv.customer_name}</Field>
            <Field label="Invoice date">{formatDate(inv.invoice_date)}</Field>
            <Field label="Due date">{formatDate(inv.due_date)}</Field>
            <Field label="Source">{SOURCE_LABELS[inv.source] ?? inv.source}</Field>
            <Field label="Record type">{inv.is_demo ? "Synthetic demo record" : "Customer record"}</Field>
          </dl>
        </Card>
        <Card title="Resolution workflow" description="Operational follow-up. This is separate from payment status.">
          <dl className="grid grid-cols-2 gap-4">
            <Field label="Workflow status"><StatusBadge kind="workflow" status={inv.workflow_status} /><span className="mt-1 block text-xs text-muted">{WORKFLOW_NOTE[inv.workflow_status] ?? ""}</span></Field>
            <Field label="Blocker">{inv.blocker_type ? <StatusBadge kind="blocker" status={inv.blocker_type} /> : "None recorded"}</Field>
            <Field label="Days overdue">{inv.days_overdue && inv.days_overdue > 0 ? inv.days_overdue : "—"}</Field>
            <Field label="Contact">{inv.contact_name ?? "—"}</Field>
            <Field label="Contact email">{inv.contact_email ?? "—"}</Field>
            <Field label="Contact phone">{inv.contact_phone ?? "—"}</Field>
          </dl>
          {inv.blocker_type && BLOCKER_NOTE[inv.blocker_type] && <p className="mt-4 rounded-md border border-line bg-page/60 px-3 py-2 text-xs text-muted">{BLOCKER_NOTE[inv.blocker_type]}</p>}
        </Card>
      </div>

      <InvoiceOutboundCalls invoiceId={inv.id} refreshKey={callsRefresh} />

      <InvoiceJourneyCard invoiceId={inv.id} voiceBlocked={voiceBlocked} onStartVoice={() => setVoiceOpen(true)} />

      <InvoiceTimeline invoiceId={inv.id} />
    </>
  );
}

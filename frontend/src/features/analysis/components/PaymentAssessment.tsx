import { Badge } from "../../../components/ui/Badge";
import type { BadgeVariant } from "../../../components/ui/Badge";
import { Card } from "../../../components/ui/Card";
import { StatusBadge } from "../../../components/ui/StatusBadge";
import { formatDate } from "../../../lib/formatters";
import { humanizeEnum } from "../../../lib/utils";

const CUSTOMER: Record<string, { label: string; variant: BadgeVariant; note: string }> = {
  CUSTOMER_CLAIMS_PAID: { label: "Customer says payment was made", variant: "warning", note: "Customer reports that payment has been made. Finance verification is still required." },
  PROMISE_TO_PAY: { label: "Customer promises to pay", variant: "info", note: "A promise to pay is not a payment. The invoice stays unpaid until payment is recorded." },
  NOT_PAID: { label: "Customer confirms not yet paid", variant: "default", note: "The customer did not claim to have paid." },
  NOT_STATED: { label: "Payment not discussed", variant: "default", note: "The customer did not say anything about payment." },
  UNCLEAR: { label: "Unclear", variant: "default", note: "The conversation did not make the payment position clear." },
};

interface Props { recorded?: string | null; customerReported?: string | null; promisedDate?: string | null }

/** Two separate facts. Nothing here ever marks an invoice as paid. */
export function PaymentAssessment({ recorded, customerReported, promisedDate }: Props) {
  const c = customerReported ? CUSTOMER[customerReported] : undefined;
  return (
    <Card title="Payment position" description="What our records say, versus what the customer said.">
      <div className="grid gap-4 sm:grid-cols-2">
        <div className="rounded-md border border-line p-4" data-testid="recorded-status">
          <p className="text-xs font-medium uppercase tracking-wide text-muted">Recorded invoice status</p>
          <div className="mt-2">{recorded ? <StatusBadge kind="payment" status={recorded} /> : <span className="text-sm text-muted">Not provided</span>}</div>
          <p className="mt-2 text-xs text-muted">From the RecoverAI invoice record.</p>
        </div>
        <div className="rounded-md border border-dashed border-line p-4" data-testid="customer-status">
          <p className="text-xs font-medium uppercase tracking-wide text-muted">Customer-reported status</p>
          <div className="mt-2">
            {customerReported ? <Badge variant={c?.variant ?? "default"}>{c?.label ?? humanizeEnum(customerReported)}</Badge> : <span className="text-sm text-muted">Not provided</span>}
          </div>
          <p className="mt-2 text-xs text-muted">{c?.note ?? "Reported by the customer; not verified."}</p>
          {customerReported === "PROMISE_TO_PAY" && promisedDate && <p className="mt-1 text-sm">Promised date: <span className="font-medium">{formatDate(promisedDate)}</span></p>}
        </div>
      </div>
    </Card>
  );
}

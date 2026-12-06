import { useState } from "react";
import { PhoneOutgoing } from "lucide-react";
import { Button } from "../../components/ui/Button";
import type { Invoice } from "../../types/invoice";
import { OutboundCallConfirmDialog, READINESS_NOT_CONNECTED } from "./OutboundCallConfirmDialog";
import type { OutboundReadiness } from "./OutboundCallConfirmDialog";
import { LiveOutboundCall } from "./LiveOutboundCall";

export function isCallBlockedByInvoice(inv: Invoice): boolean {
  return inv.payment_status === "CANCELLED" || inv.payment_status === "PAID" || (inv.balance_due_paise !== null && inv.balance_due_paise !== undefined && inv.balance_due_paise <= 0);
}

/**
 * Opens the review dialog. Without props it is the live operator flow (readiness GET, then one authorised POST);
 * passing `readiness`/`onConfirm` keeps the presentational behaviour used by tests.
 */
export function CallCustomerAction({ invoice, readiness, onConfirm, onCallPlaced }: { invoice: Invoice; readiness?: OutboundReadiness; onConfirm?: () => void; onCallPlaced?: () => void }) {
  const legacy = readiness !== undefined || onConfirm !== undefined;
  const [open, setOpen] = useState(false);
  const blocked = isCallBlockedByInvoice(invoice);
  return (
    <>
      <Button icon={<PhoneOutgoing className="size-4" aria-hidden="true" />} disabled={blocked} onClick={() => setOpen(true)} aria-describedby="call-customer-help" title={blocked ? "Phone calls are available for invoices with an outstanding balance." : "Initiate an AI-powered telephone conversation about this invoice."}>
        Call Customer
      </Button>
      <span id="call-customer-help" className="sr-only">Opens a review of the number to be called. A real telephone call, separate from the browser voice session.</span>
      {open && legacy && <OutboundCallConfirmDialog invoice={invoice} readiness={readiness ?? READINESS_NOT_CONNECTED} onConfirm={onConfirm} onClose={() => setOpen(false)} />}
      {open && !legacy && <LiveOutboundCall invoice={invoice} onPlaced={onCallPlaced} onClose={() => setOpen(false)} />}
    </>
  );
}

import { StatusBadge } from "../../components/ui/StatusBadge";
import { formatPaise } from "../../lib/formatters";
import type { Invoice } from "../../types/invoice";

const money = (v: number | null | undefined) => (v === null || v === undefined ? "—" : formatPaise(v, { withPaise: true }));

export function InvoiceFinancialSummary({ invoice }: { invoice: Invoice }) {
  return (
    <div className="grid gap-4 sm:grid-cols-3">
      <div className="rounded-lg border border-line p-4">
        <p className="text-sm text-muted">Invoice amount</p>
        <p className="mt-1 text-xl font-semibold tabular-nums">{money(invoice.amount_paise)}</p>
      </div>
      <div className="rounded-lg border border-line p-4">
        <p className="text-sm text-muted">Amount paid</p>
        <p className="mt-1 text-xl font-semibold tabular-nums text-success">{money(invoice.paid_amount_paise)}</p>
      </div>
      <div className="rounded-lg border-2 border-brand/30 bg-brand-soft/40 p-4">
        <p className="text-sm text-muted">Outstanding balance</p>
        <p className="mt-1 text-2xl font-semibold tabular-nums">{money(invoice.balance_due_paise)}</p>
        <div className="mt-2"><StatusBadge kind="payment" status={invoice.payment_status} /></div>
      </div>
    </div>
  );
}

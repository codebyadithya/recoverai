import { Link } from "react-router-dom";
import { Eye } from "lucide-react";
import { Badge } from "../../components/ui/Badge";
import { StatusBadge } from "../../components/ui/StatusBadge";
import { formatDate, formatPaise } from "../../lib/formatters";
import type { Invoice } from "../../types/invoice";

const money = (v: number | null | undefined) => (v === null || v === undefined ? "—" : formatPaise(v));

export function InvoiceTable({ invoices }: { invoices: Invoice[] }) {
  const th = "px-2.5 py-2.5 text-left text-xs font-medium uppercase tracking-wide text-muted";
  const thR = `${th} text-right`;
  return (
    <div className="relative overflow-x-auto">
      <table className="w-full min-w-[1000px] border-collapse text-sm">
        <caption className="sr-only">Invoices</caption>
        <thead className="border-b border-line bg-page/60">
          <tr>
            <th scope="col" className={th}>Invoice</th>
            <th scope="col" className={th}>Customer</th>
            <th scope="col" className={th}>Invoice date</th>
            <th scope="col" className={th}>Due date</th>
            <th scope="col" className={thR}>Amount</th>
            <th scope="col" className={thR}>Paid</th>
            <th scope="col" className={thR}>Outstanding</th>
            <th scope="col" className={thR}>Days overdue</th>
            <th scope="col" className={th}>Payment</th>
            <th scope="col" className={th}>Workflow</th>
            <th scope="col" className={th}><span className="sr-only">Actions</span></th>
          </tr>
        </thead>
        <tbody className="divide-y divide-line">
          {invoices.map((inv) => (
            <tr key={inv.id} className="hover:bg-page/60 focus-within:bg-page/60">
              <td className="px-2.5 py-3 font-medium">
                <Link to={`/invoices/${encodeURIComponent(inv.id)}`} className="text-brand hover:underline">{inv.invoice_number}</Link>
                {inv.is_demo && <div className="mt-1"><Badge variant="info" title="Synthetic demonstration record">DEMO</Badge></div>}
              </td>
              <td className="max-w-[170px] truncate px-2.5 py-3" title={inv.customer_name}>{inv.customer_name}</td>
              <td className="whitespace-nowrap px-2.5 py-3 text-muted">{formatDate(inv.invoice_date)}</td>
              <td className="whitespace-nowrap px-2.5 py-3">{formatDate(inv.due_date)}</td>
              <td className="whitespace-nowrap px-2.5 py-3 text-right tabular-nums">{formatPaise(inv.amount_paise)}</td>
              <td className="whitespace-nowrap px-2.5 py-3 text-right tabular-nums">{money(inv.paid_amount_paise)}</td>
              <td className="whitespace-nowrap px-2.5 py-3 text-right font-semibold tabular-nums">{money(inv.balance_due_paise)}</td>
              <td className="whitespace-nowrap px-2.5 py-3 text-right tabular-nums">
                {inv.days_overdue && inv.days_overdue > 0 ? <span className="font-medium text-danger">{inv.days_overdue}</span> : <span className="text-muted">—</span>}
              </td>
              <td className="px-2.5 py-3"><StatusBadge kind="payment" status={inv.payment_status} /></td>
              <td className="px-2.5 py-3"><StatusBadge kind="workflow" status={inv.workflow_status} /></td>
              <td className="px-2.5 py-3 text-right">
                <Link to={`/invoices/${encodeURIComponent(inv.id)}`} aria-label={`View invoice ${inv.invoice_number}`} className="inline-flex h-8 items-center gap-1.5 rounded-md px-2 text-xs font-medium text-muted hover:bg-page hover:text-ink">
                  <Eye className="size-3.5" aria-hidden="true" /> View
                </Link>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

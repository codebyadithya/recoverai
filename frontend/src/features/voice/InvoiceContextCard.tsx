import { Link } from "react-router-dom";
import { Card } from "../../components/ui/Card";
import { StatusBadge } from "../../components/ui/StatusBadge";
import { formatDate, formatPaise } from "../../lib/formatters";
import type { Invoice } from "../../types/invoice";

export function InvoiceContextCard({ invoice }: { invoice: Invoice }) {
  const rows: Array<[string, React.ReactNode]> = [
    ["Customer", invoice.customer_name],
    ["Invoice amount", formatPaise(invoice.amount_paise)],
    ["Outstanding", invoice.balance_due_paise === null || invoice.balance_due_paise === undefined ? "—" : <strong>{formatPaise(invoice.balance_due_paise)}</strong>],
    ["Due date", formatDate(invoice.due_date)],
    ["Payment", <StatusBadge key="p" kind="payment" status={invoice.payment_status} />],
  ];
  return (
    <Card title={invoice.invoice_number} description="Invoice under discussion" action={<Link to={`/invoices/${encodeURIComponent(invoice.id)}`} className="text-sm font-medium text-brand hover:underline">View invoice</Link>}>
      <dl className="space-y-2.5 text-sm">
        {rows.map(([k, v]) => (
          <div key={k} className="flex items-center justify-between gap-4">
            <dt className="text-muted">{k}</dt>
            <dd className="wrap-anywhere min-w-0 text-right tabular-nums">{v}</dd>
          </div>
        ))}
      </dl>
    </Card>
  );
}

import { Card } from "../../components/ui/Card";
import { formatPaise } from "../../lib/formatters";
import type { DashboardSummary } from "../../types/dashboard";
import { MetricCard } from "./MetricCard";

const count = (n: number) => new Intl.NumberFormat("en-IN").format(n);

export function DashboardMetrics({ summary }: { summary: DashboardSummary }) {
  return (
    <div className="space-y-6">
      <section aria-label="Key metrics" className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <MetricCard label="Total Outstanding" value={formatPaise(summary.total_outstanding_amount_paise)} description="Total unpaid amount remaining across active invoices." to="/invoices" />
        <MetricCard label="Overdue Amount" tone="danger" value={formatPaise(summary.total_overdue_amount_paise)} description="Outstanding amount on invoices whose due dates have passed." to="/invoices?overdue_only=true" />
        <MetricCard label="Overdue Invoices" tone="danger" value={count(summary.overdue_invoice_count)} description="Number of overdue invoices with an outstanding balance." to="/invoices?overdue_only=true" />
        <MetricCard label="Open Resolution Tasks" value={count(summary.open_task_count)} description="Tasks requiring finance-team action." to="/tasks" />
      </section>

      <section aria-label="Financial totals" className="grid gap-4 sm:grid-cols-3">
        <MetricCard size="sm" label="Total invoiced" value={formatPaise(summary.total_invoiced_amount_paise)} description="Sum of invoice amounts." />
        <MetricCard size="sm" label="Total paid" tone="success" value={formatPaise(summary.total_paid_amount_paise)} description="Payments recorded against invoices." />
        <MetricCard size="sm" label="Total outstanding" value={formatPaise(summary.total_outstanding_amount_paise)} description="Invoiced amount not yet paid." />
      </section>

      <Card title="Invoice status" description="Counts as reported by the backend.">
        <dl className="grid grid-cols-2 gap-4 sm:grid-cols-3 xl:grid-cols-6">
          {[
            ["Total invoices", summary.total_invoice_count],
            ["Unpaid", summary.unpaid_invoice_count],
            ["Partially paid", summary.partially_paid_invoice_count],
            ["Paid", summary.paid_invoice_count],
            ["Due soon", summary.due_soon_invoice_count],
            ["Unresolved blockers", summary.unresolved_blocker_count],
          ].map(([label, n]) => (
            <div key={label as string}>
              <dt className="text-xs text-muted">{label}</dt>
              <dd className="mt-0.5 text-lg font-semibold tabular-nums">{count(n as number)}</dd>
            </div>
          ))}
        </dl>
      </Card>
    </div>
  );
}

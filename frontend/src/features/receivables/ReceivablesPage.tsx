import { Link } from "react-router-dom";
import { ArrowRight } from "lucide-react";
import { PageContainer } from "../../components/ui/PageContainer";
import { PageHeader } from "../../components/layout/PageHeader";
import { Card } from "../../components/ui/Card";
import { ApiErrorState } from "../../components/ui/ApiErrorState";
import { SkeletonTable } from "../../components/ui/Skeleton";
import { AgeingBars, Donut, SERIES } from "../../components/charts/Charts";
import { useApiQuery } from "../../hooks/useApiQuery";
import { getDashboardSummary, getInvoices } from "../../lib/api";
import { formatPaise } from "../../lib/formatters";
import { MetricCard } from "../dashboard/MetricCard";
import { ageingRows, daysOverdue, outstanding, recoveryRate } from "./recovery";

/** Customer exposure, computed from the first page of open invoices returned by the real API. */
export function ReceivablesPage() {
  const summary = useApiQuery((signal) => getDashboardSummary({ signal }));
  const open = useApiQuery((signal) => getInvoices({ sort_by: "due_date", sort_order: "asc", limit: 100 }, signal));
  const customers = open.state.status === "success" ? Object.values(open.state.data.items.filter((i) => i.payment_status !== "PAID" && i.payment_status !== "CANCELLED").reduce<Record<string, { name: string; count: number; outstanding: number; overdue: number; maxDays: number }>>((acc, inv) => {
    const c = (acc[inv.customer_name] ??= { name: inv.customer_name, count: 0, outstanding: 0, overdue: 0, maxDays: 0 });
    c.count += 1; c.outstanding += outstanding(inv); if (daysOverdue(inv) > 0) c.overdue += outstanding(inv); c.maxDays = Math.max(c.maxDays, daysOverdue(inv));
    return acc;
  }, {})).sort((a, b) => b.outstanding - a.outstanding) : [];

  return (
    <PageContainer>
      <PageHeader title="Receivables" description="Outstanding balances and customer exposure across your connected sources, without a second ledger." />
      {summary.state.status === "loading" && <SkeletonTable rows={3} columns={4} />}
      {summary.state.status === "error" && <ApiErrorState error={summary.state.error} title="Couldn't load receivables" onRetry={summary.retry} />}
      {summary.state.status === "success" && (() => {
        const s = summary.state.data;
        const rate = recoveryRate(s);
        return (
          <>
            <section aria-label="Receivables totals" className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
              <MetricCard label="Outstanding" value={formatPaise(s.total_outstanding_amount_paise)} to="/invoices" />
              <MetricCard label="Overdue" tone="warning" value={formatPaise(s.total_overdue_amount_paise)} to="/monitoring" />
              <MetricCard label="Collected to date" tone="success" value={formatPaise(s.total_paid_amount_paise)} />
              <MetricCard label="Recovery rate" value={rate === null ? "—" : `${rate}%`} description="Collected ÷ invoiced" />
            </section>
            <div className="grid gap-6 lg:grid-cols-3">
              <Card className="lg:col-span-2" title="Ageing" description="Live from the backend."><AgeingBars rows={ageingRows(s)} /></Card>
              <Card title="Composition">
                <Donut label="Outstanding split into current and overdue" centerLabel="Outstanding" centerValue={formatPaise(s.total_outstanding_amount_paise)} slices={[
                  { key: "current", label: "Current", valuePaise: Math.max(0, s.total_outstanding_amount_paise - s.total_overdue_amount_paise), color: SERIES.outstanding.color },
                  { key: "overdue", label: "Overdue", valuePaise: s.total_overdue_amount_paise, color: SERIES.overdue.color },
                ]} />
              </Card>
            </div>
          </>
        );
      })()}
      <Card title="Customer exposure" description="Open balances grouped by customer (first 100 invoices by due date)." action={<Link to="/invoices" className="inline-flex items-center gap-1 text-xs font-medium text-brand hover:underline">Invoices <ArrowRight className="size-3.5" aria-hidden="true" /></Link>}>
        {open.state.status === "loading" && <SkeletonTable rows={4} columns={5} />}
        {open.state.status === "error" && <ApiErrorState error={open.state.error} title="Couldn't load invoices" onRetry={open.retry} />}
        {open.state.status === "success" && (customers.length === 0 ? <p className="text-sm text-muted">No open balances.</p> : (
          <div className="-mx-5 -mb-5 overflow-x-auto">
            <table className="w-full min-w-[640px] text-left text-sm">
              <thead className="bg-page/70 text-xs text-muted"><tr>{["Customer", "Open invoices", "Outstanding", "Overdue", "Oldest overdue"].map((h) => <th key={h} scope="col" className="px-5 py-2.5 font-medium">{h}</th>)}</tr></thead>
              <tbody className="divide-y divide-line">
                {customers.map((c) => (
                  <tr key={c.name}><td className="px-5 py-3 font-medium"><Link to={`/invoices?search=${encodeURIComponent(c.name)}`} className="hover:text-brand hover:underline">{c.name}</Link></td><td className="px-5 py-3 tabular-nums">{c.count}</td><td className="px-5 py-3 font-semibold tabular-nums">{formatPaise(c.outstanding)}</td><td className="px-5 py-3 tabular-nums text-warning">{c.overdue ? formatPaise(c.overdue) : "—"}</td><td className="px-5 py-3 tabular-nums">{c.maxDays ? `${c.maxDays} days` : "—"}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        ))}
      </Card>
    </PageContainer>
  );
}

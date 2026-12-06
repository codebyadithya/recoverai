import { Link } from "react-router-dom";
import { AlertTriangle, ArrowRight, BadgeIndianRupee, CircleCheck, Layers, Percent, Plug, RotateCw, Wallet } from "lucide-react";
import { PageContainer } from "../../components/ui/PageContainer";
import { PageHeader } from "../../components/layout/PageHeader";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { ApiErrorState } from "../../components/ui/ApiErrorState";
import { DemoModeLabel } from "../../components/ui/DemoModeLabel";
import { AgeingBars, Donut, Legend, SERIES, TrendChart } from "../../components/charts/Charts";
import { useApiQuery } from "../../hooks/useApiQuery";
import { getDashboardSummary } from "../../lib/api";
import { formatDate, formatPaise } from "../../lib/formatters";
import { DEMO_COLLECTED_THIS_MONTH_PAISE, DEMO_TREND } from "../demo/demoData";
import { ageingRows, recoveryRate } from "../receivables/recovery";
import { DashboardSummarySkeleton } from "./DashboardSummarySkeleton";
import { MetricCard } from "./MetricCard";
import { PriorityRecoveryQueue } from "./PriorityRecoveryQueue";
import { IntegrationHealth } from "./IntegrationHealth";
import type { DashboardSummary } from "../../types/dashboard";

const count = (n: number) => new Intl.NumberFormat("en-IN").format(n);

function StackStrip() {
  return (
    <section aria-label="How RecoverAI fits" className="flex flex-col gap-3 rounded-[var(--radius-card)] border border-line bg-gradient-to-r from-sidebar to-[#123063] px-5 py-4 text-white shadow-card md:flex-row md:items-center md:justify-between">
      <div className="min-w-0">
        <p className="text-[15px] font-semibold">RecoverAI works with your existing finance stack.</p>
        <p className="mt-0.5 text-sm text-white/70">Keep your accounting software. Automate the work of recovering outstanding payments.</p>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {["No duplicate invoice entry", "No second ledger", "Approval-first workflows"].map((t) => <span key={t} className="rounded-full bg-white/10 px-2.5 py-1 text-xs font-medium text-white/85">{t}</span>)}
        <Link to="/integrations" className="inline-flex items-center gap-1.5 rounded-[10px] bg-white px-3 py-1.5 text-xs font-semibold text-sidebar hover:bg-white/90"><Plug className="size-3.5" aria-hidden="true" />Connect accounting</Link>
      </div>
    </section>
  );
}

function CommandCenter({ summary }: { summary: DashboardSummary }) {
  const rate = recoveryRate(summary);
  const current = Math.max(0, summary.total_outstanding_amount_paise - summary.total_overdue_amount_paise);
  return (
    <>
      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2" title={<span className="flex items-center gap-2">Monthly receivables trend <DemoModeLabel /></span>} description="Outstanding, collected and overdue by month. Illustrative synthetic series: the backend does not yet report monthly history." action={<Legend keys={["outstanding", "collected", "overdue"]} />}>
          <TrendChart data={DEMO_TREND} label="Demo data: monthly outstanding, collected and overdue receivables, July to December" />
        </Card>
        <Card title="Financial overview" description="Invoiced amount split by status (live).">
          <Donut label={`Invoiced ${formatPaise(summary.total_invoiced_amount_paise)}: collected, current and overdue`} centerLabel="Invoiced" centerValue={formatPaise(summary.total_invoiced_amount_paise)}
            slices={[
              { key: "paid", label: "Collected", valuePaise: summary.total_paid_amount_paise, color: SERIES.collected.color },
              { key: "current", label: "Outstanding, not yet due", valuePaise: current, color: SERIES.outstanding.color },
              { key: "overdue", label: "Overdue", valuePaise: summary.total_overdue_amount_paise, color: SERIES.overdue.color },
            ]} />
        </Card>
      </div>

      <section aria-label="Key metrics" className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
        <MetricCard icon={<Wallet className="size-3.5" aria-hidden="true" />} label="Total Outstanding" value={formatPaise(summary.total_outstanding_amount_paise)} description="Unpaid across active invoices." to="/invoices" />
        <MetricCard icon={<AlertTriangle className="size-3.5" aria-hidden="true" />} label="Overdue Amount" tone="warning" value={formatPaise(summary.total_overdue_amount_paise)} description="Past the due date." to="/invoices?overdue_only=true" />
        <MetricCard icon={<BadgeIndianRupee className="size-3.5" aria-hidden="true" />} label="Collected This Month" tone="success" value={formatPaise(DEMO_COLLECTED_THIS_MONTH_PAISE)} badge={<DemoModeLabel>Demo</DemoModeLabel>} description="Synthetic: payment dates aren't reported yet." />
        <MetricCard icon={<Layers className="size-3.5" aria-hidden="true" />} label="At-Risk Invoices" tone="danger" value={count(summary.overdue_invoice_count)} description={`Overdue with a balance · ${count(summary.unresolved_blocker_count)} with blockers`} to="/monitoring" />
        <MetricCard icon={<Percent className="size-3.5" aria-hidden="true" />} label="Recovery Rate" value={rate === null ? "—" : `${rate}%`} description="Collected ÷ invoiced (live)." />
      </section>

      <section aria-label="Financial totals" className="grid gap-4 sm:grid-cols-3">
        <MetricCard size="sm" label="Total invoiced" value={formatPaise(summary.total_invoiced_amount_paise)} description="Sum of invoice amounts." />
        <MetricCard size="sm" label="Total paid" tone="success" value={formatPaise(summary.total_paid_amount_paise)} description="Payments recorded against invoices." />
        <MetricCard size="sm" icon={<CircleCheck className="size-3.5" aria-hidden="true" />} label="Open resolution tasks" value={count(summary.open_task_count)} description="Tasks requiring finance-team action." to="/tasks" />
      </section>

      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2" title="Invoice ageing distribution" description="Current balance and overdue buckets, as calculated by the backend." action={<Link to="/monitoring" className="inline-flex items-center gap-1 text-xs font-medium text-brand hover:underline">Monitoring <ArrowRight className="size-3.5" aria-hidden="true" /></Link>}>
          <AgeingBars rows={ageingRows(summary)} />
          <dl className="mt-5 grid grid-cols-3 gap-3 border-t border-line pt-4 sm:grid-cols-6">
            {([["Invoices", summary.total_invoice_count], ["Unpaid", summary.unpaid_invoice_count], ["Partially paid", summary.partially_paid_invoice_count], ["Paid", summary.paid_invoice_count], ["Due soon", summary.due_soon_invoice_count], ["Unresolved blockers", summary.unresolved_blocker_count]] as const).map(([l, n]) => (
              <div key={l}><dt className="text-[11px] text-muted">{l}</dt><dd className="text-base font-semibold tabular-nums">{count(n)}</dd></div>
            ))}
          </dl>
        </Card>
        <IntegrationHealth />
      </div>

      <PriorityRecoveryQueue />
    </>
  );
}

export function DashboardPage() {
  const { state, retry } = useApiQuery((signal) => getDashboardSummary({ signal }));
  const asOf = state.status === "success" ? state.data.as_of_date : null;
  return (
    <PageContainer>
      <PageHeader
        title="Receivables Command Center"
        description="Resolve overdue invoices without replacing your accounting software."
        actions={
          <div className="flex flex-wrap items-center gap-4">
            {asOf && <span className="text-sm text-muted">As of {formatDate(asOf)}</span>}
            <Button variant="outline" size="sm" loading={state.status === "loading"} icon={<RotateCw className="size-3.5" aria-hidden="true" />} onClick={retry}>Refresh</Button>
          </div>
        }
      />
      <StackStrip />
      {state.status === "loading" && <DashboardSummarySkeleton />}
      {state.status === "error" && <ApiErrorState error={state.error} title="Couldn't load the financial summary" onRetry={retry} />}
      {state.status === "success" && <CommandCenter summary={state.data} />}
    </PageContainer>
  );
}

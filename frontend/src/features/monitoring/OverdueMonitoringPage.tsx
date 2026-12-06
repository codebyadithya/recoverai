import { Inbox } from "lucide-react";
import { PageContainer } from "../../components/ui/PageContainer";
import { PageHeader } from "../../components/layout/PageHeader";
import { Card } from "../../components/ui/Card";
import { ApiErrorState } from "../../components/ui/ApiErrorState";
import { SkeletonTable } from "../../components/ui/Skeleton";
import { AgeingBars } from "../../components/charts/Charts";
import { WorkflowTimeline } from "../../components/ui/WorkflowTimeline";
import { useApiQuery } from "../../hooks/useApiQuery";
import { getDashboardSummary } from "../../lib/api";
import { useDemo } from "../demo/demoStore";
import { ageingRows } from "../receivables/recovery";
import { useRecoveryQueue } from "../receivables/useRecoveryQueue";
import { AutomationRulesPanel } from "./AutomationRulesPanel";
import { OverdueInvoiceTable } from "./OverdueInvoiceTable";

export function OverdueMonitoringPage() {
  const { rules, setRules } = useDemo();
  const summary = useApiQuery((signal) => getDashboardSummary({ signal }));
  const queue = useRecoveryQueue(20);
  return (
    <PageContainer>
      <PageHeader title="Overdue Monitoring" description="RecoverAI watches every invoice after its due date, so delayed receivables surface automatically instead of hiding in a spreadsheet." />

      <Card title="Automated follow-up timeline" description={`What happens to an invoice under the current rules${rules.autoReminders ? "" : " (automatic reminders are off)"}.`}>
        <WorkflowTimeline label="Automation timeline" steps={[
          { label: "Invoice overdue", detail: `Monitoring from day ${rules.monitorAfterDays}`, state: "done" },
          { label: "Reminder", detail: `Day ${rules.reminderAfterDays}`, state: "done" },
          { label: "Customer follow-up", detail: "AI voice or call", state: "current" },
          { label: "AI blocker analysis", detail: "Evidence from the conversation" },
          { label: "Resolution task", detail: "Created from the blocker" },
          { label: "Human review", detail: "Approval required" },
          { label: "Long-overdue escalation", detail: `Day ${rules.escalateAfterDays} team · day ${rules.msmeReviewAfterDays} MSME review` },
        ]} />
      </Card>

      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2" title="Ageing categories" description="Live totals from the backend.">
          {summary.state.status === "loading" && <SkeletonTable rows={5} columns={2} />}
          {summary.state.status === "error" && <ApiErrorState error={summary.state.error} title="Couldn't load ageing" onRetry={summary.retry} />}
          {summary.state.status === "success" && <AgeingBars rows={ageingRows(summary.state.data)} />}
        </Card>
        <AutomationRulesPanel rules={rules} onSave={setRules} />
      </div>

      <Card title="Overdue invoices" description="Oldest first (live). Risk and next action are rule-based suggestions; nothing is sent automatically from this page.">
        {queue.state.status === "loading" && <SkeletonTable rows={5} columns={6} />}
        {queue.state.status === "error" && <ApiErrorState error={queue.state.error} title="Couldn't load overdue invoices" onRetry={queue.retry} />}
        {queue.state.status === "success" && (queue.state.data.items.length === 0
          ? <p className="flex items-center gap-2 text-sm text-muted"><Inbox className="size-4" aria-hidden="true" />No overdue invoices right now.</p>
          : <OverdueInvoiceTable invoices={queue.state.data.items} rules={rules} timelines={queue.timelines} />)}
      </Card>
    </PageContainer>
  );
}

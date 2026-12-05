import { RotateCw } from "lucide-react";
import { PageContainer } from "../../components/ui/PageContainer";
import { PageHeader } from "../../components/layout/PageHeader";
import { Button } from "../../components/ui/Button";
import { ApiErrorState } from "../../components/ui/ApiErrorState";
import { useApiQuery } from "../../hooks/useApiQuery";
import { getDashboardSummary } from "../../lib/api";
import { formatDate } from "../../lib/formatters";
import { DashboardMetrics } from "./DashboardMetrics";
import { DashboardSummarySkeleton } from "./DashboardSummarySkeleton";
import { InvoiceAgeingChart } from "./InvoiceAgeingChart";
import { RecentInvoiceActivity } from "./RecentInvoiceActivity";

export function DashboardPage() {
  const { state, retry } = useApiQuery((signal) => getDashboardSummary({ signal }));
  const asOf = state.status === "success" ? state.data.as_of_date : null;

  return (
    <PageContainer>
      <PageHeader
        title="Financial Overview"
        description="Monitor outstanding invoices, payment delays and resolution activity across your business."
        actions={
          <div className="flex flex-wrap items-center gap-4">
            {asOf && <span className="text-sm text-muted">As of {formatDate(asOf)}</span>}
            <Button variant="outline" size="sm" loading={state.status === "loading"} icon={<RotateCw className="size-3.5" aria-hidden="true" />} onClick={retry}>
              Refresh
            </Button>
          </div>
        }
      />

      {state.status === "loading" && <DashboardSummarySkeleton />}
      {state.status === "error" && (
        <ApiErrorState error={state.error} title="Couldn't load the financial summary" onRetry={retry} />
      )}
      {state.status === "success" && (
        <>
          <DashboardMetrics summary={state.data} />
          <div className="grid gap-6 lg:grid-cols-3">
            <div className="lg:col-span-2"><InvoiceAgeingChart buckets={state.data.ageing_buckets ?? []} /></div>
            <RecentInvoiceActivity />
          </div>
        </>
      )}
    </PageContainer>
  );
}

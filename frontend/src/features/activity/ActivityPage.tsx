import { useSearchParams, Link } from "react-router-dom";
import { History } from "lucide-react";
import { PageContainer } from "../../components/ui/PageContainer";
import { PageHeader } from "../../components/layout/PageHeader";
import { ApiErrorState } from "../../components/ui/ApiErrorState";
import { EmptyState } from "../../components/ui/EmptyState";
import { LoadingState } from "../../components/ui/LoadingState";
import { useApiQuery } from "../../hooks/useApiQuery";
import { getInvoices } from "../../lib/api";
import { ActivityTimeline } from "./ActivityTimeline";

/**
 * The backend records activity per invoice and offers no cross-invoice feed, so this page shows one
 * invoice's activity at a time instead of pretending to be a global audit log.
 */
export function ActivityPage() {
  const [params, setParams] = useSearchParams();
  const invoiceId = params.get("invoice") ?? "";
  const invoices = useApiQuery((signal) => getInvoices({ limit: 100 }, { signal }));

  return (
    <PageContainer>
      <PageHeader title="Activity History" description="A chronological record of events on an invoice: imports, voice sessions, analysis, review and tasks." />
      {invoices.state.status === "loading" && <LoadingState variant="inline" label="Loading invoices…" />}
      {invoices.state.status === "error" && <ApiErrorState error={invoices.state.error} title="Couldn't load invoices" onRetry={invoices.retry} />}
      {invoices.state.status === "success" && invoices.state.data.items.length === 0 && (
        <EmptyState icon={History} title="No invoices yet" description="Activity is recorded per invoice. Import or load invoices first." action={<Link to="/invoices" className="text-sm font-medium text-brand hover:underline">Go to invoices</Link>} />
      )}
      {invoices.state.status === "success" && invoices.state.data.items.length > 0 && (
        <>
          <div className="max-w-md">
            <label htmlFor="activity-invoice" className="mb-1 block text-xs font-medium text-muted">Invoice</label>
            <select id="activity-invoice" className="h-10 w-full rounded-md border border-line bg-card px-3 text-sm" value={invoiceId} onChange={(e) => setParams(e.target.value ? { invoice: e.target.value } : {})}>
              <option value="">Select an invoice…</option>
              {invoices.state.data.items.map((i) => <option key={i.id} value={i.id}>{i.invoice_number} · {i.customer_name}</option>)}
            </select>
            {invoices.state.data.total > invoices.state.data.items.length && (
              <p className="mt-1 text-xs text-muted">Showing the first {invoices.state.data.items.length} of {invoices.state.data.total} invoices. Open any other invoice to see its activity.</p>
            )}
          </div>
          {invoiceId ? (
            <>
              <ActivityTimeline invoiceId={invoiceId} title="Activity" description="Newest first." footer={<Link to={`/invoices/${encodeURIComponent(invoiceId)}`} className="font-medium text-brand hover:underline">View invoice</Link>} />
            </>
          ) : (
            <EmptyState icon={History} title="Choose an invoice" description="Select an invoice above to see everything recorded for it." />
          )}
        </>
      )}
    </PageContainer>
  );
}

import { Link } from "react-router-dom";
import { ArrowRight, History } from "lucide-react";
import { Card } from "../../components/ui/Card";

/**
 * The backend has no dashboard-level activity feed (only per-invoice timelines), so this
 * card is an honest shortcut rather than a list of invented events.
 */
export function RecentInvoiceActivity() {
  return (
    <Card title="Invoice activity" description="Each invoice keeps its own activity timeline.">
      <p className="text-sm text-muted">Open an invoice to see when it was imported and which resolution tasks were created for it.</p>
      <div className="mt-4 flex flex-wrap gap-4 text-sm font-medium">
        <Link to="/invoices" className="inline-flex items-center gap-1.5 text-brand hover:underline">
          Browse invoices <ArrowRight className="size-4" aria-hidden="true" />
        </Link>
        <Link to="/activity" className="inline-flex items-center gap-1.5 text-brand hover:underline">
          <History className="size-4" aria-hidden="true" /> Activity history
        </Link>
      </div>
    </Card>
  );
}

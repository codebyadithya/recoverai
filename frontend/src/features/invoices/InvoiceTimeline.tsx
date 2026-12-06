import { Link } from "react-router-dom";
import { ActivityTimeline } from "../activity/ActivityTimeline";

export function InvoiceTimeline({ invoiceId }: { invoiceId: string }) {
  return (
    <ActivityTimeline
      invoiceId={invoiceId}
      footer={<Link to={`/activity?invoice=${encodeURIComponent(invoiceId)}`} className="font-medium text-brand hover:underline">Open in Activity History</Link>}
    />
  );
}

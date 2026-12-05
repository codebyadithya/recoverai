import { Card } from "../../components/ui/Card";
import { formatPaise } from "../../lib/formatters";
import type { AgeingBucket } from "../../types/dashboard";

const LABELS: Record<string, string> = {
  "1-30": "1–30 days",
  "31-60": "31–60 days",
  "61-90": "61–90 days",
  "90+": "More than 90 days",
  "91+": "More than 90 days",
};

function bucketLabel(b: AgeingBucket): string {
  return b.label || LABELS[b.bucket] || b.bucket;
}

/** Accessible horizontal bars; every value is also present as text. Widths are presentation only. */
export function InvoiceAgeingChart({ buckets }: { buckets: AgeingBucket[] }) {
  const max = Math.max(0, ...buckets.map((b) => b.outstanding_amount_paise));
  return (
    <Card title="Invoice ageing" description="Overdue invoices grouped by days past due, as calculated by the backend.">
      {buckets.length === 0 ? (
        <p className="text-sm text-muted">No ageing data was returned.</p>
      ) : (
        <ul className="space-y-4">
          {buckets.map((b) => {
            const pct = max > 0 ? Math.max(b.outstanding_amount_paise > 0 ? 2 : 0, Math.round((b.outstanding_amount_paise / max) * 100)) : 0;
            return (
              <li key={b.bucket}>
                <div className="flex items-baseline justify-between gap-3 text-sm">
                  <span className="font-medium">{bucketLabel(b)}</span>
                  <span className="tabular-nums">
                    <span className="font-semibold">{formatPaise(b.outstanding_amount_paise)}</span>
                    <span className="ml-2 text-xs text-muted">{b.invoice_count} {b.invoice_count === 1 ? "invoice" : "invoices"}</span>
                  </span>
                </div>
                <div className="mt-1.5 h-2.5 overflow-hidden rounded-full bg-page" role="img" aria-label={`${bucketLabel(b)}: ${formatPaise(b.outstanding_amount_paise)} across ${b.invoice_count} invoices`}>
                  <div className="h-full rounded-full bg-danger/80" style={{ width: `${pct}%` }} />
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </Card>
  );
}

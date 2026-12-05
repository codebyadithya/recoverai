import { Badge } from "../../components/ui/Badge";
import type { BadgeVariant } from "../../components/ui/Badge";
import { humanizeEnum } from "../../lib/utils";
import type { ImportResponse } from "../../types/import";

interface RowDef { label: string; variant: BadgeVariant; explanation?: string }

const ROW_STATUS: Record<string, RowDef> = {
  CREATED: { label: "Imported", variant: "success" },
  SKIPPED_EXISTING: { label: "Already exists", variant: "info", explanation: "An existing invoice with this number was preserved and not overwritten." },
  SKIPPED_DUPLICATE_IN_FILE: { label: "Duplicate in file", variant: "warning", explanation: "This invoice number appears more than once in the file; only the first occurrence was used." },
  REJECTED: { label: "Rejected", variant: "danger" },
};

export function CsvImportResults({ result }: { result: ImportResponse }) {
  const stats: Array<[string, number, string]> = [
    ["Total rows", result.total_rows, ""],
    ["Imported", result.created_count, "text-success"],
    ["Existing skipped", result.skipped_existing_count, ""],
    ["Duplicates in file", result.skipped_duplicate_in_file_count, ""],
    ["Rejected", result.rejected_count, result.rejected_count > 0 ? "text-danger" : ""],
  ];
  const issues = result.rejected_count > 0 || result.skipped_existing_count > 0 || result.skipped_duplicate_in_file_count > 0;
  const headline = result.created_count === 0 ? "No new invoices were imported" : issues ? "Import completed with some skipped or rejected rows" : "Import completed";

  return (
    <div className="space-y-4">
      <h3 className="text-base" role="status">{headline}</h3>
      <dl className="grid grid-cols-2 gap-3 sm:grid-cols-5">
        {stats.map(([label, n, tone]) => (
          <div key={label} className="rounded-md border border-line p-3">
            <dt className="text-xs text-muted">{label}</dt>
            <dd className={`mt-0.5 text-lg font-semibold tabular-nums ${tone}`}>{n}</dd>
          </div>
        ))}
      </dl>
      {result.results.length > 0 && (
        <div className="relative max-h-72 overflow-auto rounded-md border border-line">
          <table className="w-full min-w-[560px] border-collapse text-sm">
            <caption className="sr-only">Row-by-row import results</caption>
            <thead className="sticky top-0 bg-page text-left text-xs uppercase tracking-wide text-muted">
              <tr>
                <th scope="col" className="px-3 py-2 font-medium">CSV row</th>
                <th scope="col" className="px-3 py-2 font-medium">Invoice</th>
                <th scope="col" className="px-3 py-2 font-medium">Result</th>
                <th scope="col" className="px-3 py-2 font-medium">Explanation</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {result.results.map((r, i) => {
                const def = ROW_STATUS[r.status];
                const backendMessage = typeof r.message === "string" && r.message ? r.message : null;
                const explanation = def?.explanation ?? backendMessage ?? (r.status === "REJECTED" ? "No reason was provided." : "");
                return (
                  <tr key={`${r.row_number}-${i}`}>
                    <td className="px-3 py-2 tabular-nums">{r.row_number}</td>
                    <td className="px-3 py-2 font-medium">{r.invoice_number || "—"}</td>
                    <td className="px-3 py-2"><Badge variant={def?.variant ?? "default"}>{def?.label ?? humanizeEnum(String(r.status))}</Badge></td>
                    <td className="px-3 py-2 text-muted">{explanation}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

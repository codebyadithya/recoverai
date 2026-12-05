import { Card } from "../../../components/ui/Card";

export function AnalysisSummary({ summary, missing }: { summary?: string | null; missing?: string[] | null }) {
  return (
    <Card title="What the customer told us" description="Summary saved with the analysis.">
      {summary?.trim() ? <p className="wrap-anywhere text-sm leading-6">{summary}</p> : <p className="text-sm text-muted">No customer explanation was recorded in this analysis.</p>}
      {missing && missing.length > 0 && (
        <div className="mt-4 border-t border-line pt-3">
          <p className="text-sm font-medium">Information still missing</p>
          <ul className="mt-1 list-disc space-y-0.5 pl-5 text-sm text-muted">{missing.map((m, i) => <li key={i}>{m}</li>)}</ul>
        </div>
      )}
    </Card>
  );
}

import { Link } from "react-router-dom";
import { ArrowLeft } from "lucide-react";
import { Badge } from "../../../components/ui/Badge";
import type { BadgeVariant } from "../../../components/ui/Badge";
import { formatTimestamp } from "../../../lib/formatters";
import { humanizeEnum } from "../../../lib/utils";
import type { VoiceAnalysis } from "../../../types/analysis";

const STATUS: Record<string, { label: string; variant: BadgeVariant }> = {
  COMPLETED: { label: "Completed", variant: "success" },
  PROCESSING: { label: "Processing", variant: "info" },
  PENDING: { label: "Pending", variant: "info" },
  FAILED: { label: "Failed", variant: "danger" },
};

export function AnalysisHeader({ analysis, invoiceNumber }: { analysis: VoiceAnalysis; invoiceNumber?: string | null }) {
  const st = STATUS[analysis.status] ?? { label: humanizeEnum(analysis.status), variant: "default" as const };
  return (
    <header className="space-y-3">
      <nav className="flex flex-wrap gap-4 text-sm font-medium" aria-label="Related pages">
        <Link to={`/invoices/${encodeURIComponent(analysis.invoice_id)}`} className="inline-flex items-center gap-1.5 text-brand hover:underline"><ArrowLeft className="size-4" aria-hidden="true" />Back to invoice</Link>
        <Link to={`/calls/${encodeURIComponent(analysis.voice_session_id)}`} className="text-brand hover:underline">Voice session</Link>
      </nav>
      <div className="flex flex-wrap items-center gap-3">
        <h1>AI Analysis{invoiceNumber ? ` · ${invoiceNumber}` : ""}</h1>
        <Badge variant={st.variant}>{st.label}</Badge>
      </div>
      <p className="text-sm text-muted">
        Analysis {analysis.analysis_id.slice(0, 8)}
        {analysis.created_at && <> · {formatTimestamp(analysis.created_at)} IST</>}
        {analysis.model && <> · Model {analysis.model}</>}
        {analysis.prompt_version && <> · Prompt v{analysis.prompt_version}</>}
      </p>
    </header>
  );
}

import { Link } from "react-router-dom";
import { Quote } from "lucide-react";
import { Badge } from "../../../components/ui/Badge";
import { Card } from "../../../components/ui/Card";
import type { StoredTranscriptEntry } from "../../../types/voice";
import type { AnalysisEvidenceItem } from "../../../types/analysis";
import { renderMarked } from "../../voice/TranscriptPanel";

type Check = { kind: "verified"; entry: StoredTranscriptEntry } | { kind: "quote-mismatch"; entry: StoredTranscriptEntry } | { kind: "entry-missing" } | { kind: "transcript-unavailable" };

/** Verified only when the cited entry exists and contains the quote verbatim. */
export function checkEvidence(item: AnalysisEvidenceItem, entries: StoredTranscriptEntry[] | null): Check {
  if (!entries) return { kind: "transcript-unavailable" };
  const entry = entries.find((e) => e.id === item.transcript_entry_id || e.client_entry_id === item.transcript_entry_id);
  if (!entry) return { kind: "entry-missing" };
  return item.exact_quote && entry.text.includes(item.exact_quote) ? { kind: "verified", entry } : { kind: "quote-mismatch", entry };
}

const speakerLabel = (s: string) => (s === "agent" ? "RecoverAI" : s === "user" ? "Participant" : s);

const NOTE: Record<Exclude<Check["kind"], "verified">, string> = {
  "quote-mismatch": "This quote could not be matched to the saved transcript entry, so it is not verified.",
  "entry-missing": "The transcript entry this evidence refers to could not be found, so it is not verified.",
  "transcript-unavailable": "The saved transcript could not be loaded, so this evidence could not be verified.",
};

export function AnalysisEvidence({ evidence, entries, sessionId }: { evidence?: AnalysisEvidenceItem[] | null; entries: StoredTranscriptEntry[] | null; sessionId: string }) {
  const items = evidence ?? [];
  return (
    <Card title="Evidence from customer conversation" description="Exact words from the saved transcript that support the classification." action={<Link to={`/calls/${encodeURIComponent(sessionId)}`} className="text-sm font-medium text-brand hover:underline">Open conversation</Link>}>
      {items.length === 0 ? (
        <p className="text-sm text-muted">The analysis did not cite any transcript evidence.</p>
      ) : (
        <ul className="space-y-4">
          {items.map((item, i) => {
            const check = checkEvidence(item, entries);
            return (
              <li key={`${item.transcript_entry_id}-${i}`} className="min-w-0 rounded-md border border-line p-4" data-testid="evidence-item">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-xs font-medium text-muted">{speakerLabel(item.speaker)}</span>
                  {check.kind === "verified" ? <Badge variant="success">Matches saved transcript</Badge> : <Badge variant="warning">Not verified</Badge>}
                </div>
                <blockquote className="mt-2 flex gap-2 border-l-2 border-brand/40 pl-3 text-sm italic">
                  <Quote className="mt-0.5 size-3.5 shrink-0 text-muted" aria-hidden="true" />
                  <span className="wrap-anywhere min-w-0">“{item.exact_quote}”</span>
                </blockquote>
                {check.kind === "verified" ? (
                  check.entry.text !== item.exact_quote && (
                    <p className="wrap-anywhere mt-3 rounded bg-page px-3 py-2 text-sm"><span className="mb-1 block text-xs text-muted">In context</span>{renderMarked(check.entry.text, [item.exact_quote])}</p>
                  )
                ) : (
                  <p className="mt-2 text-xs text-muted">{NOTE[check.kind]}</p>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </Card>
  );
}

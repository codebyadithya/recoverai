import { useEffect, useRef } from "react";
import { AlertCircle, Check, Loader2, MessagesSquare, RotateCw } from "lucide-react";
import { Badge } from "../../components/ui/Badge";
import { Card } from "../../components/ui/Card";
import { formatTimestamp } from "../../lib/formatters";
import { cn } from "../../lib/utils";
import type { PersistState, TranscriptItem } from "./sessionController";

export interface DisplayEntry {
  key: string;
  speaker: string;
  text: string;
  final: boolean;
  persist: PersistState | null;
  createdAt?: string;
  /** Exact substrings (e.g. verified evidence quotes) to highlight. */
  marks?: string[];
}

/** Highlights the first exact occurrence of each mark; text is never altered. */
export function renderMarked(text: string, marks: string[] | undefined): React.ReactNode {
  if (!marks?.length) return text;
  const ranges = marks
    .map((m) => ({ i: m ? text.indexOf(m) : -1, len: m.length }))
    .filter((r) => r.i >= 0)
    .sort((a, b) => a.i - b.i);
  const out: React.ReactNode[] = [];
  let pos = 0;
  for (const r of ranges) {
    if (r.i < pos) continue;
    if (r.i > pos) out.push(text.slice(pos, r.i));
    out.push(<mark key={r.i} className="rounded bg-warning-soft px-0.5 text-ink">{text.slice(r.i, r.i + r.len)}</mark>);
    pos = r.i + r.len;
  }
  if (pos < text.length) out.push(text.slice(pos));
  return out;
}

export function fromItems(items: TranscriptItem[]): DisplayEntry[] {
  return items.map((i) => ({ key: i.segmentId, speaker: i.speaker, text: i.text, final: i.final, persist: i.persist }));
}

function PersistBadge({ state, onRetry }: { state: PersistState; onRetry?: () => void }) {
  if (state === "live") return null;
  if (state === "pending") return <span className="inline-flex items-center gap-1 text-xs text-muted"><Loader2 className="size-3 animate-spin" aria-hidden="true" />Saving…</span>;
  if (state === "saved") return <span className="inline-flex items-center gap-1 text-xs text-success"><Check className="size-3" aria-hidden="true" />Saved</span>;
  return (
    <span className="inline-flex items-center gap-2 text-xs text-danger">
      <AlertCircle className="size-3" aria-hidden="true" />Not saved
      {onRetry && <button type="button" onClick={onRetry} className="inline-flex items-center gap-1 rounded font-medium underline hover:no-underline"><RotateCw className="size-3" aria-hidden="true" />Retry</button>}
    </span>
  );
}

export function TranscriptPanel({ entries, onRetry, live, emptyHint }: { entries: DisplayEntry[]; onRetry?: (key: string) => void; live: boolean; emptyHint?: string }) {
  const endRef = useRef<HTMLDivElement>(null);
  useEffect(() => { endRef.current?.scrollIntoView?.({ block: "end" }); }, [entries]);
  return (
    <Card title="Transcript" description={live ? "Final statements are saved to RecoverAI as they are completed." : "Saved conversation record."} className="flex min-h-0 flex-col">
      <div role="log" aria-live="polite" aria-label="Conversation transcript" className="max-h-[420px] min-h-40 space-y-3 overflow-y-auto pr-1">
        {entries.length === 0 && (
          <div className="flex flex-col items-center py-8 text-center text-sm text-muted">
            <MessagesSquare className="mb-2 size-6" aria-hidden="true" />
            {emptyHint ?? "No transcript yet."}
          </div>
        )}
        {entries.map((e) => {
          const ai = e.speaker === "agent";
          return (
            <div key={e.key} className={cn("flex", ai ? "justify-start" : "justify-end")} data-testid="transcript-entry">
              <div className={cn("min-w-0 max-w-[85%] rounded-lg border px-3 py-2", ai ? "border-line bg-page" : "border-brand/20 bg-brand-soft", !e.final && "border-dashed opacity-80")}>
                <p className="text-xs font-medium text-muted">{ai ? "RecoverAI" : "You"}{!e.final && <Badge variant="info" className="ml-2">Live…</Badge>}</p>
                <p className="wrap-anywhere mt-0.5 whitespace-pre-wrap text-sm">{renderMarked(e.text, e.marks)}</p>
                <div className="mt-1 flex items-center justify-between gap-3">
                  {e.createdAt ? <time dateTime={e.createdAt} className="text-xs text-muted">{formatTimestamp(e.createdAt)} IST</time> : <span />}
                  {e.persist && <PersistBadge state={e.persist} onRetry={onRetry ? () => onRetry(e.key) : undefined} />}
                </div>
              </div>
            </div>
          );
        })}
        <div ref={endRef} />
      </div>
    </Card>
  );
}

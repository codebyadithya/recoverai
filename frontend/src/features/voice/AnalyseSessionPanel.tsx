import { useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Sparkles } from "lucide-react";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { LoadingState } from "../../components/ui/LoadingState";
import { useApiQuery } from "../../hooks/useApiQuery";
import { analyseVoiceSession, getVoiceSessionAnalysis } from "../../lib/api";
import { toApiError } from "../../lib/api-error";
import { describeAnalysisError } from "../analysis/analysisErrors";

interface Props {
  sessionId: string;
  /** Backend-confirmed: the session has ended. */
  sessionEnded: boolean;
  /** Number of persisted transcript entries, or null while unknown. */
  storedEntryCount: number | null;
}

/** Starts (or links to) the backend analysis. Never runs automatically. */
export function AnalyseSessionPanel({ sessionId, sessionEnded, storedEntryCount }: Props) {
  const navigate = useNavigate();
  const lookup = useApiQuery((signal) => (sessionEnded ? getVoiceSessionAnalysis(sessionId, { signal }) : Promise.resolve(null)), [sessionId, sessionEnded]);
  // One key per analysis attempt: retries replay it; only an explicit new attempt after a failed analysis rotates it.
  const idempotencyKey = useRef(crypto.randomUUID());
  const busy = useRef(false);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<{ title: string; message: string } | null>(null);

  if (!sessionEnded) return null;

  const run = async () => {
    if (busy.current) return;
    busy.current = true;
    setRunning(true);
    setError(null);
    try {
      const analysis = await analyseVoiceSession(sessionId, idempotencyKey.current);
      if (analysis.status === "FAILED") {
        idempotencyKey.current = crypto.randomUUID();
        setError({ title: "Analysis failed", message: "The analysis could not be completed and nothing was changed. You can try again." });
      } else {
        navigate(`/analysis/${encodeURIComponent(analysis.analysis_id)}`);
        return; // leaving the page; keep the guard so nothing re-submits
      }
    } catch (e) {
      const d = describeAnalysisError(toApiError(e));
      setError({ title: d.title, message: d.message });
    }
    busy.current = false;
    setRunning(false);
  };

  const existing = lookup.state.status === "success" ? lookup.state.data : null;
  const noTranscript = storedEntryCount === 0;
  const unknownTranscript = storedEntryCount === null;

  return (
    <Card title="Analyse conversation" description="Find out why the invoice is unpaid, with evidence from this conversation.">
      {lookup.state.status === "loading" && <LoadingState variant="inline" label="Checking for an existing analysis…" />}
      {lookup.state.status === "error" && (
        <p role="alert" className="text-sm text-danger">We couldn't check for an existing analysis. <button type="button" onClick={lookup.retry} className="font-medium underline">Try again</button></p>
      )}
      {existing && existing.status !== "FAILED" && (
        <p className="text-sm">An analysis already exists for this session. <Link to={`/analysis/${encodeURIComponent(existing.analysis_id)}`} className="font-medium text-brand hover:underline">View analysis</Link></p>
      )}
      {lookup.state.status === "success" && (!existing || existing.status === "FAILED") && (
        <>
          {existing?.status === "FAILED" && <p className="mb-3 text-sm text-danger">The previous analysis attempt failed.</p>}
          <Button icon={<Sparkles className="size-4" aria-hidden="true" />} loading={running} disabled={noTranscript || unknownTranscript} onClick={() => void run()}>
            Analyse Conversation
          </Button>
          {noTranscript && <p className="mt-2 text-xs text-muted">There is no saved transcript to analyse.</p>}
          {unknownTranscript && <p className="mt-2 text-xs text-muted">Waiting for the saved transcript to load.</p>}
          {running && <p role="status" className="mt-2 text-sm text-muted">Analysing the conversation… this can take a little while.</p>}
        </>
      )}
      {error && (
        <div role="alert" className="mt-3 rounded-md border border-danger/20 bg-danger-soft px-3 py-2 text-sm">
          <p className="font-medium text-danger">{error.title}</p>
          <p className="mt-0.5">{error.message}</p>
        </div>
      )}
    </Card>
  );
}

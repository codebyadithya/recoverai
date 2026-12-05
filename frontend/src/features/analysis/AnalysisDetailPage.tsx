import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Loader2 } from "lucide-react";
import { PageContainer } from "../../components/ui/PageContainer";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { ErrorState } from "../../components/ui/ErrorState";
import { ApiErrorState } from "../../components/ui/ApiErrorState";
import { LoadingState } from "../../components/ui/LoadingState";
import { useApiQuery } from "../../hooks/useApiQuery";
import { getAnalysis, getInvoice } from "../../lib/api";
import { toApiError } from "../../lib/api-error";
import type { VoiceAnalysis } from "../../types/analysis";
import { InvoiceContextCard } from "../voice/InvoiceContextCard";
import { describeAnalysisError } from "./analysisErrors";
import { AnalysisActivity } from "./components/AnalysisActivity";
import { AnalysisEvidence } from "./components/AnalysisEvidence";
import { AnalysisHeader } from "./components/AnalysisHeader";
import { AnalysisSummary } from "./components/AnalysisSummary";
import { BlockerCard } from "./components/BlockerCard";
import { HumanReviewPanel } from "./components/HumanReviewPanel";
import { PaymentAssessment } from "./components/PaymentAssessment";
import { RecommendedAction } from "./components/RecommendedAction";
import { ResolutionTaskPanel } from "./components/ResolutionTaskPanel";
import { fetchAllTranscript } from "./transcriptLoader";

const POLL_MS = 3000;
const MAX_POLLS = 40;
const IN_PROGRESS = new Set(["PENDING", "PROCESSING"]);

export function AnalysisDetailPage() {
  const { analysisId = "" } = useParams();
  const { state, retry } = useApiQuery((signal) => getAnalysis(analysisId, { signal }), [analysisId]);

  if (state.status === "loading") return <PageContainer><LoadingState label="Loading analysis…" /></PageContainer>;
  if (state.status === "error") {
    const d = describeAnalysisError(state.error);
    return (
      <PageContainer>
        <ErrorState title={state.error.status === 404 ? "Analysis not found" : d.title} message={d.message} details={state.error.detail ?? state.error.message} onRetry={d.retryable ? retry : undefined} />
      </PageContainer>
    );
  }
  return <AnalysisBody initial={state.data} />;
}

function AnalysisBody({ initial }: { initial: VoiceAnalysis }) {
  // Poll the documented GET /api/analyses/{id} only while the backend reports the analysis as in progress.
  const [analysis, setAnalysis] = useState(initial);
  const [pollError, setPollError] = useState<string | null>(null);
  const [timedOut, setTimedOut] = useState(false);
  const [recheck, setRecheck] = useState(0);
  useEffect(() => setAnalysis(initial), [initial]);
  useEffect(() => {
    if (!IN_PROGRESS.has(analysis.status)) { setTimedOut(false); return; }
    setTimedOut(false);
    const controller = new AbortController();
    let polls = 0;
    const timer = setInterval(() => {
      if (++polls > MAX_POLLS) { clearInterval(timer); setTimedOut(true); return; }
      getAnalysis(analysis.analysis_id, { signal: controller.signal })
        .then((next) => { if (!controller.signal.aborted) { setAnalysis(next); setPollError(null); } })
        .catch((e: unknown) => { if (!controller.signal.aborted) setPollError(describeAnalysisError(toApiError(e)).message); });
    }, POLL_MS);
    return () => { controller.abort(); clearInterval(timer); };
  }, [analysis.status, analysis.analysis_id, recheck]);

  const invoiceQ = useApiQuery((signal) => getInvoice(analysis.invoice_id, { signal }), [analysis.invoice_id]);
  const done = analysis.status === "COMPLETED" && analysis.result;
  const transcriptQ = useApiQuery((signal) => (done ? fetchAllTranscript(analysis.voice_session_id, signal) : Promise.resolve([])), [analysis.voice_session_id, Boolean(done)]);
  const invoice = invoiceQ.state.status === "success" ? invoiceQ.state.data : null;
  const result = analysis.result;

  return (
    <PageContainer>
      <AnalysisHeader analysis={analysis} invoiceNumber={invoice?.invoice_number} />

      {IN_PROGRESS.has(analysis.status) && !timedOut && (
        <Card><p role="status" className="flex items-center gap-3 text-sm"><Loader2 className="size-4 animate-spin" aria-hidden="true" />The conversation is being analysed. This page updates automatically.</p>{pollError && <p role="alert" className="mt-2 text-sm text-danger">{pollError}</p>}</Card>
      )}
      {IN_PROGRESS.has(analysis.status) && timedOut && (
        <Card>
          <p role="status" className="text-sm"><strong>This analysis is still not finished.</strong> We stopped checking automatically after a few minutes. It hasn't failed — the backend simply hasn't reported a result yet.</p>
          <Button className="mt-3" size="sm" variant="outline" onClick={() => setRecheck((n) => n + 1)}>Check again</Button>
        </Card>
      )}

      {analysis.status === "FAILED" && (
        <ErrorState title="The analysis could not be completed" message="No classification was produced and nothing was changed. You can start a new analysis attempt from the voice session." />
      )}
      {analysis.status === "FAILED" && <Link to={`/calls/${encodeURIComponent(analysis.voice_session_id)}`} className="text-sm font-medium text-brand hover:underline">Go to the voice session</Link>}

      {done && result && (
        <>
          <BlockerCard blocker={result.detected_blocker} outcome={result.conversation_outcome} />
          <div className="grid gap-6 lg:grid-cols-12">
            <div className="min-w-0 space-y-6 lg:col-span-7">
              <AnalysisSummary summary={result.customer_explanation_summary} missing={result.missing_information} />
              <AnalysisEvidence evidence={result.evidence} entries={transcriptQ.state.status === "success" ? transcriptQ.state.data : null} sessionId={analysis.voice_session_id} />
              <PaymentAssessment recorded={result.recorded_invoice_payment_status} customerReported={result.customer_reported_payment_status} promisedDate={result.promised_payment_date} />
            </div>
            <div className="min-w-0 space-y-6 lg:col-span-5">
              {invoice && <InvoiceContextCard invoice={invoice} />}
              {invoiceQ.state.status === "error" && <ApiErrorState error={invoiceQ.state.error} title="Couldn't load the invoice" onRetry={invoiceQ.retry} />}
              <RecommendedAction actionType={result.recommended_action_type} action={result.recommended_action} confidence={result.confidence_score} reviewRequired={result.human_review_required} reviewReason={result.human_review_reason} />
              {/* No B5 review endpoint is documented yet, so onDecide is intentionally not provided. */}
              <HumanReviewPanel actionType={result.recommended_action_type} reviewRequired={result.human_review_required} reviewReason={result.human_review_reason} />
              {/* No documented source links tasks to an analysis yet; nothing is listed rather than guessing. */}
              <ResolutionTaskPanel tasks={[]} emptyMessage="No resolution task has been created for this analysis. Tasks appear here once the review workflow creates them." />
              <AnalysisActivity invoiceId={analysis.invoice_id} />
            </div>
          </div>
        </>
      )}
    </PageContainer>
  );
}

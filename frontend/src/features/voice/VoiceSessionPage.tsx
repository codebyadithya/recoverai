import { useCallback, useEffect, useState } from "react";
import { Link, useBlocker, useParams } from "react-router-dom";
import { ArrowLeft } from "lucide-react";
import { PageContainer } from "../../components/ui/PageContainer";
import { PageHeader } from "../../components/layout/PageHeader";
import { Badge } from "../../components/ui/Badge";
import type { BadgeVariant } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { ErrorState } from "../../components/ui/ErrorState";
import { ApiErrorState } from "../../components/ui/ApiErrorState";
import { LoadingState } from "../../components/ui/LoadingState";
import { ConfirmDialog } from "../../components/shared/ConfirmDialog";
import { useApiQuery } from "../../hooks/useApiQuery";
import { getInvoice, getVoiceSession, getVoiceTranscript } from "../../lib/api";
import { AnalyseSessionPanel } from "./AnalyseSessionPanel";
import { languageLabel } from "./languages";
import { InvoiceContextCard } from "./InvoiceContextCard";
import { TranscriptPanel, fromItems } from "./TranscriptPanel";
import { VoiceControlPanel } from "./VoiceControlPanel";
import { VoiceStatusIndicator } from "./VoiceStatusIndicator";
import { useVoiceController } from "./useVoiceController";
import { describeVoiceState } from "./voiceStatus";

const STATUS_VARIANT: Record<string, BadgeVariant> = { READY: "info", ACTIVE: "success", ENDED: "default", FAILED: "danger" };

export function VoiceSessionPage() {
  const { sessionId = "" } = useParams();
  const { controller, snapshot } = useVoiceController(sessionId);
  const [refreshKey, setRefreshKey] = useState(0);
  const [confirmEnd, setConfirmEnd] = useState(false);

  const sessionQ = useApiQuery((signal) => getVoiceSession(sessionId, { signal }), [sessionId, refreshKey]);
  const session = sessionQ.state.status === "success" ? sessionQ.state.data : controller?.meta ?? null;
  const invoiceId = session?.invoice_id ?? controller?.meta.invoice_id ?? null;

  const invoiceQ = useApiQuery((signal) => (invoiceId ? getInvoice(invoiceId, { signal }) : Promise.reject(new Error("no invoice"))), [invoiceId]);
  const transcriptQ = useApiQuery((signal) => getVoiceTranscript(sessionId, { limit: 100 }, { signal }), [sessionId, refreshKey, controller ? snapshot.phase === "ended" : "stored"]);

  const live = controller !== null && (snapshot.phase === "starting" || snapshot.phase === "active");
  const view = describeVoiceState(snapshot);
  const unsavedCount = snapshot.items.filter((i) => i.final && i.persist === "failed").length;

  // Leaving while live must be an explicit choice.
  const blocker = useBlocker(({ currentLocation, nextLocation }) => live && currentLocation.pathname !== nextLocation.pathname);
  useEffect(() => {
    if (!live) return;
    const warn = (e: BeforeUnloadEvent) => { e.preventDefault(); };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [live]);

  // After the session ends, re-read the persisted status and transcript from the backend.
  const ended = controller !== null && snapshot.phase === "ended";
  useEffect(() => { if (ended) setRefreshKey((k) => k + 1); }, [ended]);

  const endSession = useCallback(async () => { await controller?.end(); }, [controller]);

  if (!controller && sessionQ.state.status === "loading") return <PageContainer><LoadingState label="Loading voice session…" /></PageContainer>;
  if (!controller && sessionQ.state.status === "error") {
    const notFound = sessionQ.state.error.status === 404;
    return (
      <PageContainer>
        <BackLink invoiceId={null} />
        <ErrorState title={notFound ? "Voice session not found" : "Couldn't load this voice session"} message={notFound ? "This session doesn't exist, or the voice backend isn't available yet." : sessionQ.state.error.userMessage} details={sessionQ.state.error.detail ?? sessionQ.state.error.message} onRetry={notFound ? undefined : sessionQ.retry} />
      </PageContainer>
    );
  }

  const backendStatus = session?.status ?? null;
  const stored = transcriptQ.state.status === "success" ? transcriptQ.state.data : null;
  const storedEntries = (stored?.items ?? []).map((e) => ({ key: e.client_entry_id, speaker: String(e.speaker), text: e.text, final: true, persist: null, createdAt: e.created_at }));
  // A live controller owns the transcript (with save state); once it has ended with nothing captured locally, show what the server stored.
  const entries = controller && (snapshot.items.length > 0 || snapshot.phase !== "ended") ? fromItems(snapshot.items) : storedEntries;

  return (
    <PageContainer>
      <BackLink invoiceId={invoiceId} />
      <PageHeader
        title="Voice Operations"
        description={`Browser voice session${invoiceId && invoiceQ.state.status === "success" ? ` for invoice ${invoiceQ.state.data.invoice_number}` : ""}. This is not a phone call to the customer.`}
        actions={
          <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
            {backendStatus && <Badge variant={STATUS_VARIANT[backendStatus] ?? "default"} title="Status recorded by the RecoverAI backend">Backend: {String(backendStatus).toLowerCase()}</Badge>}
            {session && session.language_code !== undefined && <Badge variant="default" title="Conversation language, fixed for this session">Language: {languageLabel(session.language_code)}</Badge>}
            <span title={sessionId}>Session {sessionId.slice(0, 8)}</span>
          </div>
        }
      />

      <div className="grid gap-6 lg:grid-cols-12">
        <div className="min-w-0 space-y-6 lg:col-span-7">
          <Card className="[&>div]:py-10">
            <div className="flex flex-col items-center gap-6 text-center">
              {controller ? (
                <>
                  <VoiceStatusIndicator state={view.state} label={view.label} />
                  <div aria-live="polite">
                    <p className="text-lg font-semibold">{view.label}</p>
                    <p className="mt-0.5 text-sm text-muted">{view.detail}</p>
                    {import.meta.env.DEV && <p className="mt-1 text-xs text-muted">dev: sdk={snapshot.rawStatus} phase={snapshot.phase}</p>}
                  </div>
                  {snapshot.error && (
                    <div role="alert" className="max-w-md rounded-md border border-danger/20 bg-danger-soft px-4 py-3 text-left text-sm">
                      <p className="font-medium text-danger">{snapshot.error.title}</p>
                      <p className="mt-0.5">{snapshot.error.message}</p>
                      {snapshot.phase === "failed" && invoiceId && <Link to={`/invoices/${encodeURIComponent(invoiceId)}`} className="mt-2 inline-block font-medium text-brand hover:underline">Back to invoice to start a new session</Link>}
                    </div>
                  )}
                  {(snapshot.phase === "ready" || live) && <VoiceControlPanel snapshot={snapshot} onJoin={() => void controller.start()} onToggleMute={() => void controller.toggleMute()} onEnd={() => setConfirmEnd(true)} />}
                  {snapshot.phase === "ended" && <SessionEndedPanel invoiceId={invoiceId} backendStatus={backendStatus} stored={stored?.total ?? null} pending={snapshot.items.filter((i) => i.persist !== "saved" && i.final).length} />}
                </>
              ) : (
                <>
                  <VoiceStatusIndicator state="ended" label="Not connected" />
                  <div>
                    <p className="text-lg font-semibold">{backendStatus === "ENDED" ? "Session ended." : "This browser isn't connected to the session"}</p>
                    <p className="mx-auto mt-1 max-w-md text-sm text-muted">
                      {backendStatus === "ENDED"
                        ? "This voice session has finished. The saved transcript is shown here."
                        : "A live voice session can't be resumed after the page is reloaded, because its access token is never stored. Start a new session from the invoice."}
                    </p>
                  </div>
                  {invoiceId && <Link to={`/invoices/${encodeURIComponent(invoiceId)}`}><Button variant="outline">Back to invoice</Button></Link>}
                </>
              )}
            </div>
          </Card>
          <AnalyseSessionPanel sessionId={sessionId} sessionEnded={backendStatus === "ENDED"} storedEntryCount={stored ? stored.total : null} />
        </div>

        <div className="min-w-0 space-y-6 lg:col-span-5">
          {invoiceQ.state.status === "success" && <InvoiceContextCard invoice={invoiceQ.state.data} />}
          {invoiceQ.state.status === "loading" && invoiceId && <Card><LoadingState variant="inline" label="Loading invoice…" /></Card>}
          {invoiceQ.state.status === "error" && invoiceId && <ApiErrorState error={invoiceQ.state.error} title="Couldn't load the invoice" onRetry={invoiceQ.retry} />}
          {unsavedCount > 0 && (
            <p role="alert" className="rounded-lg border border-danger/20 bg-danger-soft px-4 py-3 text-sm">
              {unsavedCount} transcript {unsavedCount === 1 ? "entry hasn't" : "entries haven't"} been saved to RecoverAI. Use <strong>Retry</strong> beside {unsavedCount === 1 ? "it" : "each one"} below; unsaved text won't appear in the analysis.
            </p>
          )}
          <TranscriptPanel
            entries={entries}
            live={live}
            onRetry={controller ? (k) => controller.retry(k) : undefined}
            emptyHint={controller ? (live ? "Waiting for the conversation to begin." : "No transcript was captured.") : transcriptQ.state.status === "error" ? "The saved transcript couldn't be loaded." : "No saved transcript entries."}
          />
        </div>
      </div>

      <ConfirmDialog open={confirmEnd} title="End this voice session?" message="The conversation will stop and your microphone will be released. Saved transcript entries are kept." confirmLabel="End session" destructive onConfirm={() => { setConfirmEnd(false); void endSession(); }} onCancel={() => setConfirmEnd(false)} />
      <ConfirmDialog
        open={blocker.state === "blocked"}
        title="Voice session in progress"
        message="Leaving this page will end the active voice session. Do you want to stay or end the session and leave?"
        confirmLabel="End session and leave"
        cancelLabel="Stay"
        destructive
        onConfirm={() => { void endSession().then(() => blocker.state === "blocked" && blocker.proceed()); }}
        onCancel={() => blocker.state === "blocked" && blocker.reset()}
      />
    </PageContainer>
  );
}

function BackLink({ invoiceId }: { invoiceId: string | null }) {
  return (
    <Link to={invoiceId ? `/invoices/${encodeURIComponent(invoiceId)}` : "/invoices"} className="inline-flex items-center gap-1.5 text-sm font-medium text-brand hover:underline">
      <ArrowLeft className="size-4" aria-hidden="true" /> {invoiceId ? "Back to invoice" : "Back to invoices"}
    </Link>
  );
}

function SessionEndedPanel({ invoiceId, backendStatus, stored, pending }: { invoiceId: string | null; backendStatus: string | null; stored: number | null; pending: number }) {
  return (
    <div className="w-full max-w-md rounded-md border border-line bg-page/60 p-4 text-left text-sm">
      <p className="font-medium">Session summary</p>
      <ul className="mt-2 space-y-1 text-muted">
        <li>Backend status: <span className="text-ink">{backendStatus ? String(backendStatus).toLowerCase() : "unavailable"}</span></li>
        <li>Transcript entries stored on the server: <span className="text-ink">{stored ?? "unavailable"}</span></li>
        {pending > 0 && <li className="text-danger">{pending} {pending === 1 ? "entry is" : "entries are"} not saved yet — use Retry in the transcript.</li>}
      </ul>
      {invoiceId && <Link to={`/invoices/${encodeURIComponent(invoiceId)}`} className="mt-3 inline-block font-medium text-brand hover:underline">Back to invoice</Link>}
    </div>
  );
}

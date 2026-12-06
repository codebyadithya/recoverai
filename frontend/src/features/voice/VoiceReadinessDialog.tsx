import { useId, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Languages, Mic } from "lucide-react";
import { ConfirmDialog } from "../../components/shared/ConfirmDialog";
import { useApiQuery } from "../../hooks/useApiQuery";
import { createVoiceSession, getVoiceLanguages } from "../../lib/api";
import { toApiError } from "../../lib/api-error";
import { formatDate, formatPaise } from "../../lib/formatters";
import type { Invoice } from "../../types/invoice";
import { VoiceSessionController, voiceRegistry } from "./sessionController";
import { describeApiVoiceError, micErrorFrom } from "./voiceErrors";
import type { VoiceUiError } from "./voiceErrors";
import { DEFAULT_LANGUAGE, selectableLanguages } from "./languages";
import type { LanguageCode } from "../../types/language";

/** Synthetic label only: no real user identity is sent. */
export const DEMO_PARTICIPANT_NAME = "RecoverAI Demo Participant";

/** Permission check from a click only: opens the mic once and releases it immediately. The SDK opens it again on join. */
async function checkMicrophone(): Promise<void> {
  const md = typeof navigator !== "undefined" ? navigator.mediaDevices : undefined;
  if (!md?.getUserMedia) throw Object.assign(new Error("unsupported"), { name: "NotSupportedError" });
  const stream = await md.getUserMedia({ audio: true });
  stream.getTracks().forEach((t) => t.stop());
}

export function VoiceReadinessDialog({ invoice, onClose }: { invoice: Invoice; onClose: () => void }) {
  const navigate = useNavigate();
  const busy = useRef(false);
  // One key per opened dialog: a retry after a timeout replays the same request instead of creating a second session.
  const idempotencyKey = useRef(crypto.randomUUID());
  const [step, setStep] = useState<"idle" | "mic" | "creating">("idle");
  const [error, setError] = useState<VoiceUiError | null>(null);
  const languageId = useId();
  // Options come from the backend's capability report. While it loads, or if it can't be loaded, only English
  // (the server default) is offered: nothing is shown as available unless the backend says so.
  const languagesQ = useApiQuery((signal) => getVoiceLanguages({ signal }), []);
  const options = useMemo(
    () => selectableLanguages(languagesQ.state.status === "success" ? languagesQ.state.data : null),
    [languagesQ.state],
  );
  const [chosen, setChosen] = useState<LanguageCode>(DEFAULT_LANGUAGE);
  const language: LanguageCode = options.some((o) => o.code === chosen) ? chosen : (options[0]?.code ?? DEFAULT_LANGUAGE);

  const start = async () => {
    if (busy.current) return;
    busy.current = true;
    let navigated = false;
    setError(null);
    try {
      setStep("mic");
      try {
        await checkMicrophone();
      } catch (e) {
        setError(e instanceof Error && e.name === "NotSupportedError" ? { kind: "mic_unsupported", title: "Microphone not supported", message: "This browser or connection doesn't allow microphone access. Use a current browser over HTTPS (or localhost).", retryable: false } : micErrorFrom(e));
        return;
      }
      setStep("creating");
      try {
        const { token, ...meta } = await createVoiceSession(
          { invoice_id: invoice.id, participant_name: DEMO_PARTICIPANT_NAME, ...(language !== DEFAULT_LANGUAGE ? { language_code: language } : {}) },
          idempotencyKey.current,
        );
        voiceRegistry.register(new VoiceSessionController({ ...meta, invoice_id: meta.invoice_id ?? invoice.id }, token));
        navigated = true;
        navigate(`/calls/${encodeURIComponent(meta.session_id)}`);
      } catch (e) {
        setError(describeApiVoiceError(toApiError(e)));
      }
    } finally {
      // After a successful hand-off the dialog is leaving; keep the guard so no second session can be created.
      if (!navigated) {
        busy.current = false;
        setStep("idle");
      }
    }
  };

  const balance = invoice.balance_due_paise;
  return (
    <ConfirmDialog
      open
      title="Start a browser voice session"
      message="This opens a voice conversation between you and the RecoverAI assistant in your browser. It does not place a phone call to the customer."
      confirmLabel={step === "mic" ? "Checking microphone…" : step === "creating" ? "Creating session…" : error ? (error.outcomeUnknown ? "Check and try again" : "Try again") : "Start session"}
      loading={step !== "idle"}
      onConfirm={() => void start()}
      onCancel={() => step === "idle" && onClose()}
    >
      <dl className="mt-4 space-y-1.5 rounded-md border border-line bg-page/60 p-3 text-sm">
        <div className="flex justify-between gap-4"><dt className="text-muted">Invoice</dt><dd className="font-medium">{invoice.invoice_number}</dd></div>
        <div className="flex justify-between gap-4"><dt className="text-muted">Outstanding</dt><dd className="font-medium tabular-nums">{balance === null || balance === undefined ? "—" : formatPaise(balance)}</dd></div>
        <div className="flex justify-between gap-4"><dt className="text-muted">Due date</dt><dd>{formatDate(invoice.due_date)}</dd></div>
      </dl>
      <div className="mt-3">
        <label htmlFor={languageId} className="flex items-center gap-2 text-sm font-medium"><Languages className="size-4 shrink-0 text-muted" aria-hidden="true" />Conversation language</label>
        <select
          id={languageId}
          value={language}
          disabled={step !== "idle"}
          onChange={(e) => setChosen(e.target.value as LanguageCode)}
          className="mt-1.5 w-full rounded-md border border-line bg-surface px-3 py-2 text-sm"
        >
          {options.map((o) => <option key={o.code} value={o.code}>{o.label}</option>)}
        </select>
        <p className="mt-1 text-xs text-muted">
          {languagesQ.state.status === "error"
            ? "Other languages couldn't be loaded, so English will be used."
            : "The language is fixed for the whole session and its transcript is saved in that language."}
        </p>
      </div>
      <p className="mt-3 flex items-start gap-2 text-sm text-muted"><Mic className="mt-0.5 size-4 shrink-0" aria-hidden="true" />Your browser will ask for microphone access when you continue. Only join if you're ready to speak.</p>
      {error && (
        <div role="alert" className="mt-3 rounded-md border border-danger/20 bg-danger-soft px-3 py-2 text-sm">
          <p className="font-medium text-danger">{error.title}</p>
          <p className="mt-0.5 text-ink">{error.message}</p>
        </div>
      )}
    </ConfirmDialog>
  );
}

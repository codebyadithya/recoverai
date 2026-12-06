import { useMemo, useRef, useState } from "react";
import { useApiQuery } from "../../hooks/useApiQuery";
import { getVoiceLanguages } from "../../lib/api";
import type { Invoice } from "../../types/invoice";
import { DEFAULT_LANGUAGE, selectableLanguages } from "../voice/languages";
import { OutboundCallConfirmDialog } from "./OutboundCallConfirmDialog";
import type { OutboundReadiness } from "./OutboundCallConfirmDialog";
import { OutboundCallStatusDialog } from "./OutboundCallStatusDialog";
import { getOutboundReadiness, placeOperatorCall } from "./outboundCallsApi";
import type { OutboundCall } from "./outboundCallTypes";
import { classifyDispatchError } from "./outboundDispatchErrors";
import type { DispatchFailure } from "./outboundDispatchErrors";
import { assessDestination } from "./destination";

function newKey(): string {
  return globalThis.crypto?.randomUUID?.() ?? `ui-${Date.now()}-${Math.random().toString(36).slice(2, 12)}`;
}

/** Browser dispatch: one idempotency key per dialog; token cleared the instant an attempt starts; no auto-retry. */
export function LiveOutboundCall({ invoice, onClose, onPlaced, pollMs }: { invoice: Invoice; onClose: () => void; onPlaced?: () => void; pollMs?: number }) {
  const dest = assessDestination(invoice);
  const valid = dest.state === "valid";
  const readinessQ = useApiQuery((signal) => (valid ? getOutboundReadiness(signal) : Promise.resolve(null)), [valid]);
  const langQ = useApiQuery((signal) => (valid ? getVoiceLanguages({ signal }) : Promise.resolve(null)), [valid]);
  const options = useMemo(() => selectableLanguages(langQ.state.status === "success" ? langQ.state.data : null), [langQ.state]);

  const [token, setToken] = useState("");
  const [language, setLanguage] = useState<string>(DEFAULT_LANGUAGE);
  const [submitting, setSubmitting] = useState(false);
  const [failure, setFailure] = useState<DispatchFailure | null>(null);
  const [placed, setPlaced] = useState<OutboundCall | null>(null);
  const key = useRef(newKey());
  const inflight = useRef(false);

  const readiness: OutboundReadiness = (() => {
    if (!valid) return { state: "unavailable", reason: "No call can be placed for this record." };
    const s = readinessQ.state;
    if (s.status === "loading") return { state: "unavailable", reason: "Checking outbound calling status…" };
    if (s.status === "error" || !s.data) return { state: "unavailable", reason: "Outbound calling status could not be loaded. No call can be placed." };
    const r = s.data;
    if (!r.outbound_enabled) return { state: "unavailable", reason: "Outbound calling is switched off on the server." };
    if (!r.operator_token_configured) return { state: "unavailable", reason: "Operator calling isn't configured on the server (no operator token set)." };
    if (!r.provider_settings_complete || !r.caller_id_configured || !r.caller_id || !r.ready) return { state: "unavailable", reason: "Outbound calling isn't fully configured on the server." };
    return { state: "ready", callerId: r.caller_id, recordingDisclosure: r.recording_disclosure_enabled ? "enabled" : "disabled" };
  })();

  const submit = async () => {
    if (inflight.current || !valid) return;
    inflight.current = true;
    const supplied = token;
    setToken(""); // cleared immediately: never kept after the attempt
    setSubmitting(true);
    setFailure(null);
    try {
      const res = await placeOperatorCall({ invoice_id: invoice.id, destination_number: dest.e164, confirm: true, language_code: language }, key.current, supplied);
      setPlaced(res);
      onPlaced?.();
    } catch (e) {
      const f = classifyDispatchError(e);
      setFailure(f);
      if (f.recordMayExist || f.reconcile) onPlaced?.();
    } finally {
      setSubmitting(false);
      inflight.current = false;
    }
  };

  if (placed) return <OutboundCallStatusDialog initial={placed} onClose={onClose} pollMs={pollMs} onUpdate={onPlaced} />;
  const notice = failure && (
    <div role="alert" className="rounded-md border border-danger/20 bg-danger-soft px-3 py-2.5 text-sm">
      <p>{failure.message}</p>
      {(failure.recordMayExist || failure.reconcile) && <a href="#outbound-calls" onClick={onClose} className="mt-1 inline-block font-medium text-brand hover:underline">View call history</a>}
    </div>
  );
  return (
    <OutboundCallConfirmDialog
      invoice={invoice}
      readiness={readiness}
      onConfirm={submit}
      submitting={submitting}
      onClose={onClose}
      operatorToken={{ value: token, onChange: setToken }}
      language={{ value: language, options, onChange: setLanguage }}
      notice={notice}
      locked={!!failure?.recordMayExist}
    />
  );
}

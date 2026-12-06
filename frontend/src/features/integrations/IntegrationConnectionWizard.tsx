import { useState } from "react";
import { ArrowLeft, ArrowRight, Check, CheckCircle2, Eye, Lock, PencilLine, ShieldCheck, TriangleAlert } from "lucide-react";
import { Link } from "react-router-dom";
import { Modal } from "../../components/ui/Modal";
import { Button } from "../../components/ui/Button";
import { DemoModeLabel } from "../../components/ui/DemoModeLabel";
import { formatPaise } from "../../lib/formatters";
import { cn } from "../../lib/utils";
import { INTEGRATIONS, ZOHO_DEMO_ORGS, ZOHO_FIELD_MAPPINGS, ZOHO_READ_SCOPES, ZOHO_SYNC_PREVIEW, ZOHO_WRITE_SCOPES } from "../demo/demoData";
import { IntegrationTile } from "./integrationStatus";

const STEPS = ["Connect", "Organisation", "Permissions", "Field mapping", "Preview", "Done"] as const;

export function PermissionReview() {
  return (
    <div className="grid gap-4 md:grid-cols-2">
      <section aria-label="Read access" className="rounded-xl border border-line p-4">
        <p className="flex items-center gap-2 text-sm font-semibold"><Eye className="size-4 text-brand" aria-hidden="true" />Read access</p>
        <ul className="mt-3 space-y-2.5">{ZOHO_READ_SCOPES.map((s) => <li key={s.label} className="flex gap-2 text-sm"><Check className="mt-0.5 size-4 shrink-0 text-success" aria-hidden="true" /><span><span className="font-medium">{s.label}</span><span className="block text-xs text-muted">{s.detail}</span></span></li>)}</ul>
      </section>
      <section aria-label="Approval-gated write-back" className="rounded-xl border border-warning/30 bg-warning-soft/40 p-4">
        <p className="flex items-center gap-2 text-sm font-semibold"><PencilLine className="size-4 text-warning" aria-hidden="true" />Write-back, only after approval</p>
        <ul className="mt-3 space-y-2.5">{ZOHO_WRITE_SCOPES.map((s) => <li key={s.label} className="flex gap-2 text-sm"><Lock className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden="true" /><span><span className="font-medium">{s.label}</span><span className="block text-xs text-muted">{s.detail}</span></span></li>)}</ul>
      </section>
      <p className="flex gap-2 rounded-xl bg-page px-4 py-3 text-sm md:col-span-2"><ShieldCheck className="mt-0.5 size-4 shrink-0 text-success" aria-hidden="true" />RecoverAI only proposes changes. Nothing is written to Zoho Books unless a person in your team approves it. In this demo no OAuth sign-in happens and nothing is read from or written to Zoho.</p>
    </div>
  );
}

export function FieldMappingPreview() {
  const review = ZOHO_FIELD_MAPPINGS.filter((m) => m.status === "review").length;
  return (
    <div>
      <div className="overflow-x-auto rounded-xl border border-line">
        <table className="w-full min-w-[520px] text-left text-sm">
          <thead className="bg-page/70 text-xs text-muted"><tr><th scope="col" className="px-4 py-2 font-medium">Zoho Books field</th><th aria-hidden="true" /><th scope="col" className="px-4 py-2 font-medium">RecoverAI field</th><th scope="col" className="px-4 py-2 font-medium">Sample value</th><th scope="col" className="px-4 py-2 font-medium">Status</th></tr></thead>
          <tbody className="divide-y divide-line">
            {ZOHO_FIELD_MAPPINGS.map((m) => (
              <tr key={m.source}>
                <td className="px-4 py-2.5 font-mono text-xs">{m.source}</td>
                <td aria-hidden="true" className="text-muted"><ArrowRight className="size-3.5" /></td>
                <td className="px-4 py-2.5 font-medium">{m.target}</td>
                <td className="px-4 py-2.5 text-muted">{m.sample}</td>
                <td className="px-4 py-2.5">{m.status === "mapped" ? <span className="inline-flex items-center gap-1 text-xs font-medium text-success"><CheckCircle2 className="size-3.5" aria-hidden="true" />Mapped</span> : <span className="inline-flex items-center gap-1 text-xs font-medium text-warning"><TriangleAlert className="size-3.5" aria-hidden="true" />Check</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p role="status" className="mt-3 flex items-center gap-2 text-sm"><CheckCircle2 className="size-4 text-success" aria-hidden="true" />Validation passed: all required fields are mapped.{review > 0 && <span className="text-muted"> {review} optional field uses the first contact person; confirm it after connecting.</span>}</p>
    </div>
  );
}

export function SyncSummary() {
  const s = ZOHO_SYNC_PREVIEW;
  const items = [["Total invoices", s.totalInvoices], ["Customers identified", s.customers], ["Overdue invoices", s.overdue], ["Partially paid", s.partiallyPaid], ["Fully paid", s.fullyPaid]] as const;
  return (
    <div>
      <div className="mb-3 flex items-center gap-2"><DemoModeLabel>Sample Data</DemoModeLabel><span className="text-xs text-muted">Preview of what a sync would bring in. Nothing is imported.</span></div>
      <dl className="grid grid-cols-2 gap-3 sm:grid-cols-3">
        {items.map(([l, n]) => <div key={l} className="rounded-xl border border-line p-3"><dt className="text-xs text-muted">{l}</dt><dd className="mt-0.5 text-xl font-semibold tabular-nums">{new Intl.NumberFormat("en-IN").format(n)}</dd></div>)}
        <div className="rounded-xl border border-brand/25 bg-brand-soft/50 p-3"><dt className="text-xs text-muted">Outstanding (sample)</dt><dd className="mt-0.5 text-xl font-semibold tabular-nums">{formatPaise(s.outstandingPaise)}</dd></div>
      </dl>
    </div>
  );
}

/** Six-step Zoho Books connection walkthrough. Frontend demonstration only: no OAuth, no network calls. */
export function IntegrationConnectionWizard({ onClose, onComplete }: { onClose: () => void; onComplete: (orgName: string) => void }) {
  const def = INTEGRATIONS.find((i) => i.id === "zoho-books")!;
  const [step, setStep] = useState(0);
  const [orgId, setOrgId] = useState<string | null>(null);
  const [permAck, setPermAck] = useState(false);
  const org = ZOHO_DEMO_ORGS.find((o) => o.id === orgId) ?? null;
  const canNext = step === 1 ? !!org : step === 2 ? permAck : true;
  const next = () => {
    if (!canNext) return;
    if (step === 4 && org) onComplete(org.name);
    setStep((s) => Math.min(s + 1, STEPS.length - 1));
  };

  return (
    <Modal size="xl" onClose={onClose} leading={<IntegrationTile def={def} />} title={step === 5 ? "Your accounting workflow is ready for RecoverAI." : "Connect your Zoho Books account"}
      description={<span className="flex flex-wrap items-center gap-2"><DemoModeLabel>Demo Preview</DemoModeLabel><span>Interactive walkthrough with sample data. No real Zoho sign-in takes place.</span></span>}
      footer={step === 5 ? (
        <><Link to="/monitoring" onClick={onClose}><Button variant="outline">Open overdue monitoring</Button></Link><Button onClick={onClose}>Done</Button></>
      ) : (
        <>
          <span className="text-xs text-muted sm:mr-auto">Step {step + 1} of {STEPS.length}</span>
          {step > 0 ? <Button variant="outline" icon={<ArrowLeft className="size-4" aria-hidden="true" />} onClick={() => setStep(step - 1)}>Back</Button> : <Button variant="outline" onClick={onClose}>Cancel</Button>}
          <Button onClick={next} disabled={!canNext}>{step === 0 ? "Connect Zoho Books (Demo)" : step === 4 ? "Finish demo connection" : "Continue"}</Button>
        </>
      )}>
      <ol aria-label="Connection steps" className="mb-5 flex flex-wrap gap-x-1 gap-y-2">
        {STEPS.map((s, i) => (
          <li key={s} aria-current={i === step ? "step" : undefined} className={cn("flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium", i === step ? "bg-brand text-white" : i < step ? "bg-success-soft text-success" : "bg-page text-muted")}>
            {i < step ? <Check className="size-3" aria-hidden="true" /> : <span aria-hidden="true">{i + 1}</span>}{s}
          </li>
        ))}
      </ol>

      {step === 0 && (
        <div className="space-y-4">
          <p className="text-[15px]">Bring your existing invoices, customers, payments and receivables into RecoverAI. Keep Zoho Books as your accounting source of truth.</p>
          <ul className="grid gap-3 sm:grid-cols-3">
            {[["No duplicate entry", "Invoices arrive from Zoho, not retyped."], ["No second ledger", "Zoho Books stays the system of record."], ["Approval-first", "Write-back only after human approval."]].map(([t, d]) => (
              <li key={t} className="rounded-xl border border-line p-3"><p className="text-sm font-semibold">{t}</p><p className="mt-0.5 text-xs text-muted">{d}</p></li>
            ))}
          </ul>
        </div>
      )}

      {step === 1 && (
        <fieldset>
          <legend className="mb-3 text-sm font-medium">Choose the organisation to connect <span className="font-normal text-muted">(sample organisations)</span></legend>
          <div className="space-y-2">
            {ZOHO_DEMO_ORGS.map((o) => (
              <label key={o.id} className={cn("flex cursor-pointer items-center gap-3 rounded-xl border p-3.5 transition-colors", orgId === o.id ? "border-brand bg-brand-soft/40" : "border-line hover:bg-page")}>
                <input type="radio" name="zoho-org" value={o.id} checked={orgId === o.id} onChange={() => setOrgId(o.id)} className="size-4 accent-brand" />
                <span className="min-w-0 flex-1"><span className="block text-sm font-medium">{o.name}</span><span className="block text-xs text-muted">{o.country} · {o.currency} · {o.invoices} invoices</span></span>
                <span className="text-right text-xs text-muted"><span className="block font-mono">{o.id}</span><span>Sample ID</span></span>
              </label>
            ))}
          </div>
        </fieldset>
      )}

      {step === 2 && (
        <div className="space-y-4">
          <PermissionReview />
          <label className="flex items-start gap-3 text-sm"><input type="checkbox" checked={permAck} onChange={(e) => setPermAck(e.target.checked)} className="mt-0.5 size-4 accent-brand" />I understand RecoverAI reads this data and that any write-back requires approval by my team.</label>
        </div>
      )}

      {step === 3 && <FieldMappingPreview />}
      {step === 4 && <SyncSummary />}

      {step === 5 && (
        <div className="space-y-4">
          <div className="flex items-center gap-3 rounded-xl border border-success/25 bg-success-soft px-4 py-3">
            <CheckCircle2 className="size-6 text-success" aria-hidden="true" />
            <p className="text-sm"><span className="font-semibold">Demo connection created for {org?.name}.</span> <span className="text-muted">Sample data only: no Zoho account was accessed.</span></p>
          </div>
          <ul className="grid gap-2 sm:grid-cols-2">
            {["Accounting data is represented in RecoverAI", "Invoices can be monitored", "Overdue patterns can be identified", "Resolution workflows can be initiated", "Human review remains in control"].map((t) => (
              <li key={t} className="flex items-center gap-2 text-sm"><Check className="size-4 text-success" aria-hidden="true" />{t}</li>
            ))}
          </ul>
        </div>
      )}
    </Modal>
  );
}

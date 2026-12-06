import { useId, useState } from "react";
import { AlertTriangle, CheckCircle2, CircleHelp, FileCheck2, Lock, Scale, Send, XCircle } from "lucide-react";
import { Badge } from "../../components/ui/Badge";
import type { BadgeVariant } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Modal } from "../../components/ui/Modal";
import { DemoModeLabel } from "../../components/ui/DemoModeLabel";
import { formatDate, formatPaise, formatTimestamp } from "../../lib/formatters";
import { cn } from "../../lib/utils";
import { MSME_CHECKLIST } from "../demo/demoData";
import type { ChecklistId, ChecklistValue, MsmeDemoCase } from "../demo/demoData";
import type { MsmeCaseState, MsmeStatus } from "../demo/demoStore";

export const STATUS_META: Record<MsmeStatus, { label: string; variant: BadgeVariant }> = {
  POTENTIAL_CANDIDATE: { label: "Potential Candidate", variant: "default" },
  ELIGIBILITY_REVIEW: { label: "Eligibility Review Required", variant: "warning" },
  AWAITING_APPROVAL: { label: "Awaiting Approval", variant: "info" },
  DRAFT_READY: { label: "Draft Package Ready", variant: "success" },
};

export function EscalationStatus({ status }: { status: MsmeStatus }) {
  return (
    <span className="inline-flex flex-wrap gap-1.5">
      <Badge variant={STATUS_META[status].variant}>{STATUS_META[status].label}</Badge>
      {status === "DRAFT_READY" && <Badge variant="default" title="No live MSME Samadhaan integration exists">Submission Not Connected</Badge>}
    </span>
  );
}

const VALUE_META: Record<ChecklistValue, { label: string; icon: typeof CheckCircle2; cls: string }> = {
  verified: { label: "Data verified", icon: CheckCircle2, cls: "text-success" },
  missing: { label: "Data missing", icon: XCircle, cls: "text-danger" },
  manual: { label: "Manual legal/finance validation required", icon: Scale, cls: "text-warning" },
  unreviewed: { label: "Not reviewed", icon: CircleHelp, cls: "text-muted" },
};

export function checklistSummary(checklist: Record<ChecklistId, ChecklistValue>) {
  const vals = Object.values(checklist);
  return { verified: vals.filter((v) => v === "verified").length, missing: vals.filter((v) => v === "missing").length, manual: vals.filter((v) => v === "manual").length, unreviewed: vals.filter((v) => v === "unreviewed").length, total: vals.length };
}

export function MSMEEligibilityChecklist({ checklist, onChange, readOnly }: { checklist: Record<ChecklistId, ChecklistValue>; onChange?: (id: ChecklistId, v: ChecklistValue) => void; readOnly?: boolean }) {
  const base = useId();
  return (
    <ol className="divide-y divide-line rounded-xl border border-line">
      {MSME_CHECKLIST.map((item, i) => {
        const v = checklist[item.id];
        const M = VALUE_META[v];
        return (
          <li key={item.id} className={cn("flex flex-col gap-2 px-4 py-3 sm:flex-row sm:items-center sm:justify-between", v === "missing" && "bg-danger-soft/40")}>
            <p className="flex gap-2.5 text-sm"><span className="w-5 shrink-0 text-right tabular-nums text-muted">{i + 1}.</span><span>{item.label}?</span></p>
            {readOnly || !onChange ? (
              <span className={cn("flex shrink-0 items-center gap-1.5 text-xs font-medium", M.cls)}><M.icon className="size-4" aria-hidden="true" />{M.label}</span>
            ) : (
              <label className="flex shrink-0 items-center gap-2 text-xs">
                <M.icon className={cn("size-4", M.cls)} aria-hidden="true" />
                <span className="sr-only">Review result for item {i + 1}</span>
                <select id={`${base}-${item.id}`} value={v} onChange={(e) => onChange(item.id, e.target.value as ChecklistValue)} className="h-8 rounded-lg border border-line bg-card px-2 text-xs">
                  <option value="unreviewed">Not reviewed</option>
                  <option value="verified">Data verified</option>
                  <option value="missing">Data missing</option>
                  <option value="manual">Manual legal/finance validation required</option>
                </select>
              </label>
            )}
          </li>
        );
      })}
    </ol>
  );
}

function Facts({ c }: { c: MsmeDemoCase }) {
  return (
    <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
      {([["Invoice", c.invoiceNumber], ["Buyer", c.buyer], ["Invoice date", formatDate(c.invoiceDate)], ["Due date", formatDate(c.dueDate)], ["Days overdue", String(c.daysOverdue)], ["Invoice amount", formatPaise(c.invoiceAmountPaise)], ["Outstanding (per records)", formatPaise(c.outstandingPaise)], ["Udyam", c.udyam ?? "Not on file"]] as const).map(([l, v]) => (
        <div key={l} className="min-w-0"><dt className="text-xs text-muted">{l}</dt><dd className="truncate font-medium" title={v}>{v}</dd></div>
      ))}
    </dl>
  );
}

/** Explicit human approval of package PREPARATION only. Never submits anything. */
export function FilingApprovalDialog({ c, state, onApprove, onClose }: { c: MsmeDemoCase; state: MsmeCaseState; onApprove: (name: string) => void; onClose: () => void }) {
  const [name, setName] = useState("");
  const [ack, setAck] = useState(false);
  const nameId = useId();
  const s = checklistSummary(state.checklist);
  const ok = ack && name.trim().length >= 2;
  return (
    <Modal size="xl" title="Approve preparation of filing package" onClose={onClose} leading={<span className="flex size-10 items-center justify-center rounded-xl bg-warning-soft text-warning"><Scale className="size-5" aria-hidden="true" /></span>}
      description={<span className="flex flex-wrap items-center gap-2"><DemoModeLabel>Demo Preview</DemoModeLabel>Synthetic case. Approval here prepares a draft only.</span>}
      footer={<><Button variant="outline" onClick={onClose}>Cancel</Button><Button disabled={!ok} icon={<FileCheck2 className="size-4" aria-hidden="true" />} onClick={() => ok && onApprove(name.trim())}>Approve preparation of filing package</Button></>}>
      <div className="space-y-5">
        <Facts c={c} />
        <section aria-label="Evidence checklist">
          <h3 className="mb-2">Evidence</h3>
          <ul className="flex flex-wrap gap-2">{c.evidence.map((e) => <li key={e.label}><Badge variant={e.available ? "success" : "danger"}>{e.label}: {e.available ? "available" : "missing"}</Badge></li>)}</ul>
        </section>
        <section aria-label="Eligibility review result">
          <h3 className="mb-2">Eligibility review result</h3>
          <p className="mb-2 text-sm text-muted">{s.verified} verified · {s.manual} need manual legal/finance validation · {s.missing} missing</p>
          <MSMEEligibilityChecklist checklist={state.checklist} readOnly />
        </section>
        <div className="rounded-xl border border-warning/30 bg-warning-soft/50 px-4 py-3 text-sm">
          <p className="font-semibold">What approval means</p>
          <ul className="mt-1 list-disc space-y-0.5 pl-5">
            <li>RecoverAI will assemble a <strong>draft</strong> package from the records above for your team to check.</li>
            <li>It is <strong>not</strong> a determination of eligibility, a legal claim amount or an interest calculation.</li>
            <li>Nothing is submitted to the MSME Samadhaan portal. Any filing must go through a separately authorised process.</li>
          </ul>
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          <div><label htmlFor={nameId} className="text-sm font-medium">Approver name</label><input id={nameId} value={name} onChange={(e) => setName(e.target.value)} maxLength={120} autoComplete="name" className="mt-1 h-10 w-full rounded-[10px] border border-line px-3 text-sm" /></div>
          <label className="flex items-start gap-2.5 self-end text-sm"><input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} className="mt-0.5 size-4 accent-brand" />I have reviewed the evidence and authorise preparation of a draft package only.</label>
        </div>
      </div>
    </Modal>
  );
}

export function FilingPackagePreview({ c, state, onClose }: { c: MsmeDemoCase; state: MsmeCaseState; onClose: () => void }) {
  return (
    <Modal size="xl" title={`Draft filing package · ${c.invoiceNumber}`} onClose={onClose} leading={<span className="flex size-10 items-center justify-center rounded-xl bg-success-soft text-success"><FileCheck2 className="size-5" aria-hidden="true" /></span>}
      footer={<><span className="flex items-center gap-1.5 text-xs text-muted sm:mr-auto"><Lock className="size-3.5" aria-hidden="true" />MSME Samadhaan portal integration is not connected.</span><Button variant="outline" onClick={onClose}>Close</Button><Button disabled icon={<Send className="size-4" aria-hidden="true" />} title="Live portal submission is not connected">Submit to portal (not connected)</Button></>}>
      <div className="space-y-5">
        <p role="note" className="flex items-start gap-2 rounded-xl border-2 border-dashed border-[#c9b8f5] bg-[#f7f4ff] px-4 py-3 text-sm font-semibold text-[#3b2a7a]"><AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden="true" />Demo preview — no information has been submitted to the MSME Samadhaan portal.</p>
        <section><h3 className="mb-2">Business information</h3><dl className="grid gap-2 text-sm sm:grid-cols-2"><div><dt className="text-xs text-muted">Supplier (claimant)</dt><dd className="font-medium">Sahyadri Test Supplies Pvt. Ltd. (sample)</dd></div><div><dt className="text-xs text-muted">Udyam registration</dt><dd className="font-medium">{c.udyam ?? "Not on file — required before any filing"}</dd></div><div><dt className="text-xs text-muted">Classification (as recorded)</dt><dd className="font-medium">{c.udyamCategory ?? "Not on file"}</dd></div><div><dt className="text-xs text-muted">Buyer</dt><dd className="font-medium">{c.buyer}</dd></div></dl></section>
        <section><h3 className="mb-2">Invoice summary</h3><Facts c={c} /><p className="mt-2 text-sm">Amount outstanding per records: <strong className="tabular-nums">{formatPaise(c.outstandingPaise)}</strong> <span className="text-muted">(principal only; no interest or claim amount is calculated).</span></p></section>
        <section><h3 className="mb-2">Supporting documents</h3><ul className="space-y-1 text-sm">{c.evidence.map((e) => <li key={e.label} className="flex items-center gap-2">{e.available ? <CheckCircle2 className="size-4 text-success" aria-hidden="true" /> : <XCircle className="size-4 text-danger" aria-hidden="true" />}{e.label}{!e.available && <span className="text-xs text-danger">missing</span>}</li>)}</ul></section>
        <section><h3 className="mb-2">Communication history</h3><ol className="space-y-1.5 border-l-2 border-line pl-4 text-sm">{c.communications.map((m) => <li key={m.date + m.text}><span className="mr-2 text-xs tabular-nums text-muted">{formatDate(m.date)}</span>{m.text}</li>)}</ol></section>
        <section><h3 className="mb-2">Review notes</h3><p className="whitespace-pre-wrap rounded-xl bg-page px-4 py-3 text-sm">{state.notes || "No review notes recorded."}</p><p className="mt-2 text-xs text-muted">Preparation approved by {state.approvedBy ?? "—"}{state.approvedAt ? ` on ${formatTimestamp(state.approvedAt)}` : ""}.</p></section>
      </div>
    </Modal>
  );
}

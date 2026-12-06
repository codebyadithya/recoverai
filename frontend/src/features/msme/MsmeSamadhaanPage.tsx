import { useId, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, Eye, FileCheck2, Gavel, ShieldCheck } from "lucide-react";
import { PageContainer } from "../../components/ui/PageContainer";
import { PageHeader } from "../../components/layout/PageHeader";
import { Card } from "../../components/ui/Card";
import { Button } from "../../components/ui/Button";
import { DemoBanner } from "../../components/ui/DemoModeLabel";
import { WorkflowTimeline } from "../../components/ui/WorkflowTimeline";
import type { WorkflowStep } from "../../components/ui/WorkflowTimeline";
import { formatDate, formatPaise } from "../../lib/formatters";
import { cn } from "../../lib/utils";
import { MSME_DEMO_CASES } from "../demo/demoData";
import type { MsmeDemoCase } from "../demo/demoData";
import { useDemo } from "../demo/demoStore";
import type { MsmeCaseState, MsmeStatus } from "../demo/demoStore";
import { EscalationStatus, FilingApprovalDialog, FilingPackagePreview, MSMEEligibilityChecklist, checklistSummary } from "./msmeComponents";

const ORDER: MsmeStatus[] = ["POTENTIAL_CANDIDATE", "ELIGIBILITY_REVIEW", "AWAITING_APPROVAL", "DRAFT_READY"];

function stepsFor(status: MsmeStatus): WorkflowStep[] {
  const idx = ORDER.indexOf(status);
  const st = (doneAt: number, currentAt: number): WorkflowStep["state"] => (idx >= doneAt ? "done" : idx === currentAt ? "current" : "upcoming");
  return [
    { label: "Long-overdue invoice identified", state: "done" },
    { label: "Eligibility review", state: st(2, 1) },
    { label: "Evidence collection", state: st(2, 1) },
    { label: "Finance/user review", state: st(3, 2) },
    { label: "Explicit approval", state: st(3, 2) },
    { label: "Draft filing package preview", state: idx === 3 ? "current" : "upcoming" },
    { label: "External submission", detail: "Separately authorised process only", state: "upcoming" },
  ];
}

function CaseDetail({ c, st, onUpdate, onApproveOpen, onPreview }: { c: MsmeDemoCase; st: MsmeCaseState; onUpdate: (p: Partial<MsmeCaseState>) => void; onApproveOpen: () => void; onPreview: () => void }) {
  const notesId = useId();
  const s = checklistSummary(st.checklist);
  const editable = st.status === "ELIGIBILITY_REVIEW";
  const canSend = editable && s.unreviewed === 0 && s.missing === 0;
  return (
    <Card title={<span className="flex flex-wrap items-center gap-2">{c.buyer} <EscalationStatus status={st.status} /></span>} description={`${c.invoiceNumber} · ${c.daysOverdue} days overdue · ${formatPaise(c.outstandingPaise)} outstanding`}>
      <WorkflowTimeline label="Escalation workflow" steps={stepsFor(st.status)} className="mb-5" />
      {st.status === "POTENTIAL_CANDIDATE" && (
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-xl bg-page px-4 py-3 text-sm">
          <p>Overdue status alone does not make a case eligible. Start a structured review to check classification, evidence and terms.</p>
          <Button size="sm" onClick={() => onUpdate({ status: "ELIGIBILITY_REVIEW" })}>Start eligibility review</Button>
        </div>
      )}
      <div className="grid gap-5 lg:grid-cols-5">
        <div className="lg:col-span-3">
          <h3 className="mb-2">Eligibility review checklist</h3>
          <MSMEEligibilityChecklist checklist={st.checklist} readOnly={!editable} onChange={(id, v) => onUpdate({ checklist: { ...st.checklist, [id]: v } })} />
          <p className="mt-2 text-xs text-muted">{s.verified} verified · {s.manual} manual validation · {s.missing} missing · {s.unreviewed} not reviewed</p>
        </div>
        <div className="space-y-4 lg:col-span-2">
          <section aria-label="Evidence availability"><h3 className="mb-2">Evidence</h3><ul className="space-y-1.5 text-sm">{c.evidence.map((e) => <li key={e.label} className="flex justify-between gap-2"><span>{e.label}</span><span className={e.available ? "text-success" : "font-medium text-danger"}>{e.available ? "Available" : "Missing"}</span></li>)}</ul></section>
          <section aria-label="Communication history"><h3 className="mb-2">Communications</h3><ol className="space-y-1.5 text-sm">{c.communications.map((m) => <li key={m.date + m.text}><span className="mr-2 text-xs tabular-nums text-muted">{formatDate(m.date)}</span>{m.text}</li>)}</ol></section>
          <div><label htmlFor={notesId} className="text-sm font-medium">Review notes</label><textarea id={notesId} value={st.notes} readOnly={!editable} onChange={(e) => onUpdate({ notes: e.target.value.slice(0, 2000) })} rows={3} className="mt-1 w-full rounded-[10px] border border-line px-3 py-2 text-sm read-only:bg-page" /></div>
        </div>
      </div>
      <div className="mt-5 flex flex-wrap items-center gap-2 border-t border-line pt-4">
        {editable && <Button disabled={!canSend} onClick={() => onUpdate({ status: "AWAITING_APPROVAL" })}>Send for approval</Button>}
        {editable && !canSend && <span className="text-xs text-muted">{s.missing > 0 ? "Resolve missing items before sending for approval." : "Review every checklist item first."}</span>}
        {st.status === "AWAITING_APPROVAL" && <><Button icon={<ShieldCheck className="size-4" aria-hidden="true" />} onClick={onApproveOpen}>Review and approve</Button><Button variant="outline" onClick={() => onUpdate({ status: "ELIGIBILITY_REVIEW" })}>Return to review</Button></>}
        {st.status === "DRAFT_READY" && <><Button icon={<Eye className="size-4" aria-hidden="true" />} onClick={onPreview}>Preview draft package</Button><Button variant="outline" disabled title="MSME Samadhaan portal integration is not connected">Submit to portal (not connected)</Button></>}
      </div>
    </Card>
  );
}

export function MsmeSamadhaanPage() {
  const demo = useDemo();
  const threshold = demo.rules.msmeReviewAfterDays;
  const queue = MSME_DEMO_CASES.filter((c) => c.daysOverdue >= threshold);
  const below = MSME_DEMO_CASES.length - queue.length;
  const [selected, setSelected] = useState<string | null>(queue[0]?.id ?? null);
  const [dialog, setDialog] = useState<"approve" | "preview" | null>(null);
  const sel = queue.find((c) => c.id === selected) ?? null;
  const selState = sel ? demo.msme[sel.id] : undefined;
  const statusCount = (s: MsmeStatus) => queue.filter((c) => demo.msme[c.id]?.status === s).length;

  return (
    <PageContainer>
      <PageHeader title="MSME Samadhaan" description="Identify eligible long-overdue cases and help finance teams prepare for formal escalation — with a person approving every step." />
      <DemoBanner>Synthetic cases and a simulated package. RecoverAI never files claims or submits anything to a government portal; the live MSME Samadhaan integration is not connected.</DemoBanner>

      <section aria-label="Escalation overview" className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
        {([["Long-overdue invoices", queue.length, `≥ ${threshold} days (internal threshold)`], ["Eligibility review required", statusCount("ELIGIBILITY_REVIEW") + statusCount("POTENTIAL_CANDIDATE"), "Not yet reviewed"], ["Awaiting approval", statusCount("AWAITING_APPROVAL"), "Needs a named approver"], ["Draft packages", statusCount("DRAFT_READY"), "Prepared, not submitted"], ["Cases reviewed", statusCount("AWAITING_APPROVAL") + statusCount("DRAFT_READY"), "Checklist complete"]] as const).map(([l, n, d]) => (
          <div key={l} className="rounded-[var(--radius-card)] border border-line bg-card p-4 shadow-card"><p className="text-xs font-medium uppercase tracking-wide text-muted">{l}</p><p className="mt-1 text-2xl font-semibold tabular-nums">{n}</p><p className="text-xs text-muted">{d}</p></div>
        ))}
      </section>

      <Card title="Review queue" description="Cases past the configured long-overdue threshold. Being overdue does not make a case eligible."
        action={<Link to="/monitoring" className="inline-flex items-center gap-1 text-xs font-medium text-brand hover:underline">Threshold: {threshold} days <ArrowRight className="size-3.5" aria-hidden="true" /></Link>}>
        {queue.length === 0 ? <p className="text-sm text-muted">No demo cases exceed the {threshold}-day threshold.</p> : (
          <div className="-mx-5 -mb-5 overflow-x-auto">
            <table className="w-full min-w-[980px] text-left text-sm">
              <thead className="bg-page/70 text-xs text-muted"><tr>{["Business", "Invoice", "Invoice date", "Due date", "Days overdue", "Outstanding", "MSME / Udyam", "Evidence", "Review status", ""].map((h, i) => <th key={i} scope="col" className="px-4 py-2.5 font-medium">{h}</th>)}</tr></thead>
              <tbody className="divide-y divide-line">
                {queue.map((c) => {
                  const st = demo.msme[c.id]!;
                  const ev = c.evidence.filter((e) => e.available).length;
                  return (
                    <tr key={c.id} className={cn("hover:bg-page/50", selected === c.id && "bg-brand-soft/40")}>
                      <td className="px-4 py-3 font-medium">{c.buyer}</td>
                      <td className="px-4 py-3 font-mono text-xs">{c.invoiceNumber}</td>
                      <td className="px-4 py-3 tabular-nums">{formatDate(c.invoiceDate)}</td>
                      <td className="px-4 py-3 tabular-nums">{formatDate(c.dueDate)}</td>
                      <td className="px-4 py-3 tabular-nums">{c.daysOverdue}</td>
                      <td className="px-4 py-3 font-semibold tabular-nums">{formatPaise(c.outstandingPaise)}</td>
                      <td className="px-4 py-3 text-xs">{c.udyam ? <><span className="block">{c.udyamCategory}</span><span className="text-muted">{c.udyam}</span></> : <span className="font-medium text-danger">Not on file</span>}</td>
                      <td className="px-4 py-3 text-xs">{ev}/{c.evidence.length} available</td>
                      <td className="px-4 py-3"><EscalationStatus status={st.status} /></td>
                      <td className="px-4 py-3"><Button size="sm" variant={selected === c.id ? "secondary" : "outline"} onClick={() => setSelected(c.id)} aria-label={`Open case ${c.invoiceNumber}`}>Open</Button></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        {below > 0 && <p className="mt-6 text-xs text-muted">{below} other demo case{below > 1 ? "s are" : " is"} below the threshold and not queued.</p>}
      </Card>

      {sel && selState ? (
        <CaseDetail c={sel} st={selState} onUpdate={(p) => demo.updateCase(sel.id, p)} onApproveOpen={() => setDialog("approve")} onPreview={() => setDialog("preview")} />
      ) : queue.length > 0 && <p className="flex items-center gap-2 text-sm text-muted"><Gavel className="size-4" aria-hidden="true" />Open a case to review it.</p>}

      {dialog === "approve" && sel && selState && (
        <FilingApprovalDialog c={sel} state={selState} onClose={() => setDialog(null)} onApprove={(name) => { demo.updateCase(sel.id, { status: "DRAFT_READY", approvedBy: name, approvedAt: new Date().toISOString() }); setDialog("preview"); }} />
      )}
      {dialog === "preview" && sel && selState && <FilingPackagePreview c={sel} state={selState} onClose={() => setDialog(null)} />}
      <p className="flex items-center gap-1.5 text-xs text-muted"><FileCheck2 className="size-3.5" aria-hidden="true" />Statutory eligibility, timelines and amounts must be confirmed by an authorised person. RecoverAI does not calculate interest or claim values.</p>
    </PageContainer>
  );
}

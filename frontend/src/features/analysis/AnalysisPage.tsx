import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { AudioLines, Search } from "lucide-react";
import { PageContainer } from "../../components/ui/PageContainer";
import { PageHeader } from "../../components/layout/PageHeader";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { WorkflowTimeline } from "../../components/ui/WorkflowTimeline";

const END_TO_END = ["Accounting integration", "Invoice synchronisation", "Overdue monitoring", "AI blocker detection", "Customer follow-up", "Evidence capture", "Human review", "Resolution task", "Long-overdue escalation", "MSME filing preparation approval"];

/** No analysis-list endpoint exists, so this page links to where analyses start and opens one by reference. */
export function AnalysisPage() {
  const navigate = useNavigate();
  const [ref, setRef] = useState("");
  return (
    <PageContainer>
      <PageHeader title="Resolution Center" description="Understand why an invoice is delayed, with evidence from the customer conversation. Recommendations stay proposals until a person approves them." />
      <Card title="End-to-end resolution workflow" description="Where AI analysis sits in the receivables journey. Human review gates every action.">
        <div className="overflow-x-auto pb-1"><WorkflowTimeline label="End-to-end resolution workflow" className="min-w-[980px]" steps={END_TO_END.map((label, i) => ({ label, state: i === 3 ? "current" : i < 3 ? "done" : "upcoming" }))} /></div>
        <p className="mt-3 text-xs text-muted">Steps 1 and 10 are demonstration experiences (see Integrations and MSME Samadhaan). Steps 3–8 run on real backend data.</p>
      </Card>
      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Analyse a conversation" description="Analysis starts from an ended voice session.">
          <p className="text-sm text-muted">Hold a browser voice session from an invoice, end it, then choose <strong className="text-ink">Analyse Conversation</strong> on the session page. The result is saved and shown here with its supporting evidence.</p>
          <div className="mt-4 flex flex-wrap gap-3">
            <Link to="/invoices"><Button icon={<AudioLines className="size-4" aria-hidden="true" />}>Choose an invoice</Button></Link>
            <Link to="/calls"><Button variant="outline">About voice sessions</Button></Link>
          </div>
        </Card>
        <Card title="Open an analysis" description="Enter an analysis reference to view its saved result.">
          <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); if (ref.trim()) navigate(`/analysis/${encodeURIComponent(ref.trim())}`); }}>
            <div className="relative flex-1">
              <label htmlFor="analysis-ref" className="sr-only">Analysis reference</label>
              <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted" aria-hidden="true" />
              <input id="analysis-ref" value={ref} onChange={(e) => setRef(e.target.value)} placeholder="Analysis reference" className="h-10 w-full rounded-md border border-line bg-card pl-9 pr-3 text-sm" />
            </div>
            <Button type="submit" disabled={!ref.trim()}>Open</Button>
          </form>
        </Card>
      </div>
    </PageContainer>
  );
}

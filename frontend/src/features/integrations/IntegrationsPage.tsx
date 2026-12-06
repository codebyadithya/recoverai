import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { ArrowRight, Boxes, GitMerge, ShieldCheck } from "lucide-react";
import { PageContainer } from "../../components/ui/PageContainer";
import { PageHeader } from "../../components/layout/PageHeader";
import { DemoBanner } from "../../components/ui/DemoModeLabel";
import { INTEGRATIONS } from "../demo/demoData";
import { useDemo } from "../demo/demoStore";
import { IntegrationCard } from "./IntegrationCard";
import { IntegrationConnectionWizard } from "./IntegrationConnectionWizard";

export function IntegrationsPage() {
  const demo = useDemo();
  const navigate = useNavigate();
  const [wizard, setWizard] = useState(false);
  const featured = INTEGRATIONS.find((i) => i.featured)!;
  const others = INTEGRATIONS.filter((i) => !i.featured);
  return (
    <PageContainer>
      <PageHeader title="Integrations" description="Do not replace your accounting software. Connect RecoverAI to the system you already use." />
      <DemoBanner>Accounting connectors are shown as interactive previews. CSV import is the only live data source today; Zoho Books uses sample data and never signs in to Zoho.</DemoBanner>

      <section aria-label="Why connectors" className="grid gap-4 md:grid-cols-3">
        {[[GitMerge, "Don't replace the system. Fix the gap.", "RecoverAI sits on top of your ledger as one receivables-resolution layer."], [Boxes, "No second ledger", "Your accounting software stays the source of truth. No duplicate invoice entry."], [ShieldCheck, "Approval-first", "Any write-back is proposed by RecoverAI and applied only after human approval."]].map(([Icon, t, d]) => {
          const I = Icon as typeof GitMerge;
          return <div key={t as string} className="flex gap-3 rounded-[var(--radius-card)] border border-line bg-card p-4 shadow-card"><span className="flex size-9 shrink-0 items-center justify-center rounded-xl bg-accent-soft text-accent"><I className="size-[18px]" aria-hidden="true" /></span><div><p className="text-sm font-semibold">{t as string}</p><p className="mt-0.5 text-xs text-muted">{d as string}</p></div></div>;
        })}
      </section>

      <div className="grid gap-6 lg:grid-cols-5">
        <div className="lg:col-span-2">
          <IntegrationCard def={featured} state={demo.integrations[featured.id]} onConnect={() => setWizard(true)} onDisconnect={() => demo.disconnectIntegration(featured.id)} />
        </div>
        <div className="flex flex-col justify-center rounded-[var(--radius-card)] border border-line bg-card p-5 shadow-card lg:col-span-3">
          <p className="text-xs font-semibold uppercase tracking-wide text-muted">How a connection works</p>
          <ol className="mt-3 grid gap-3 sm:grid-cols-3">
            {["Select organisation", "Review permissions", "Map fields", "Preview sync", "Monitor overdue", "Resolve with approval"].map((s, i) => (
              <li key={s} className="flex items-center gap-2 text-sm"><span className="flex size-6 shrink-0 items-center justify-center rounded-full bg-brand-soft text-xs font-semibold text-brand">{i + 1}</span>{s}</li>
            ))}
          </ol>
          <button type="button" onClick={() => setWizard(true)} className="mt-4 inline-flex items-center gap-1.5 self-start text-sm font-medium text-brand hover:underline">Try the Zoho Books walkthrough <ArrowRight className="size-4" aria-hidden="true" /></button>
        </div>
      </div>

      <section aria-labelledby="more-connectors">
        <h2 id="more-connectors" className="mb-3">All connectors</h2>
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
          {others.map((def) => <IntegrationCard key={def.id} def={def} state={demo.integrations[def.id]} onOpenCsv={def.id === "csv" ? () => navigate("/invoices") : undefined} />)}
        </div>
      </section>

      {wizard && <IntegrationConnectionWizard onClose={() => setWizard(false)} onComplete={(org) => demo.connectIntegration("zoho-books", org)} />}
    </PageContainer>
  );
}

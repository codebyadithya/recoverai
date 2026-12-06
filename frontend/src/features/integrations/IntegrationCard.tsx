import { Clock } from "lucide-react";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { DemoModeLabel } from "../../components/ui/DemoModeLabel";
import { formatTimestamp } from "../../lib/formatters";
import { cn } from "../../lib/utils";
import type { IntegrationDef } from "../demo/demoData";
import type { DemoIntegrationState } from "../demo/demoStore";
import { IntegrationTile, integrationStatus } from "./integrationStatus";

interface Props {
  def: IntegrationDef;
  state?: DemoIntegrationState;
  onConnect?: () => void;
  onDisconnect?: () => void;
  onOpenCsv?: () => void;
}

/** Reusable connector card. Coming-soon connectors have no action button, only an honest status. */
export function IntegrationCard({ def, state, onConnect, onDisconnect, onOpenCsv }: Props) {
  const st = integrationStatus(def, state);
  return (
    <article aria-label={def.name} className={cn("flex flex-col rounded-[var(--radius-card)] border bg-card p-5 shadow-card", def.featured ? "border-brand/35 ring-1 ring-brand/10" : "border-line")}>
      <div className="flex items-start gap-3">
        <IntegrationTile def={def} />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-[15px]">{def.name}</h3>
            {def.featured && <span className="rounded-full bg-brand-soft px-2 py-0.5 text-[11px] font-semibold text-brand">Recommended</span>}
          </div>
          <p className="text-xs text-muted">{def.category} · {def.vendor}</p>
        </div>
        <Badge variant={st.variant}>{st.label}</Badge>
      </div>
      <p className="mt-3 flex-1 text-sm text-muted">{def.description}</p>
      <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-line pt-3">
        <p className="flex items-center gap-1.5 text-xs text-muted">
          <Clock className="size-3.5" aria-hidden="true" />
          {st.kind === "demo_connected" && state?.lastSync ? <>Sample sync {formatTimestamp(state.lastSync)}</> : st.kind === "available" ? "On-demand upload" : "Last sync: never"}
        </p>
        {st.kind === "available" && onOpenCsv && <Button size="sm" variant="outline" onClick={onOpenCsv}>Import CSV</Button>}
        {st.kind === "not_connected" && onConnect && <Button size="sm" onClick={onConnect}>Connect (Demo)</Button>}
        {st.kind === "demo_connected" && (
          <div className="flex gap-2">
            {onDisconnect && <Button size="sm" variant="ghost" onClick={onDisconnect}>Disconnect</Button>}
            {onConnect && <Button size="sm" variant="outline" onClick={onConnect}>Configure</Button>}
          </div>
        )}
        {st.kind === "coming_soon" && <DemoModeLabel title="Connector design preview. No connection is possible yet.">Coming soon</DemoModeLabel>}
      </div>
    </article>
  );
}

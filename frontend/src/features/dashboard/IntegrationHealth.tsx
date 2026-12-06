import { Link } from "react-router-dom";
import { ArrowRight } from "lucide-react";
import { Card } from "../../components/ui/Card";
import { Badge } from "../../components/ui/Badge";
import { formatTimestamp } from "../../lib/formatters";
import { INTEGRATIONS } from "../demo/demoData";
import { useDemo } from "../demo/demoStore";
import { IntegrationTile, integrationStatus } from "../integrations/integrationStatus";

/** Honest connector health: CSV is the only live path; Zoho shows a Demo connection at most. */
export function IntegrationHealth() {
  const demo = useDemo();
  return (
    <Card title="Integration health" description="Sources feeding RecoverAI." action={<Link to="/integrations" className="inline-flex items-center gap-1 text-xs font-medium text-brand hover:underline">Manage <ArrowRight className="size-3.5" aria-hidden="true" /></Link>}>
      <ul className="space-y-3">
        {INTEGRATIONS.map((def) => {
          const st = integrationStatus(def, demo.integrations[def.id]);
          const sync = demo.integrations[def.id]?.lastSync;
          return (
            <li key={def.id} className="flex items-center gap-3">
              <IntegrationTile def={def} size="sm" />
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium">{def.name}</p>
                <p className="truncate text-xs text-muted">{def.availability === "live" ? "Upload from the Invoices page" : st.kind === "demo_connected" && sync ? `Sample sync ${formatTimestamp(sync)}` : "No sync"}</p>
              </div>
              <Badge variant={st.variant}>{st.label}</Badge>
            </li>
          );
        })}
      </ul>
    </Card>
  );
}

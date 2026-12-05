import { AlertTriangle, HelpCircle } from "lucide-react";
import { Badge } from "../../../components/ui/Badge";
import { Card } from "../../../components/ui/Card";
import { BLOCKER_LABELS, OUTCOME_LABELS, labelOrFallback } from "../analysisLabels";

interface Props { blocker: string; outcome?: string | null }

export function BlockerCard({ blocker, outcome }: Props) {
  const known = BLOCKER_LABELS[blocker];
  const undetermined = blocker === "UNDETERMINED";
  const Icon = known && !undetermined ? AlertTriangle : HelpCircle;
  return (
    <Card>
      <div className="grid gap-6 md:grid-cols-2">
        <div>
          <p className="text-xs font-medium uppercase tracking-wide text-muted">Detected invoice blocker</p>
          <div className="mt-2 flex items-start gap-3">
            <span className="flex size-10 shrink-0 items-center justify-center rounded-md bg-warning-soft text-warning"><Icon className="size-5" aria-hidden="true" /></span>
            <div>
              <p className="text-xl font-semibold leading-7" data-testid="blocker-label">{known ? known.label : "Unrecognised classification"}</p>
              {!known && <p className="mt-0.5 text-sm text-muted">The backend returned “{blocker}”, which this version doesn't recognise. Treat it as unconfirmed.</p>}
              {undetermined && <p className="mt-0.5 text-sm text-muted">The conversation did not establish why the invoice is unpaid.</p>}
            </div>
          </div>
        </div>
        <div className="md:border-l md:border-line md:pl-6">
          <p className="text-xs font-medium uppercase tracking-wide text-muted">Conversation outcome</p>
          <p className="mt-2 text-lg font-semibold" data-testid="outcome-label">{labelOrFallback(OUTCOME_LABELS, outcome)}</p>
          <p className="mt-0.5 text-sm text-muted">What happened in the conversation. This is separate from the invoice blocker.</p>
          {outcome && !OUTCOME_LABELS[outcome] && <Badge className="mt-2" variant="default">Unrecognised value</Badge>}
        </div>
      </div>
    </Card>
  );
}

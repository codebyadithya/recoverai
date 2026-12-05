import { Badge } from "../../../components/ui/Badge";
import { Card } from "../../../components/ui/Card";
import { ACTION_LABELS, labelOrFallback } from "../analysisLabels";
import { ConfidenceIndicator } from "./ConfidenceIndicator";

interface Props {
  actionType?: string | null;
  action?: string | null;
  confidence?: number | null;
  reviewRequired?: boolean | null;
  reviewReason?: string | null;
}

export function RecommendedAction({ actionType, action, confidence, reviewRequired, reviewReason }: Props) {
  return (
    <Card title="Recommended action" action={<Badge variant="warning">AI recommendation — awaiting review</Badge>}>
      <p className="text-base font-semibold" data-testid="action-label">{labelOrFallback(ACTION_LABELS, actionType)}</p>
      {action?.trim() && <p className="wrap-anywhere mt-1 text-sm leading-6">{action}</p>}
      <p className="mt-2 text-xs text-muted">This is a suggestion only. It is not an approved task and nothing has been sent or changed.</p>
      <dl className="mt-4 grid gap-4 border-t border-line pt-4 sm:grid-cols-2">
        <div>
          <dt className="text-xs font-medium uppercase tracking-wide text-muted">Human review</dt>
          <dd className="mt-1 text-sm">
            {reviewRequired === null || reviewRequired === undefined ? "Not stated" : reviewRequired ? <strong>Required</strong> : "Not required by the analysis"}
            {reviewRequired && reviewReason && <span className="mt-0.5 block text-muted">{reviewReason}</span>}
          </dd>
        </div>
        <ConfidenceIndicator score={confidence} />
      </dl>
    </Card>
  );
}

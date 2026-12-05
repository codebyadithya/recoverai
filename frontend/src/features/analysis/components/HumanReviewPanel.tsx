import { useRef, useState } from "react";
import { CheckCircle2, ShieldAlert, XCircle } from "lucide-react";
import { Badge } from "../../../components/ui/Badge";
import { Button } from "../../../components/ui/Button";
import { Card } from "../../../components/ui/Card";
import { ConfirmDialog } from "../../../components/shared/ConfirmDialog";
import { toApiError } from "../../../lib/api-error";
import type { HumanReviewStatus, ReviewDecision, ReviewOutcome } from "../../../types/analysis";
import { ACTION_LABELS, REVIEW_STATUS_LABELS, labelOrFallback } from "../analysisLabels";
import { describeAnalysisError } from "../analysisErrors";

interface Props {
  actionType?: string | null;
  reviewRequired?: boolean | null;
  reviewReason?: string | null;
  /** Persisted review status from the backend, if it reports one. */
  reviewStatus?: HumanReviewStatus | null;
  /**
   * Submits a decision to the backend review workflow (B5). Undefined while that endpoint is not
   * documented/available: the controls then stay disabled and nothing is simulated.
   */
  onDecide?: (decision: ReviewDecision, reason?: string) => Promise<ReviewOutcome>;
}

const COPY: Record<ReviewDecision, { button: string; title: string; confirm: string }> = {
  APPROVE: { button: "Approve recommendation", title: "Approve this recommendation?", confirm: "Approve" },
  REJECT: { button: "Reject recommendation", title: "Reject this recommendation?", confirm: "Reject" },
  REQUEST_MANUAL_REVIEW: { button: "Request manual review", title: "Request manual review?", confirm: "Request review" },
};

export function HumanReviewPanel({ actionType, reviewRequired, reviewReason, reviewStatus, onDecide }: Props) {
  const busy = useRef(false);
  const [pending, setPending] = useState<ReviewDecision | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [reason, setReason] = useState("");
  const [formError, setFormError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [outcome, setOutcome] = useState<ReviewOutcome | null>(null);

  const actionLabel = labelOrFallback(ACTION_LABELS, actionType);
  const status = outcome?.status ?? reviewStatus ?? (onDecide ? "AWAITING_REVIEW" : null);
  const statusInfo = status ? REVIEW_STATUS_LABELS[status] : undefined;
  const decided = status === "APPROVED" || status === "REJECTED";

  const submit = async () => {
    if (!pending || !onDecide || busy.current) return;
    if (pending === "REJECT" && !reason.trim()) { setFormError("Please give a reason for rejecting this recommendation."); return; }
    busy.current = true;
    setSubmitting(true);
    setFormError(null);
    setError(null);
    try {
      // Nothing is shown as approved/rejected until the backend confirms it.
      const result = await onDecide(pending, reason.trim() || undefined);
      setOutcome(result);
      setPending(null);
      setReason("");
    } catch (e) {
      setError(describeAnalysisError(toApiError(e)).message);
      setPending(null);
    } finally {
      busy.current = false;
      setSubmitting(false);
    }
  };

  return (
    <Card title="Human review" description="A person decides; the backend applies the policy checks.">
      <div className="flex items-start gap-3">
        <ShieldAlert className="mt-0.5 size-5 shrink-0 text-warning" aria-hidden="true" />
        <div className="text-sm">
          <p className="font-medium">{reviewRequired ? "Human review is required before any action." : "Review the recommendation before acting on it."}</p>
          {reviewReason && <p className="mt-0.5 text-muted">{reviewReason}</p>}
          <p className="mt-2">If approved, the backend may create this <strong>internal</strong> task: <span className="font-medium">{actionLabel}</span>. Approving does not send any document, give a discount or change the invoice's payment status.</p>
        </div>
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-line pt-4">
        <span className="text-sm text-muted">Review status:</span>
        {status ? <Badge variant={statusInfo?.variant ?? "default"}>{statusInfo?.label ?? labelOrFallback({}, status)}</Badge> : <Badge variant="default">No review recorded</Badge>}
      </div>

      {outcome && (
        <p role="status" className="mt-3 flex items-start gap-2 rounded-md border border-line bg-page/60 px-3 py-2 text-sm">
          {outcome.status === "APPROVED" ? <CheckCircle2 className="mt-0.5 size-4 text-success" aria-hidden="true" /> : <XCircle className="mt-0.5 size-4 text-muted" aria-hidden="true" />}
          <span>{outcome.message ?? `Decision recorded: ${statusInfo?.label ?? outcome.status}.`}</span>
        </p>
      )}
      {error && <p role="alert" className="mt-3 rounded-md border border-danger/20 bg-danger-soft px-3 py-2 text-sm">{error} The previous review state is unchanged.</p>}

      {!decided && (
        <div className="mt-4 flex flex-wrap gap-2">
          {(Object.keys(COPY) as ReviewDecision[]).map((d) => (
            <Button key={d} variant={d === "APPROVE" ? "primary" : "outline"} size="sm" disabled={!onDecide || submitting} onClick={() => { setError(null); setFormError(null); setPending(d); }}>
              {COPY[d].button}
            </Button>
          ))}
        </div>
      )}
      {!onDecide && !decided && <p className="mt-3 text-xs text-muted">The review workflow isn't available yet, so decisions can't be recorded from here. No task has been created.</p>}

      <ConfirmDialog
        open={pending !== null}
        title={pending ? COPY[pending].title : ""}
        message={
          pending === "APPROVE" ? `This approves creation of the internal task: ${actionLabel}. The backend will check its policy rules and may still decline.`
          : pending === "REJECT" ? "The recommendation will be rejected and no task will be created."
          : "The recommendation will be sent for manual review."
        }
        confirmLabel={pending ? COPY[pending].confirm : "Confirm"}
        destructive={pending === "REJECT"}
        loading={submitting}
        onConfirm={() => void submit()}
        onCancel={() => !submitting && setPending(null)}
      >
        {pending === "REJECT" && (
          <div className="mt-3">
            <label htmlFor="reject-reason" className="mb-1 block text-xs font-medium text-muted">Reason for rejection</label>
            <textarea id="reject-reason" value={reason} onChange={(e) => setReason(e.target.value)} rows={3} className="w-full rounded-md border border-line bg-card px-3 py-2 text-sm" />
            {formError && <p role="alert" className="mt-1 text-sm text-danger">{formError}</p>}
          </div>
        )}
      </ConfirmDialog>
    </Card>
  );
}

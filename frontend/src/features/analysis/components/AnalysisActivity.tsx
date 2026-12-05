import { ActivityTimeline } from "../../activity/ActivityTimeline";

const RELEVANT = /^(VOICE_ANALYSIS|RESOLUTION|TASK)_/;

/** Analysis / review / task events only, from the invoice timeline the backend actually recorded. */
export function AnalysisActivity({ invoiceId }: { invoiceId: string }) {
  return (
    <ActivityTimeline
      invoiceId={invoiceId}
      title="Related activity"
      description="Analysis, review and task events on this invoice."
      emptyText="No analysis, review or task activity has been recorded yet."
      errorTitle="Activity couldn't be loaded"
      filter={(t) => RELEVANT.test(t)}
      pageSize={100}
    />
  );
}

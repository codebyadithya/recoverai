import { Link } from "react-router-dom";
import { AudioLines, ClipboardCheck, History, Sparkles } from "lucide-react";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";

interface Props { invoiceId: string; voiceBlocked: boolean; onStartVoice: () => void }

/**
 * The route from this invoice to resolution. Only links that can be followed reliably are offered:
 * the backend has no endpoint listing an invoice's voice sessions or analyses, so those are reached
 * from the session page, and tasks are shown in the shared task list.
 */
export function InvoiceJourneyCard({ invoiceId, voiceBlocked, onStartVoice }: Props) {
  const steps = [
    { icon: AudioLines, title: "1. Voice conversation", body: voiceBlocked ? "Voice sessions are available for invoices with an outstanding balance." : "Hold a browser voice session to find out why this invoice is unpaid.", action: <Button size="sm" disabled={voiceBlocked} onClick={onStartVoice}>Start a voice session</Button> },
    { icon: Sparkles, title: "2. Transcript and AI analysis", body: "After a session ends, analyse it from the session page to see the detected blocker and its evidence. Sessions and analyses can't be listed per invoice yet, so open them from the session you just held." },
    { icon: ClipboardCheck, title: "3. Resolution tasks", body: "Approved recommendations become internal tasks.", action: <Link to="/tasks" className="text-sm font-medium text-brand hover:underline">Open Resolution Tasks</Link> },
    { icon: History, title: "4. Activity", body: "Everything recorded for this invoice, newest first.", action: <Link to={`/activity?invoice=${encodeURIComponent(invoiceId)}`} className="text-sm font-medium text-brand hover:underline">Open Activity History</Link> },
  ];
  return (
    <Card title="Resolution journey" description="How this invoice moves from unpaid to resolved.">
      <ol className="grid gap-4 md:grid-cols-2">
        {steps.map(({ icon: Icon, title, body, action }) => (
          <li key={title} className="flex min-w-0 gap-3">
            <span className="flex size-9 shrink-0 items-center justify-center rounded-md bg-brand-soft text-brand"><Icon className="size-[18px]" aria-hidden="true" /></span>
            <div className="min-w-0">
              <p className="text-sm font-medium">{title}</p>
              <p className="mt-0.5 text-sm text-muted">{body}</p>
              {action && <div className="mt-2">{action}</div>}
            </div>
          </li>
        ))}
      </ol>
    </Card>
  );
}

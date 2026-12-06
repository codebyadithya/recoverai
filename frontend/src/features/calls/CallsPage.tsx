import { Link } from "react-router-dom";
import { AudioLines, FileText, Mic, ShieldCheck } from "lucide-react";
import { PageContainer } from "../../components/ui/PageContainer";
import { PageHeader } from "../../components/layout/PageHeader";
import { Card } from "../../components/ui/Card";
import { Button } from "../../components/ui/Button";

const STEPS = [
  { icon: FileText, title: "Pick an invoice", text: "Open an invoice with an outstanding balance." },
  { icon: Mic, title: "Start a browser voice session", text: "Allow microphone access and join the session from your browser." },
  { icon: AudioLines, title: "Talk with RecoverAI", text: "The conversation is transcribed live and saved to the invoice record." },
];

export function CallsPage() {
  return (
    <PageContainer>
      <PageHeader title="Voice & Calls" description="AI voice workspace for invoice conversations. Browser sessions and outbound phone calls are both started from an invoice." />
      <Card title="How browser voice sessions work" description="Sessions are not phone calls to the customer.">
        <ol className="grid gap-4 md:grid-cols-3">
          {STEPS.map(({ icon: Icon, title, text }, i) => (
            <li key={title} className="flex gap-3">
              <span className="flex size-9 shrink-0 items-center justify-center rounded-md bg-brand-soft text-brand"><Icon className="size-[18px]" aria-hidden="true" /></span>
              <div>
                <p className="text-sm font-medium">{i + 1}. {title}</p>
                <p className="mt-0.5 text-sm text-muted">{text}</p>
              </div>
            </li>
          ))}
        </ol>
        <div className="mt-5 flex flex-wrap items-center gap-4 border-t border-line pt-4">
          <Link to="/invoices"><Button>Choose an invoice</Button></Link>
          <p className="flex items-center gap-2 text-sm text-muted"><ShieldCheck className="size-4 text-success" aria-hidden="true" />Voice tokens are kept in memory only and discarded when a session ends.</p>
        </div>
      </Card>
    </PageContainer>
  );
}

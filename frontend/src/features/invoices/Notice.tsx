import { CheckCircle2, X, XCircle } from "lucide-react";
import { cn } from "../../lib/utils";

export interface NoticeValue { tone: "success" | "error"; text: string }

export function Notice({ notice, onDismiss }: { notice: NoticeValue | null; onDismiss: () => void }) {
  if (!notice) return null;
  const ok = notice.tone === "success";
  const Icon = ok ? CheckCircle2 : XCircle;
  return (
    <div role={ok ? "status" : "alert"} className={cn("flex items-start gap-3 rounded-lg border px-4 py-3 text-sm", ok ? "border-success/20 bg-success-soft text-success" : "border-danger/20 bg-danger-soft text-danger")}>
      <Icon className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
      <p className="flex-1 text-ink">{notice.text}</p>
      <button type="button" onClick={onDismiss} aria-label="Dismiss message" className="rounded p-0.5 text-muted hover:text-ink"><X className="size-4" aria-hidden="true" /></button>
    </div>
  );
}

import { FlaskConical } from "lucide-react";
import { cn } from "../../lib/utils";

/** Visible marker for frontend-only demonstration content (synthetic data, simulated connections). */
export function DemoModeLabel({ children = "Demo Data", className, title }: { children?: string; className?: string; title?: string }) {
  return (
    <span title={title ?? "Synthetic demonstration content held in this browser. Not connected to a live service."} className={cn("inline-flex items-center gap-1 whitespace-nowrap rounded-full border border-[#c9b8f5] bg-[#f3efff] px-2 py-0.5 text-[11px] font-semibold uppercase tracking-wide text-[#5b3cc4]", className)}>
      <FlaskConical className="size-3" aria-hidden="true" />
      {children}
    </span>
  );
}

/** Full-width banner for pages that are entirely demonstration experiences. */
export function DemoBanner({ children }: { children: React.ReactNode }) {
  return (
    <div role="note" className="flex flex-wrap items-start gap-2.5 rounded-xl border border-[#d9cdf8] bg-[#f7f4ff] px-4 py-3 text-sm">
      <DemoModeLabel>Demo Preview</DemoModeLabel>
      <p className="min-w-0 flex-1 text-[#3b2a7a]">{children}</p>
    </div>
  );
}

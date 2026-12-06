import { Check } from "lucide-react";
import { cn } from "../../lib/utils";

export interface WorkflowStep {
  label: string;
  detail?: string;
  /** done = completed, current = active stage, upcoming = not reached. */
  state?: "done" | "current" | "upcoming";
}

/** Horizontal stage indicator that wraps on small screens. Ordered list, so it reads correctly to screen readers. */
export function WorkflowTimeline({ steps, label, className }: { steps: WorkflowStep[]; label: string; className?: string }) {
  return (
    <ol aria-label={label} className={cn("grid gap-3 sm:grid-cols-2 lg:grid-flow-col lg:auto-cols-fr lg:grid-cols-none", className)}>
      {steps.map((s, i) => {
        const state = s.state ?? "upcoming";
        return (
          <li key={s.label} className="relative flex gap-2.5 lg:flex-col lg:gap-2" aria-current={state === "current" ? "step" : undefined}>
            <div className="flex items-center lg:w-full">
              <span className={cn("flex size-7 shrink-0 items-center justify-center rounded-full border text-xs font-semibold",
                state === "done" && "border-success bg-success text-white",
                state === "current" && "border-brand bg-brand text-white ring-4 ring-brand-soft",
                state === "upcoming" && "border-line bg-card text-muted")}>
                {state === "done" ? <Check className="size-3.5" aria-hidden="true" /> : i + 1}
              </span>
              {i < steps.length - 1 && <span className={cn("ml-2 hidden h-0.5 flex-1 rounded lg:block", state === "done" ? "bg-success/50" : "bg-line")} aria-hidden="true" />}
            </div>
            <div className="min-w-0">
              <p className={cn("text-[13px] font-medium leading-snug", state === "upcoming" && "text-muted")}>{s.label}<span className="sr-only"> ({state === "done" ? "completed" : state === "current" ? "current stage" : "not started"})</span></p>
              {s.detail && <p className="mt-0.5 text-xs text-muted">{s.detail}</p>}
            </div>
          </li>
        );
      })}
    </ol>
  );
}

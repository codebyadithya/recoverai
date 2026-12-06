import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { cn } from "../../lib/utils";

export type MetricTone = "default" | "danger" | "warning" | "success";

const valueTone: Record<MetricTone, string> = {
  default: "text-ink",
  danger: "text-danger",
  warning: "text-warning",
  success: "text-success",
};

interface MetricCardProps {
  label: string;
  value: ReactNode;
  description?: string;
  tone?: MetricTone;
  /** When set, the whole card is a link (e.g. to a pre-filtered invoice list). */
  to?: string;
  size?: "lg" | "sm";
  badge?: ReactNode;
  icon?: ReactNode;
}

export function MetricCard({ label, value, description, tone = "default", to, size = "lg", badge, icon }: MetricCardProps) {
  const body = (
    <>
      <div className="flex items-center justify-between gap-2"><p className="flex items-center gap-2 text-xs font-medium uppercase tracking-wide text-muted">{icon}{label}</p>{badge}</div>
      <p className={cn("mt-1 font-semibold tabular-nums tracking-tight", size === "lg" ? "text-[1.6rem] leading-9" : "text-xl", valueTone[tone])}>{value}</p>
      {description && <p className="mt-1 text-xs text-muted">{description}</p>}
    </>
  );
  const cls = "block rounded-[var(--radius-card)] border border-line bg-card p-4 shadow-card";
  return to ? (
    <Link to={to} className={cn(cls, "transition-colors hover:border-brand/40 hover:shadow-pop")} aria-label={`${label}: view invoices`}>
      {body}
    </Link>
  ) : (
    <div className={cls}>{body}</div>
  );
}

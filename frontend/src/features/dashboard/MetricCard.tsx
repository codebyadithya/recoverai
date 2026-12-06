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
}

export function MetricCard({ label, value, description, tone = "default", to, size = "lg" }: MetricCardProps) {
  const body = (
    <>
      <p className="text-xs font-medium uppercase tracking-wide text-muted">{label}</p>
      <p className={cn("mt-1 font-semibold tabular-nums tracking-tight", size === "lg" ? "text-[1.75rem] leading-9" : "text-xl", valueTone[tone])}>{value}</p>
      {description && <p className="mt-1 text-xs text-muted">{description}</p>}
    </>
  );
  const cls = "block rounded-lg border border-line bg-card p-4 shadow-card";
  return to ? (
    <Link to={to} className={cn(cls, "transition-colors hover:border-brand/40 hover:shadow-pop")} aria-label={`${label}: view invoices`}>
      {body}
    </Link>
  ) : (
    <div className={cls}>{body}</div>
  );
}

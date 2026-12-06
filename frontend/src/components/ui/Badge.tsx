import type { ReactNode } from "react";
import { cn } from "../../lib/utils";

export type BadgeVariant = "default" | "success" | "warning" | "danger" | "info";

const styles: Record<BadgeVariant, string> = {
  default: "bg-page text-muted border-line",
  success: "bg-success-soft text-success border-success/20",
  warning: "bg-warning-soft text-warning border-warning/25",
  danger: "bg-danger-soft text-danger border-danger/20",
  info: "bg-info-soft text-info border-info/20",
};
const dots: Record<BadgeVariant, string> = {
  default: "bg-muted", success: "bg-success", warning: "bg-warning", danger: "bg-danger", info: "bg-info",
};

interface BadgeProps {
  variant?: BadgeVariant;
  children: ReactNode;
  title?: string;
  className?: string;
}

/** Includes a dot marker so status is not conveyed by colour alone (label text always present). */
export function Badge({ variant = "default", children, title, className }: BadgeProps) {
  return (
    <span title={title} className={cn("inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-2.5 py-0.5 text-xs font-medium", styles[variant], className)}>
      <span className={cn("size-1.5 rounded-full", dots[variant])} aria-hidden="true" />
      {children}
    </span>
  );
}

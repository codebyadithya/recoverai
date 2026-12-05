import { Loader2 } from "lucide-react";
import { SkeletonTable } from "./Skeleton";
import { cn } from "../../lib/utils";

interface LoadingStateProps {
  variant?: "inline" | "page" | "skeleton";
  label?: string;
  className?: string;
}

export function LoadingState({ variant = "page", label = "Loading…", className }: LoadingStateProps) {
  if (variant === "skeleton") {
    return (
      <div role="status" aria-live="polite" className={className}>
        <span className="sr-only">{label}</span>
        <SkeletonTable />
      </div>
    );
  }
  return (
    <div
      role="status"
      aria-live="polite"
      className={cn(
        "flex items-center text-sm text-muted",
        variant === "page" ? "justify-center gap-3 py-16" : "gap-2",
        className,
      )}
    >
      <Loader2 className="size-4 animate-spin" aria-hidden="true" />
      <span>{label}</span>
    </div>
  );
}

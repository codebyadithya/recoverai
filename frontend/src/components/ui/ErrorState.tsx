import { AlertTriangle, RotateCw } from "lucide-react";
import { Button } from "./Button";

interface ErrorStateProps {
  title?: string;
  message: string;
  onRetry?: () => void;
  /** Shown only in development builds. */
  details?: string | null;
}

export function ErrorState({ title = "Something went wrong", message, onRetry, details }: ErrorStateProps) {
  return (
    <div role="alert" className="flex flex-col items-center rounded-lg border border-danger/20 bg-danger-soft/50 px-6 py-10 text-center">
      <AlertTriangle className="size-8 text-danger" aria-hidden="true" />
      <h3 className="mt-3 text-base">{title}</h3>
      <p className="mt-1 max-w-md text-sm text-muted">{message}</p>
      {import.meta.env.DEV && details && (
        <p className="mt-3 max-w-md break-words rounded bg-card px-3 py-2 font-mono text-xs text-muted">Dev details: {details}</p>
      )}
      {onRetry && (
        <Button variant="outline" size="sm" className="mt-4" icon={<RotateCw className="size-3.5" aria-hidden="true" />} onClick={onRetry}>
          Try again
        </Button>
      )}
    </div>
  );
}

import { RotateCw } from "lucide-react";
import { useBackendHealth } from "../../hooks/useBackendHealth";
import type { BackendConnection } from "../../hooks/useBackendHealth";
import { cn } from "../../lib/utils";

const LABELS: Record<BackendConnection, { title: string; detail: string; dot: string }> = {
  connected: { title: "Connected", detail: "Backend operational", dot: "bg-success" },
  checking: { title: "Checking", detail: "Checking backend", dot: "bg-warning animate-pulse" },
  disconnected: { title: "Disconnected", detail: "Backend unavailable", dot: "bg-danger" },
};

export function BackendStatus({ compact = false }: { compact?: boolean }) {
  const { connection, retry } = useBackendHealth();
  const l = LABELS[connection];
  return (
    <div className="flex items-center gap-2" role="status" aria-live="polite" data-testid="backend-status">
      <span className={cn("size-2 shrink-0 rounded-full", l.dot)} aria-hidden="true" />
      <span className="text-sm font-medium">{l.title}</span>
      {!compact && <span className="hidden text-sm text-muted md:inline">— {l.detail}</span>}
      {connection === "disconnected" && (
        <button type="button" onClick={() => void retry()} aria-label="Retry backend connection" className="rounded p-1 text-muted hover:bg-page hover:text-ink">
          <RotateCw className="size-3.5" aria-hidden="true" />
        </button>
      )}
    </div>
  );
}

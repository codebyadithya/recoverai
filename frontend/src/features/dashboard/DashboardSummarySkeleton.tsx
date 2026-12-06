import { Skeleton } from "../../components/ui/Skeleton";

export function DashboardSummarySkeleton() {
  return (
    <div role="status" aria-live="polite" className="space-y-6">
      <span className="sr-only">Loading financial summary…</span>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4" aria-hidden="true">
        {Array.from({ length: 4 }, (_, i) => (
          <div key={i} className="rounded-[var(--radius-card)] border border-line bg-card p-4">
            <Skeleton className="h-4 w-1/2" />
            <Skeleton className="mt-3 h-8 w-2/3" />
            <Skeleton className="mt-3 h-3" />
          </div>
        ))}
      </div>
      <div className="grid gap-4 sm:grid-cols-3" aria-hidden="true">
        {Array.from({ length: 3 }, (_, i) => (
          <div key={i} className="rounded-[var(--radius-card)] border border-line bg-card p-4"><Skeleton className="h-4 w-1/2" /><Skeleton className="mt-3 h-6 w-1/2" /></div>
        ))}
      </div>
      <div className="rounded-[var(--radius-card)] border border-line bg-card p-5" aria-hidden="true"><Skeleton className="h-40" /></div>
    </div>
  );
}

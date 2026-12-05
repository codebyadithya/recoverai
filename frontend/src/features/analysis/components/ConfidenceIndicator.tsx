export function ConfidenceIndicator({ score }: { score?: number | null }) {
  const valid = typeof score === "number" && Number.isFinite(score) && score >= 0 && score <= 1;
  const pct = valid ? Math.round(score * 100) : null;
  return (
    <div>
      <p className="text-xs font-medium uppercase tracking-wide text-muted">Model-reported confidence</p>
      {pct === null ? (
        <p className="mt-1 text-sm text-muted">Not provided</p>
      ) : (
        <div className="mt-1 flex items-center gap-3">
          <span className="text-lg font-semibold tabular-nums">{pct}%</span>
          <div className="h-1.5 w-32 overflow-hidden rounded-full bg-page" role="img" aria-label={`Model-reported confidence ${pct} percent`}>
            <div className="h-full rounded-full bg-brand" style={{ width: `${pct}%` }} />
          </div>
        </div>
      )}
      <p className="mt-1 text-xs text-muted">This is the model's own confidence estimate and is not a verified accuracy measurement.</p>
    </div>
  );
}

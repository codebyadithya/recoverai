import { useId, useState } from "react";
import { formatPaise } from "../../lib/formatters";
import { cn } from "../../lib/utils";

/** Series colours validated with the dataviz palette checker (CVD separation, >= 3:1 on white). */
export const SERIES = {
  outstanding: { label: "Outstanding", color: "#2f5bea" },
  collected: { label: "Collected", color: "#0f9f8f" },
  overdue: { label: "Overdue", color: "#d97706" },
} as const;
type SeriesKey = keyof typeof SERIES;

/** Compact INR for axes: ₹48.7L, ₹1.2Cr. Integer paise in. Display only. */
export function compactInr(paise: number): string {
  const rupees = paise / 100;
  if (Math.abs(rupees) >= 1e7) return `₹${(rupees / 1e7).toFixed(1)}Cr`;
  if (Math.abs(rupees) >= 1e5) return `₹${(rupees / 1e5).toFixed(1)}L`;
  if (Math.abs(rupees) >= 1e3) return `₹${(rupees / 1e3).toFixed(0)}K`;
  return `₹${rupees.toFixed(0)}`;
}

export function Legend({ keys }: { keys: readonly SeriesKey[] }) {
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted" aria-label="Legend">
      {keys.map((k) => (
        <li key={k} className="flex items-center gap-1.5"><span className="h-2 w-3 rounded-sm" style={{ background: SERIES[k].color }} aria-hidden="true" />{SERIES[k].label}</li>
      ))}
    </ul>
  );
}

export interface TrendPoint { month: string; outstanding: number; collected: number; overdue: number }

/** Three-series line chart, one y-axis, crosshair + tooltip on hover/focus, table view for accessibility. */
export function TrendChart({ data, label }: { data: readonly TrendPoint[]; label: string }) {
  const [active, setActive] = useState<number | null>(null);
  const tableId = useId();
  const W = 640, H = 230, L = 52, R = 16, T = 14, B = 28;
  const keys: SeriesKey[] = ["outstanding", "collected", "overdue"];
  const max = Math.max(1, ...data.flatMap((d) => keys.map((k) => d[k])));
  const niceMax = Math.ceil(max / 10_00_000_00) * 10_00_000_00 || max;
  const x = (i: number) => L + (data.length <= 1 ? 0 : (i * (W - L - R)) / (data.length - 1));
  const y = (v: number) => T + (H - T - B) * (1 - v / niceMax);
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => Math.round(niceMax * f));
  const a = active === null ? null : data[active];
  return (
    <div className="relative">
      <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img" aria-label={label} aria-describedby={tableId} onMouseLeave={() => setActive(null)}>
        {ticks.map((t) => (
          <g key={t}>
            <line x1={L} x2={W - R} y1={y(t)} y2={y(t)} stroke="#e3e8f1" strokeDasharray={t === 0 ? undefined : "3 4"} />
            <text x={L - 8} y={y(t) + 4} textAnchor="end" fontSize="11" fill="#5f6b80">{compactInr(t)}</text>
          </g>
        ))}
        {data.map((d, i) => <text key={d.month} x={x(i)} y={H - 8} textAnchor="middle" fontSize="11" fill="#5f6b80">{d.month}</text>)}
        {active !== null && <line x1={x(active)} x2={x(active)} y1={T} y2={H - B} stroke="#94a3b8" strokeWidth="1" />}
        {keys.map((k) => (
          <g key={k}>
            <polyline fill="none" stroke={SERIES[k].color} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" points={data.map((d, i) => `${x(i)},${y(d[k])}`).join(" ")} />
            {data.map((d, i) => <circle key={i} cx={x(i)} cy={y(d[k])} r={active === i ? 4.5 : 3} fill={SERIES[k].color} stroke="#fff" strokeWidth="2" />)}
          </g>
        ))}
        {data.map((d, i) => (
          <rect key={d.month} x={x(i) - (W - L - R) / Math.max(1, data.length - 1) / 2} y={T} width={(W - L - R) / Math.max(1, data.length - 1)} height={H - T - B} fill="transparent"
            onMouseEnter={() => setActive(i)} onFocus={() => setActive(i)} onBlur={() => setActive(null)} tabIndex={0} aria-label={`${d.month}: outstanding ${formatPaise(d.outstanding)}, collected ${formatPaise(d.collected)}, overdue ${formatPaise(d.overdue)}`} />
        ))}
      </svg>
      {a && active !== null && (
        <div className="pointer-events-none absolute top-2 z-10 min-w-40 rounded-xl border border-line bg-card px-3 py-2 text-xs shadow-pop" style={{ left: `clamp(0px, calc(${(x(active) / W) * 100}% - 80px), calc(100% - 170px))` }}>
          <p className="mb-1 font-semibold">{a.month}</p>
          {keys.map((k) => <p key={k} className="flex items-center justify-between gap-3"><span className="flex items-center gap-1.5"><span className="size-2 rounded-full" style={{ background: SERIES[k].color }} aria-hidden="true" />{SERIES[k].label}</span><span className="font-medium tabular-nums">{formatPaise(a[k])}</span></p>)}
        </div>
      )}
      <details className="mt-1 text-xs">
        <summary className="cursor-pointer text-muted hover:text-ink">View as table</summary>
        <table id={tableId} className="mt-2 w-full text-left tabular-nums">
          <thead className="text-muted"><tr><th className="py-1 font-medium">Month</th>{keys.map((k) => <th key={k} className="py-1 text-right font-medium">{SERIES[k].label}</th>)}</tr></thead>
          <tbody>{data.map((d) => <tr key={d.month} className="border-t border-line"><td className="py-1">{d.month}</td>{keys.map((k) => <td key={k} className="py-1 text-right">{formatPaise(d[k])}</td>)}</tr>)}</tbody>
        </table>
      </details>
    </div>
  );
}

export interface AgeingRow { key: string; label: string; amountPaise: number; count: number | null; tone: "current" | "overdue" }

/** Horizontal bars, values always present as text; bar length is presentation only. */
export function AgeingBars({ rows }: { rows: readonly AgeingRow[] }) {
  const max = Math.max(0, ...rows.map((r) => r.amountPaise));
  return (
    <ul className="space-y-3.5">
      {rows.map((r) => {
        const pct = max > 0 ? Math.max(r.amountPaise > 0 ? 2 : 0, Math.round((r.amountPaise / max) * 100)) : 0;
        const countText = r.count === null ? "" : ` across ${r.count} invoices`;
        return (
          <li key={r.key}>
            <div className="flex items-baseline justify-between gap-3 text-sm">
              <span className="font-medium">{r.label}</span>
              <span className="tabular-nums"><span className="font-semibold">{formatPaise(r.amountPaise)}</span>{r.count !== null && <span className="ml-2 text-xs text-muted">{r.count} {r.count === 1 ? "invoice" : "invoices"}</span>}</span>
            </div>
            <div className="mt-1.5 h-2.5 overflow-hidden rounded-full bg-page" role="img" aria-label={`${r.label}: ${formatPaise(r.amountPaise)}${countText}`} title={`${r.label}: ${formatPaise(r.amountPaise)}${countText}`}>
              <div className="h-full rounded-full" style={{ width: `${pct}%`, background: r.tone === "current" ? SERIES.outstanding.color : SERIES.overdue.color }} />
            </div>
          </li>
        );
      })}
    </ul>
  );
}

export interface DonutSlice { key: string; label: string; valuePaise: number; color: string }

/** Part-to-whole donut with a centre total; each slice has a hover title and the legend carries values. */
export function Donut({ slices, centerLabel, centerValue, label }: { slices: readonly DonutSlice[]; centerLabel: string; centerValue: string; label: string }) {
  const total = slices.reduce((s, x) => s + Math.max(0, x.valuePaise), 0);
  const r = 52, c = 2 * Math.PI * r;
  let offset = 0;
  return (
    <div className="flex flex-col items-center gap-4 sm:flex-row lg:flex-col xl:flex-row">
      <svg viewBox="0 0 140 140" className="size-36 shrink-0" role="img" aria-label={label}>
        <circle cx="70" cy="70" r={r} fill="none" stroke="#eef2f8" strokeWidth="16" />
        {total > 0 && slices.map((s) => {
          const len = (Math.max(0, s.valuePaise) / total) * c;
          const gap = len > 4 ? 2 : 0;
          const el = <circle key={s.key} cx="70" cy="70" r={r} fill="none" stroke={s.color} strokeWidth="16" strokeDasharray={`${Math.max(0, len - gap)} ${c}`} strokeDashoffset={-offset} transform="rotate(-90 70 70)"><title>{`${s.label}: ${formatPaise(s.valuePaise)}`}</title></circle>;
          offset += len;
          return el;
        })}
        <text x="70" y="66" textAnchor="middle" fontSize="10" fill="#5f6b80">{centerLabel}</text>
        <text x="70" y="82" textAnchor="middle" fontSize="14" fontWeight="650" fill="#0f1b2d">{centerValue}</text>
      </svg>
      <ul className="w-full space-y-2 text-sm">
        {slices.map((s) => (
          <li key={s.key} className="flex items-center justify-between gap-3">
            <span className="flex items-center gap-2 text-muted"><span className="size-2.5 rounded-sm" style={{ background: s.color }} aria-hidden="true" />{s.label}</span>
            <span className={cn("font-medium tabular-nums")}>{formatPaise(s.valuePaise)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

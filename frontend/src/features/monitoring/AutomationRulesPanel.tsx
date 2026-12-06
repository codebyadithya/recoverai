import { useEffect, useId, useState } from "react";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { DemoModeLabel } from "../../components/ui/DemoModeLabel";
import { DEFAULT_RULES } from "../demo/demoStore";
import type { MonitoringRules } from "../demo/demoStore";

const FIELDS: { key: Exclude<keyof MonitoringRules, "autoReminders">; label: string; help: string; min: number; max: number }[] = [
  { key: "monitorAfterDays", label: "Start monitoring", help: "Days after the due date", min: 0, max: 30 },
  { key: "reminderAfterDays", label: "Send first reminder", help: "Days past due", min: 1, max: 60 },
  { key: "escalateAfterDays", label: "Escalate to resolution team", help: "Days past due", min: 1, max: 180 },
  { key: "msmeReviewAfterDays", label: "Flag for MSME eligibility review", help: "Days past due (internal threshold)", min: 1, max: 365 },
];

export function AutomationRulesPanel({ rules, onSave }: { rules: MonitoringRules; onSave: (r: MonitoringRules) => void }) {
  const [draft, setDraft] = useState(rules);
  const [saved, setSaved] = useState(false);
  const base = useId();
  useEffect(() => setDraft(rules), [rules]);
  const invalid = FIELDS.some((f) => !Number.isInteger(draft[f.key]) || draft[f.key] < f.min || draft[f.key] > f.max) || draft.escalateAfterDays < draft.reminderAfterDays || draft.msmeReviewAfterDays < draft.escalateAfterDays;
  const dirty = JSON.stringify(draft) !== JSON.stringify(rules);
  return (
    <Card title={<span className="flex items-center gap-2">Automation rules <DemoModeLabel>Demo</DemoModeLabel></span>} description="Internal follow-up policy for this workspace. Saved in this browser only.">
      <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); if (invalid) return; onSave(draft); setSaved(true); }}>
        {FIELDS.map((f) => (
          <div key={f.key} className="flex items-center justify-between gap-3">
            <label htmlFor={`${base}-${f.key}`} className="text-sm"><span className="font-medium">{f.label}</span><span className="block text-xs text-muted">{f.help}</span></label>
            <input id={`${base}-${f.key}`} type="number" inputMode="numeric" min={f.min} max={f.max} value={Number.isNaN(draft[f.key]) ? "" : draft[f.key]}
              onChange={(e) => { setSaved(false); setDraft({ ...draft, [f.key]: e.target.value === "" ? Number.NaN : Number(e.target.value) }); }}
              className="h-9 w-20 rounded-[10px] border border-line bg-card px-2 text-right text-sm tabular-nums" />
          </div>
        ))}
        <label className="flex items-center justify-between gap-3 text-sm">
          <span><span className="font-medium">Automatic reminders</span><span className="block text-xs text-muted">Queue reminders when the threshold is reached</span></span>
          <input type="checkbox" checked={draft.autoReminders} onChange={(e) => { setSaved(false); setDraft({ ...draft, autoReminders: e.target.checked }); }} className="size-5 accent-brand" />
        </label>
        {invalid && <p role="alert" className="text-xs text-danger">Use whole days in range, with reminder ≤ escalation ≤ MSME review.</p>}
        <p className="rounded-lg bg-page px-3 py-2 text-xs text-muted">These are internal workflow thresholds, not statutory deadlines. Crossing the MSME threshold only queues a case for human eligibility review; it never decides eligibility.</p>
        <div className="flex flex-wrap items-center gap-2">
          <Button type="submit" size="sm" disabled={invalid || !dirty}>Save rules</Button>
          <Button size="sm" variant="ghost" onClick={() => { setDraft(DEFAULT_RULES); setSaved(false); }}>Reset to defaults</Button>
          {saved && !dirty && <span role="status" className="text-xs font-medium text-success">Rules saved</span>}
        </div>
      </form>
    </Card>
  );
}

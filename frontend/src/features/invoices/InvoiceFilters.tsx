import { useEffect, useId, useState } from "react";
import { Button } from "../../components/ui/Button";
import { humanizeEnum } from "../../lib/utils";
import { BLOCKER_TYPES } from "../../types/common";
import { INVOICE_SOURCES, PAYMENT_STATUSES, WORKFLOW_STATUSES } from "../../types/invoice";
import { SOURCE_LABELS } from "./invoiceQuery";
import type { FilterValues } from "./invoiceQuery";

interface Props {
  applied: FilterValues;
  onApply: (values: FilterValues) => void;
  onReset: () => void;
}

const fieldCls = "h-10 w-full rounded-md border border-line bg-card px-3 text-sm";

export function InvoiceFilters({ applied, onApply, onReset }: Props) {
  const id = useId();
  const [draft, setDraft] = useState<FilterValues>(applied);
  useEffect(() => setDraft(applied), [applied]);

  const set = <K extends keyof FilterValues>(key: K, value: FilterValues[K] | "") =>
    setDraft((d) => ({ ...d, [key]: value === "" ? undefined : value }));
  const rangeInvalid = Boolean(draft.due_date_from && draft.due_date_to && draft.due_date_from > draft.due_date_to);

  const select = <K extends "payment_status" | "workflow_status" | "blocker_type" | "source">(key: K, label: string, options: readonly string[], display: (v: string) => string, allLabel: string) => (
    <div>
      <label htmlFor={`${id}-${key}`} className="mb-1 block text-xs font-medium text-muted">{label}</label>
      <select id={`${id}-${key}`} className={fieldCls} value={draft[key] ?? ""} onChange={(e) => set(key, e.target.value as FilterValues[K] | "")}>
        <option value="">{allLabel}</option>
        {options.map((o) => <option key={o} value={o}>{display(o)}</option>)}
      </select>
    </div>
  );

  return (
    <form
      aria-label="Invoice filters"
      className="rounded-[var(--radius-card)] border border-line bg-card p-4"
      onSubmit={(e) => {
        e.preventDefault();
        if (!rangeInvalid) onApply(draft);
      }}
    >
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {select("payment_status", "Payment status", PAYMENT_STATUSES, humanizeEnum, "All")}
        {select("workflow_status", "Workflow status", WORKFLOW_STATUSES, humanizeEnum, "All")}
        {select("blocker_type", "Blocker type", BLOCKER_TYPES, humanizeEnum, "All")}
        {select("source", "Source", INVOICE_SOURCES, (v) => SOURCE_LABELS[v as keyof typeof SOURCE_LABELS], "All")}
        <div>
          <label htmlFor={`${id}-from`} className="mb-1 block text-xs font-medium text-muted">Due date from</label>
          <input id={`${id}-from`} type="date" className={fieldCls} value={draft.due_date_from ?? ""} onChange={(e) => set("due_date_from", e.target.value)} />
        </div>
        <div>
          <label htmlFor={`${id}-to`} className="mb-1 block text-xs font-medium text-muted">Due date to</label>
          <input id={`${id}-to`} type="date" className={fieldCls} value={draft.due_date_to ?? ""} onChange={(e) => set("due_date_to", e.target.value)} aria-invalid={rangeInvalid} />
        </div>
        <label className="flex h-10 items-center gap-2 self-end text-sm">
          <input type="checkbox" className="size-4 accent-brand" checked={draft.overdue_only === true} onChange={(e) => set("overdue_only", e.target.checked ? true : "")} />
          Overdue only
        </label>
      </div>
      {rangeInvalid && <p role="alert" className="mt-3 text-sm text-danger">“Due date from” must not be after “Due date to”.</p>}
      <div className="mt-4 flex justify-end gap-3">
        <Button variant="outline" size="sm" onClick={onReset}>Reset filters</Button>
        <Button type="submit" size="sm" disabled={rangeInvalid}>Apply filters</Button>
      </div>
    </form>
  );
}

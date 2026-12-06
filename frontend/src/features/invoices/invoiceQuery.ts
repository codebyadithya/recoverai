import { BLOCKER_TYPES } from "../../types/common";
import {
  INVOICE_SORT_FIELDS,
  INVOICE_SOURCES,
  PAYMENT_STATUSES,
  WORKFLOW_STATUSES,
} from "../../types/invoice";
import type { InvoiceListParams } from "../../types/invoice";

export const PAGE_SIZE = 25;

export const SORT_LABELS: Record<(typeof INVOICE_SORT_FIELDS)[number], string> = {
  due_date: "Due date",
  invoice_date: "Invoice date",
  amount_paise: "Invoice amount",
  customer_name: "Customer",
  invoice_number: "Invoice number",
  created_at: "Date added",
};

export const SOURCE_LABELS = { DEMO: "Demo", CSV: "CSV import", MANUAL: "Manual" } as const;

const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;

function oneOf<T extends string>(allowed: readonly T[], v: string | null): T | undefined {
  return v !== null && (allowed as readonly string[]).includes(v) ? (v as T) : undefined;
}

/** Parse the page URL into backend query params. Unsupported/garbage values are dropped, never forwarded. */
export function parseInvoiceQuery(sp: URLSearchParams): InvoiceListParams {
  const p: InvoiceListParams = {};
  const search = sp.get("search")?.trim();
  if (search) p.search = search;
  const payment = oneOf(PAYMENT_STATUSES, sp.get("payment_status"));
  if (payment) p.payment_status = payment;
  const workflow = oneOf(WORKFLOW_STATUSES, sp.get("workflow_status"));
  if (workflow) p.workflow_status = workflow;
  const blocker = oneOf(BLOCKER_TYPES, sp.get("blocker_type"));
  if (blocker) p.blocker_type = blocker;
  const source = oneOf(INVOICE_SOURCES, sp.get("source"));
  if (source) p.source = source;
  if (sp.get("overdue_only") === "true") p.overdue_only = true;
  const from = sp.get("due_date_from");
  if (from && DATE_RE.test(from)) p.due_date_from = from;
  const to = sp.get("due_date_to");
  if (to && DATE_RE.test(to)) p.due_date_to = to;
  const sortBy = oneOf(INVOICE_SORT_FIELDS, sp.get("sort_by"));
  if (sortBy) {
    p.sort_by = sortBy;
    p.sort_order = sp.get("sort_order") === "desc" ? "desc" : "asc";
  }
  const offset = Number.parseInt(sp.get("offset") ?? "", 10);
  if (Number.isInteger(offset) && offset > 0) p.offset = offset;
  return p;
}

export function toSearchParams(p: InvoiceListParams): URLSearchParams {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(p)) {
    if (v === undefined || v === "" || v === false || k === "limit") continue;
    if (k === "offset" && v === 0) continue;
    sp.set(k, String(v));
  }
  return sp;
}

/** The filter keys (everything except search, sorting and paging) used by the filter panel. */
export type FilterValues = Pick<InvoiceListParams, "payment_status" | "workflow_status" | "blocker_type" | "source" | "overdue_only" | "due_date_from" | "due_date_to">;

export function pickFilters(p: InvoiceListParams): FilterValues {
  return {
    payment_status: p.payment_status,
    workflow_status: p.workflow_status,
    blocker_type: p.blocker_type,
    source: p.source,
    overdue_only: p.overdue_only,
    due_date_from: p.due_date_from,
    due_date_to: p.due_date_to,
  };
}

export function hasActiveFilters(p: InvoiceListParams): boolean {
  return Object.values(pickFilters(p)).some(Boolean) || Boolean(p.search);
}

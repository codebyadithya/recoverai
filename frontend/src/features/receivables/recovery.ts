import type { BadgeVariant } from "../../components/ui/Badge";
import type { Invoice } from "../../types/invoice";
import type { AgeingRow } from "../../components/charts/Charts";
import type { DashboardSummary } from "../../types/dashboard";

/**
 * Rule-based (not AI) prioritisation helpers. They only re-present backend fields; the outputs are labelled
 * "suggested" in the UI and never change an invoice.
 */
export type RiskLevel = "Critical" | "High" | "Medium" | "Low";

export function daysOverdue(inv: Invoice): number {
  return typeof inv.days_overdue === "number" && inv.days_overdue > 0 ? inv.days_overdue : 0;
}

export function riskLevel(inv: Invoice): RiskLevel {
  const d = daysOverdue(inv);
  if (d > 90) return "Critical";
  if (d >= 60) return "High";
  if (d >= 30) return "Medium";
  return "Low";
}
export const RISK_VARIANT: Record<RiskLevel, BadgeVariant> = { Critical: "danger", High: "warning", Medium: "info", Low: "default" };

const BLOCKER_ACTION: Record<string, string> = {
  MISSING_PO: "Request the purchase order",
  MISSING_GRN: "Collect the goods receipt note",
  INVOICE_MISMATCH: "Reconcile invoice details",
  QUANTITY_DISPUTE: "Resolve the quantity dispute",
  APPROVAL_PENDING: "Chase the pending approval",
  PROMISE_TO_PAY: "Track the promised payment date",
  CLAIMED_ALREADY_PAID: "Verify the claimed payment",
  WRONG_CONTACT: "Update the customer contact",
};

export function nextAction(inv: Invoice, escalateAfterDays = 30, msmeReviewAfterDays = 60): string {
  if (inv.blocker_type && BLOCKER_ACTION[inv.blocker_type]) return BLOCKER_ACTION[inv.blocker_type]!;
  const d = daysOverdue(inv);
  if (d >= msmeReviewAfterDays) return "Review for formal escalation";
  if (d >= escalateAfterDays) return "Escalate to resolution team";
  if (d > 0) return "AI voice follow-up";
  return "Monitor until due date";
}

export function outstanding(inv: Invoice): number {
  return typeof inv.balance_due_paise === "number" ? inv.balance_due_paise : inv.amount_paise - (inv.paid_amount_paise ?? 0);
}

const BUCKET_LABELS: Record<string, string> = { "1-30": "1–30 days overdue", "31-60": "31–60 days overdue", "61-90": "61–90 days overdue", "90+": "90+ days overdue", "91+": "90+ days overdue" };

/** Current (= outstanding minus overdue, both backend totals) followed by the backend's overdue buckets. */
export function ageingRows(summary: DashboardSummary): AgeingRow[] {
  const current = Math.max(0, summary.total_outstanding_amount_paise - summary.total_overdue_amount_paise);
  return [
    { key: "current", label: "Current (not yet due)", amountPaise: current, count: null, tone: "current" },
    ...(summary.ageing_buckets ?? []).map((b) => ({ key: b.bucket, label: BUCKET_LABELS[b.bucket] ?? b.label ?? b.bucket, amountPaise: b.outstanding_amount_paise, count: b.invoice_count, tone: "overdue" as const })),
  ];
}

/** Paid ÷ invoiced, both backend totals. Null when nothing is invoiced. */
export function recoveryRate(summary: DashboardSummary): number | null {
  if (summary.total_invoiced_amount_paise <= 0) return null;
  return Math.round((summary.total_paid_amount_paise / summary.total_invoiced_amount_paise) * 1000) / 10;
}

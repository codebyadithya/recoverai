import { Badge } from "./Badge";
import type { BadgeVariant } from "./Badge";
import { humanizeEnum } from "../../lib/utils";

export type StatusKind = "payment" | "workflow" | "task" | "priority" | "blocker";

interface StatusDef { label: string; variant: BadgeVariant }

const MAP: Record<StatusKind, Record<string, StatusDef>> = {
  payment: {
    UNPAID: { label: "Unpaid", variant: "danger" },
    PARTIALLY_PAID: { label: "Partially Paid", variant: "warning" },
    PAID: { label: "Paid", variant: "success" },
    CANCELLED: { label: "Cancelled", variant: "default" },
  },
  workflow: {
    NOT_STARTED: { label: "Not Started", variant: "default" },
    IN_PROGRESS: { label: "In Progress", variant: "info" },
    ACTION_REQUIRED: { label: "Action Required", variant: "danger" },
    AWAITING_CUSTOMER: { label: "Awaiting Customer", variant: "warning" },
    CLOSED: { label: "Closed", variant: "success" },
  },
  task: {
    OPEN: { label: "Open", variant: "info" },
    IN_PROGRESS: { label: "In Progress", variant: "info" },
    AWAITING_APPROVAL: { label: "Awaiting Approval", variant: "warning" },
    COMPLETED: { label: "Completed", variant: "success" },
    CANCELLED: { label: "Cancelled", variant: "default" },
  },
  priority: {
    LOW: { label: "Low", variant: "default" },
    MEDIUM: { label: "Medium", variant: "info" },
    HIGH: { label: "High", variant: "warning" },
    URGENT: { label: "Urgent", variant: "danger" },
  },
  blocker: {
    MISSING_PO: { label: "Missing Purchase Order", variant: "warning" },
    MISSING_GRN: { label: "Missing Goods Receipt Note", variant: "warning" },
    INVOICE_MISMATCH: { label: "Invoice Mismatch", variant: "danger" },
    QUANTITY_DISPUTE: { label: "Quantity Dispute", variant: "danger" },
    APPROVAL_PENDING: { label: "Approval Pending", variant: "info" },
    PROMISE_TO_PAY: { label: "Promise to Pay", variant: "success" },
    CLAIMED_ALREADY_PAID: { label: "Claimed Already Paid", variant: "warning" },
    WRONG_CONTACT: { label: "Wrong Contact", variant: "warning" },
    NO_COMMITMENT: { label: "No Commitment", variant: "danger" },
    OTHER: { label: "Other", variant: "default" },
  },
};

interface StatusBadgeProps {
  kind: StatusKind;
  status: string;
  className?: string;
}

export function StatusBadge({ kind, status, className }: StatusBadgeProps) {
  const def = MAP[kind][status];
  if (def) return <Badge variant={def.variant} className={className}>{def.label}</Badge>;
  // Unknown value: neutral fallback; original value preserved in the tooltip.
  return (
    <Badge variant="default" title={`Unrecognised value: ${status}`} className={className}>
      {status ? humanizeEnum(status) : "Unknown"}
    </Badge>
  );
}

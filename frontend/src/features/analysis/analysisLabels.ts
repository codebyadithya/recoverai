import type { BadgeVariant } from "../../components/ui/Badge";
import { humanizeEnum } from "../../lib/utils";

export interface Label { label: string; variant: BadgeVariant; description?: string }

export const BLOCKER_LABELS: Record<string, Label> = {
  MISSING_PO: { label: "Missing Purchase Order", variant: "warning" },
  MISSING_GRN: { label: "Missing Goods Receipt Note", variant: "warning" },
  INVOICE_MISMATCH: { label: "Invoice Discrepancy", variant: "danger" },
  QUANTITY_DISPUTE: { label: "Quantity Dispute", variant: "danger" },
  APPROVAL_PENDING: { label: "Approval Pending", variant: "info" },
  PROMISE_TO_PAY: { label: "Promise to Pay", variant: "info" },
  CLAIMED_ALREADY_PAID: { label: "Customer Claims Payment Made", variant: "warning" },
  WRONG_CONTACT: { label: "Wrong Contact", variant: "warning" },
  NO_COMMITMENT: { label: "No Commitment", variant: "danger" },
  OTHER: { label: "Other Reason", variant: "default" },
  UNDETERMINED: { label: "Reason Not Yet Established", variant: "default" },
};

export const OUTCOME_LABELS: Record<string, string> = {
  PROMISE_TO_PAY: "Promise to pay",
  CLAIMED_ALREADY_PAID: "Customer says it has paid",
  MISSING_DOCUMENT: "Missing document",
  INVOICE_DISPUTE: "Invoice dispute",
  APPROVAL_PENDING: "Approval pending",
  WRONG_CONTACT: "Wrong contact",
  DISCOUNT_REQUEST: "Discount requested",
  REQUESTED_HUMAN: "Customer asked for a person",
  NO_COMMITMENT: "No commitment",
  OTHER: "Other",
  UNCLEAR: "Unclear",
};

export const ACTION_LABELS: Record<string, string> = {
  VERIFY_AND_SEND_DOCUMENT: "Verify and send the document",
  REVIEW_INVOICE_DISCREPANCY: "Review the invoice discrepancy",
  VERIFY_DELIVERY_RECORD: "Verify the delivery record",
  CHECK_PAYMENT_LEDGER: "Check the payment ledger",
  CHECK_APPROVAL_STATUS: "Check the approval status",
  SCHEDULE_FOLLOW_UP: "Schedule a follow-up",
  CONTACT_CORRECT_PERSON: "Contact the correct person",
  ESCALATE_TO_FINANCE: "Escalate to finance",
  MANUAL_REVIEW: "Manual review",
  NO_ACTION_RECOMMENDED: "No action recommended",
};

export const TASK_TYPE_LABELS: Record<string, string> = {
  VERIFY_AND_SEND_DOCUMENT: "Verify and send document",
  REVIEW_INVOICE_DISPUTE: "Review invoice dispute",
  VERIFY_PAYMENT: "Verify payment",
  SCHEDULE_FOLLOW_UP: "Schedule follow-up",
  CONTACT_CORRECT_PERSON: "Contact correct person",
  MANUAL_REVIEW: "Manual review",
};

export const REVIEW_STATUS_LABELS: Record<string, Label> = {
  AWAITING_REVIEW: { label: "Awaiting review", variant: "warning" },
  APPROVED: { label: "Approved", variant: "success" },
  REJECTED: { label: "Rejected", variant: "danger" },
  MANUAL_REVIEW_REQUIRED: { label: "Manual review required", variant: "info" },
};

/** Readable fallback for values this build doesn't know; callers must not present these as confirmed. */
export const labelOrFallback = (map: Record<string, string>, v: string | null | undefined): string =>
  v ? (map[v] ?? humanizeEnum(v)) : "Not provided";

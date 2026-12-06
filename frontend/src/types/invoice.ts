import type { BlockerType } from "./common";

export type PaymentStatus = "UNPAID" | "PARTIALLY_PAID" | "PAID" | "CANCELLED";

export type WorkflowStatus =
  | "NOT_STARTED"
  | "IN_PROGRESS"
  | "ACTION_REQUIRED"
  | "AWAITING_CUSTOMER"
  | "CLOSED";

export type InvoiceSource = "DEMO" | "CSV" | "MANUAL";

export const PAYMENT_STATUSES: readonly PaymentStatus[] = ["UNPAID", "PARTIALLY_PAID", "PAID", "CANCELLED"];
export const WORKFLOW_STATUSES: readonly WorkflowStatus[] = ["NOT_STARTED", "IN_PROGRESS", "ACTION_REQUIRED", "AWAITING_CUSTOMER", "CLOSED"];
export const INVOICE_SOURCES: readonly InvoiceSource[] = ["DEMO", "CSV", "MANUAL"];

export interface Invoice {
  id: string;
  invoice_number: string;
  customer_name: string;
  contact_name?: string | null;
  contact_email?: string | null;
  contact_phone?: string | null;
  /** Integer paise. 12500000 paise = ₹1,25,000. Never treat as rupees. */
  amount_paise: number;
  /**
   * B2 fields. NOT present in the B1 backend contract (docs/API_CONTRACT.md on
   * origin/feature/backend-foundation); optional until B2 lands. The UI shows "—" when absent.
   */
  paid_amount_paise?: number | null;
  balance_due_paise?: number | null;
  days_overdue?: number | null;
  currency: string;
  invoice_date: string;
  due_date: string;
  payment_status: PaymentStatus;
  workflow_status: WorkflowStatus;
  blocker_type?: BlockerType | null;
  source: InvoiceSource;
  is_demo: boolean;
  created_at: string;
  updated_at: string;
}

export const INVOICE_SORT_FIELDS = [
  "due_date",
  "invoice_date",
  "amount_paise",
  "customer_name",
  "invoice_number",
  "created_at",
] as const;
export type InvoiceSortField = (typeof INVOICE_SORT_FIELDS)[number];
export type SortOrder = "asc" | "desc";

/** Query parameters for GET /api/invoices (B2, assumed from the F2 spec). */
export interface InvoiceListParams {
  search?: string;
  payment_status?: PaymentStatus;
  workflow_status?: WorkflowStatus;
  blocker_type?: BlockerType;
  source?: InvoiceSource;
  overdue_only?: boolean;
  due_date_from?: string;
  due_date_to?: string;
  sort_by?: InvoiceSortField;
  sort_order?: SortOrder;
  limit?: number;
  offset?: number;
}

/** Invoice timeline event (B2, shape assumed; reconcile with docs/API_CONTRACT.md). */
export interface InvoiceTimelineEvent {
  id: string;
  invoice_id?: string;
  event_type: string;
  title: string;
  description?: string | null;
  metadata?: Record<string, unknown> | null;
  created_at: string;
}

export interface SeedResponse {
  inserted_count: number;
  skipped_count: number;
  total_count: number;
}

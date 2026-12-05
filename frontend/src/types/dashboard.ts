/**
 * GET /api/dashboard/summary (B2). Field names are taken from the F2 spec; the
 * ageing bucket item shape and the invoiced/paid/as_of_date names are ASSUMED
 * until docs/API_CONTRACT.md documents B2. All amounts are integer paise.
 */
export interface AgeingBucket {
  /** Bucket key as returned by the backend, e.g. "1-30", "31-60", "61-90", "90+". */
  bucket: string;
  label?: string | null;
  invoice_count: number;
  outstanding_amount_paise: number;
}

export interface DashboardSummary {
  as_of_date?: string | null;
  total_invoice_count: number;
  unpaid_invoice_count: number;
  partially_paid_invoice_count: number;
  paid_invoice_count: number;
  overdue_invoice_count: number;
  due_soon_invoice_count: number;
  unresolved_blocker_count: number;
  open_task_count: number;
  total_invoiced_amount_paise: number;
  total_paid_amount_paise: number;
  total_outstanding_amount_paise: number;
  total_overdue_amount_paise: number;
  ageing_buckets: AgeingBucket[];
}

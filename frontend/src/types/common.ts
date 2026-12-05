export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface HealthResponse {
  status: string;
  service: string;
  database: string;
  timestamp_utc: string;
}

/** Known blocker types agreed with the backend. */
export type BlockerType =
  | "MISSING_PO"
  | "MISSING_GRN"
  | "INVOICE_MISMATCH"
  | "QUANTITY_DISPUTE"
  | "APPROVAL_PENDING"
  | "PROMISE_TO_PAY"
  | "CLAIMED_ALREADY_PAID"
  | "WRONG_CONTACT"
  | "NO_COMMITMENT"
  | "OTHER";

export const BLOCKER_TYPES: readonly BlockerType[] = [
  "MISSING_PO",
  "MISSING_GRN",
  "INVOICE_MISMATCH",
  "QUANTITY_DISPUTE",
  "APPROVAL_PENDING",
  "PROMISE_TO_PAY",
  "CLAIMED_ALREADY_PAID",
  "WRONG_CONTACT",
  "NO_COMMITMENT",
  "OTHER",
];

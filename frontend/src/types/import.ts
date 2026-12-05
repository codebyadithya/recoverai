export type ImportRowStatus = "CREATED" | "SKIPPED_EXISTING" | "SKIPPED_DUPLICATE_IN_FILE" | "REJECTED";

export interface ImportRowResult {
  row_number: number;
  invoice_number?: string | null;
  /** Known values are listed in ImportRowStatus; unknown strings are tolerated by the UI. */
  status: ImportRowStatus | (string & {});
  message?: string | null;
}

/** POST /api/invoices/import response (B2, per the F2 spec). */
export interface ImportResponse {
  status: string;
  total_rows: number;
  created_count: number;
  skipped_existing_count: number;
  skipped_duplicate_in_file_count: number;
  rejected_count: number;
  results: ImportRowResult[];
}

export const CSV_REQUIRED_COLUMNS = ["invoice_number", "customer_name", "amount_inr", "invoice_date", "due_date"] as const;
export const CSV_OPTIONAL_COLUMNS = ["contact_name", "contact_email", "contact_phone", "paid_amount_inr"] as const;
export const CSV_MAX_BYTES = 5 * 1024 * 1024;

/** Header-only template, so no sample row can be imported by accident. */
export const CSV_TEMPLATE = `${[...CSV_REQUIRED_COLUMNS, ...CSV_OPTIONAL_COLUMNS].join(",")}\r\n`;

export type FileCheck = { ok: true } | { ok: false; message: string };

/** Lightweight pre-checks only; the backend remains the authority on file contents. */
export function checkCsvFile(file: File | null): FileCheck {
  if (!file) return { ok: false, message: "Choose a CSV file to import." };
  if (!file.name.toLowerCase().endsWith(".csv")) return { ok: false, message: "Only .csv files are supported." };
  if (file.size === 0) return { ok: false, message: "This file is empty." };
  if (file.size > CSV_MAX_BYTES) return { ok: false, message: "This file is larger than the 5 MB limit." };
  return { ok: true };
}

export function downloadCsvTemplate(): void {
  const url = URL.createObjectURL(new Blob([CSV_TEMPLATE], { type: "text/csv;charset=utf-8" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = "recoverai-invoice-template.csv";
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

const inrWhole = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
const inrFull = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", minimumFractionDigits: 2, maximumFractionDigits: 2 });

/**
 * Format integer paise as INR using integer arithmetic only (no float division).
 * 12500000 -> ₹1,25,000 (whole rupees) or ₹1,25,000.00 (withPaise).
 */
export function formatPaise(paise: number, opts: { withPaise?: boolean } = {}): string {
  if (!Number.isFinite(paise) || !Number.isInteger(paise)) return "—";
  const negative = paise < 0;
  const abs = BigInt(Math.abs(paise));
  const rupees = abs / 100n;
  const rem = Number(abs % 100n);
  // BigInt is accepted by Intl.NumberFormat, so large values stay exact.
  const base = opts.withPaise ? inrFull.format(rupees) : inrWhole.format(rupees);
  const out = opts.withPaise ? base.replace(/\.00$/, `.${String(rem).padStart(2, "0")}`) : base;
  return negative ? `-${out}` : out;
}

function parseDate(value: string): Date | null {
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? null : d;
}

/** Date-only strings (YYYY-MM-DD) are shown as-is in calendar terms, without timezone shift. */
export function formatDate(value: string | null | undefined): string {
  if (!value) return "—";
  const dateOnly = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  const d = dateOnly ? new Date(Date.UTC(+dateOnly[1]!, +dateOnly[2]! - 1, +dateOnly[3]!)) : parseDate(value);
  if (!d) return "—";
  return new Intl.DateTimeFormat("en-IN", { day: "2-digit", month: "short", year: "numeric", timeZone: dateOnly ? "UTC" : undefined }).format(d);
}

/** Business timezone: UTC timestamps are always shown in IST, regardless of the device timezone. */
export const BUSINESS_TIMEZONE = "Asia/Kolkata";

export function formatTimestamp(value: string | null | undefined): string {
  if (!value) return "—";
  const d = parseDate(value);
  if (!d) return "—";
  return new Intl.DateTimeFormat("en-IN", { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", hour12: true, timeZone: BUSINESS_TIMEZONE }).format(d);
}

export function formatInvoiceLabel(invoiceNumber: string, customerName?: string | null): string {
  return customerName ? `${invoiceNumber} · ${customerName}` : invoiceNumber;
}

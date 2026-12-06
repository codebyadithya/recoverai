import type { Invoice } from "../../types/invoice";

/**
 * Presentation-level checks on the number stored on an invoice. These only decide what the UI will *offer*;
 * the backend's E.164 allowlist stays authoritative and is never duplicated here.
 */
export type DestinationAssessment =
  | { state: "valid"; e164: string; display: string; masked: string }
  | { state: "missing" }
  | { state: "invalid" }
  | { state: "placeholder" }
  | { state: "demo" };

const E164 = /^\+[1-9]\d{7,14}$/;

/** Strip the formatting people type (spaces, dashes, dots, brackets) without changing the digits. */
export function normalizePhone(raw: string): string {
  return raw.trim().replace(/[\s\-.()]/g, "");
}

export function isE164(value: string): boolean {
  return E164.test(value);
}

/** Obvious placeholder subscriber numbers (all one digit, ascending runs, 555 fictional ranges). */
export function looksLikePlaceholder(e164: string): boolean {
  const digits = e164.slice(1);
  const tail = digits.slice(-8);
  if (/^(\d)\1{5,}$/.test(tail)) return true;
  if (/1234567|2345678|3456789|0123456/.test(digits)) return true;
  if (/555\d{4}$/.test(digits) || /^1\d{3}555/.test(digits)) return true;
  if (/^0+$/.test(tail)) return true;
  return false;
}

/** "+919876543210" -> "+91 98765 43210"; other countries stay as "+CC rest". */
export function formatE164(e164: string): string {
  if (/^\+91\d{10}$/.test(e164)) return `+91 ${e164.slice(3, 8)} ${e164.slice(8)}`;
  return e164;
}

/** Keeps the country prefix and last two digits only. */
export function maskPhone(e164: string): string {
  const cc = /^\+91/.test(e164) ? "+91" : e164.slice(0, 3);
  return `${cc} ••••• ••${e164.slice(-2)}`;
}

export function assessDestination(invoice: Pick<Invoice, "contact_phone" | "is_demo">): DestinationAssessment {
  // Synthetic demo records are never dialled, whatever number they carry.
  if (invoice.is_demo) return { state: "demo" };
  const raw = invoice.contact_phone;
  if (!raw || !raw.trim()) return { state: "missing" };
  const e164 = normalizePhone(raw);
  if (!isE164(e164)) return { state: "invalid" };
  if (looksLikePlaceholder(e164)) return { state: "placeholder" };
  return { state: "valid", e164, display: formatE164(e164), masked: maskPhone(e164) };
}

export const DESTINATION_PROBLEM: Record<Exclude<DestinationAssessment["state"], "valid">, { title: string; message: string }> = {
  demo: { title: "Demo record", message: "This is a synthetic demonstration record. RecoverAI will not place a real call to its placeholder contact number." },
  missing: { title: "No phone number", message: "This invoice has no contact phone number. Add one to the customer record before calling." },
  invalid: { title: "Number can't be dialled", message: "The stored number isn't in international (E.164) format, for example +919876543210. Correct it before calling." },
  placeholder: { title: "Placeholder number", message: "The stored number looks like a placeholder, so RecoverAI won't offer it for dialling. Replace it with the customer's real number." },
};

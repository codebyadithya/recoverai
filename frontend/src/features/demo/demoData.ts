/**
 * SYNTHETIC DEMONSTRATION DATA. Nothing in this file comes from, or is sent to, a real accounting system,
 * government portal or customer. Every screen that renders it carries a visible Demo label.
 * Money is integer paise, like the rest of the app.
 */

export type IntegrationId = "zoho-books" | "tallyprime" | "quickbooks" | "xero" | "csv";
export type IntegrationAvailability = "demo" | "coming_soon" | "live";

export interface IntegrationDef {
  id: IntegrationId;
  name: string;
  vendor: string;
  category: string;
  description: string;
  availability: IntegrationAvailability;
  /** Monogram tile colours (no third-party logo files are bundled). */
  tile: { bg: string; fg: string; text: string };
  featured?: boolean;
}

export const INTEGRATIONS: readonly IntegrationDef[] = [
  { id: "zoho-books", name: "Zoho Books", vendor: "Zoho", category: "Cloud accounting", featured: true, availability: "demo",
    description: "Bring invoices, customers, payments and credit notes into RecoverAI while Zoho Books stays your accounting source of truth.",
    tile: { bg: "#e8f1ff", fg: "#1a5fd0", text: "ZB" } },
  { id: "tallyprime", name: "TallyPrime", vendor: "Tally Solutions", category: "Desktop accounting", availability: "coming_soon",
    description: "Read outstanding receivables and party ledgers from TallyPrime through a local connector.",
    tile: { bg: "#fff4e0", fg: "#a85a00", text: "TP" } },
  { id: "quickbooks", name: "QuickBooks", vendor: "Intuit", category: "Cloud accounting", availability: "coming_soon",
    description: "Monitor open invoices and customer balances from QuickBooks Online.",
    tile: { bg: "#e6f6ea", fg: "#1d7a35", text: "QB" } },
  { id: "xero", name: "Xero", vendor: "Xero", category: "Cloud accounting", availability: "coming_soon",
    description: "Sync receivables and payment status from Xero for follow-up and resolution.",
    tile: { bg: "#e4f5fb", fg: "#0b7ea8", text: "XE" } },
  { id: "csv", name: "CSV import", vendor: "RecoverAI", category: "File import", availability: "live",
    description: "Upload invoices exported from any system. Validated row by row by the RecoverAI backend.",
    tile: { bg: "#eef2f8", fg: "#334155", text: "CSV" } },
];

export interface DemoOrg { id: string; name: string; country: string; currency: string; gstin: string; invoices: number }

export const ZOHO_DEMO_ORGS: readonly DemoOrg[] = [
  { id: "SAMPLE-60010234", name: "Sahyadri Test Supplies Pvt. Ltd.", country: "India", currency: "INR", gstin: "29SAMPLE0000Z1", invoices: 148 },
  { id: "SAMPLE-60010877", name: "Kaveri Industrial Components (Sample)", country: "India", currency: "INR", gstin: "29SAMPLE0001Z2", invoices: 63 },
  { id: "SAMPLE-60011452", name: "Deccan Packaging LLP (Sample)", country: "India", currency: "INR", gstin: "29SAMPLE0002Z3", invoices: 37 },
];

export const ZOHO_READ_SCOPES = [
  { label: "Invoices", detail: "Invoice number, dates, line totals and status" },
  { label: "Customers and contacts", detail: "Customer name, billing contact, email and phone" },
  { label: "Payments", detail: "Payments received and their allocation to invoices" },
  { label: "Credit notes", detail: "Credit notes applied against invoices" },
  { label: "Outstanding balances", detail: "Balance due per invoice and per customer" },
] as const;

export const ZOHO_WRITE_SCOPES = [
  { label: "Payment-resolution updates", detail: "Proposed only; applied after a person approves" },
  { label: "Follow-up activity", detail: "A note recording that a follow-up took place" },
  { label: "Approved notes or status updates", detail: "Only notes a reviewer has approved" },
] as const;

export interface FieldMapping { source: string; target: string; sample: string; status: "mapped" | "review" }

export const ZOHO_FIELD_MAPPINGS: readonly FieldMapping[] = [
  { source: "invoice_number", target: "Invoice number", sample: "INV-000482", status: "mapped" },
  { source: "customer_name", target: "Customer", sample: "ABC Foods Pvt. Ltd.", status: "mapped" },
  { source: "due_date", target: "Due date", sample: "2026-10-15", status: "mapped" },
  { source: "total", target: "Invoice amount", sample: "₹1,25,000.00", status: "mapped" },
  { source: "payment_made", target: "Paid amount", sample: "₹25,000.00", status: "mapped" },
  { source: "balance", target: "Outstanding balance", sample: "₹1,00,000.00", status: "mapped" },
  { source: "contact_persons[0]", target: "Customer contact", sample: "Primary contact (email, phone)", status: "review" },
];

export const ZOHO_SYNC_PREVIEW = {
  totalInvoices: 148,
  customers: 41,
  overdue: 29,
  partiallyPaid: 12,
  fullyPaid: 87,
  outstandingPaise: 4_87_35_000_00,
};

/** Six months of synthetic receivables movement, used only by the Demo trend chart. */
export const DEMO_TREND: readonly { month: string; outstanding: number; collected: number; overdue: number }[] = [
  { month: "Jul", outstanding: 42_80_000_00, collected: 18_40_000_00, overdue: 11_20_000_00 },
  { month: "Aug", outstanding: 45_10_000_00, collected: 20_15_000_00, overdue: 12_60_000_00 },
  { month: "Sep", outstanding: 47_60_000_00, collected: 19_30_000_00, overdue: 14_90_000_00 },
  { month: "Oct", outstanding: 44_90_000_00, collected: 23_70_000_00, overdue: 13_10_000_00 },
  { month: "Nov", outstanding: 41_20_000_00, collected: 25_90_000_00, overdue: 10_80_000_00 },
  { month: "Dec", outstanding: 39_40_000_00, collected: 27_20_000_00, overdue: 9_70_000_00 },
];
export const DEMO_COLLECTED_THIS_MONTH_PAISE = 27_20_000_00;

export type ChecklistValue = "unreviewed" | "verified" | "missing" | "manual";

export const MSME_CHECKLIST = [
  { id: "udyam", label: "Claimant's MSME classification and Udyam registration verified" },
  { id: "classification", label: "Enterprise's relevant classification supported" },
  { id: "invoice_docs", label: "Invoice and supporting documentation available" },
  { id: "delivery", label: "Evidence of supply, delivery or service acceptance" },
  { id: "terms", label: "Contractual payment terms available" },
  { id: "reconciled", label: "Outstanding balance reconciled" },
  { id: "adjustments", label: "Payments, credit notes, disputes or adjustments accounted for" },
  { id: "correspondence", label: "Necessary correspondence and evidence available" },
  { id: "timeline", label: "Claim timeline and applicable statutory requirements reviewed by an authorised person" },
] as const;
export type ChecklistId = (typeof MSME_CHECKLIST)[number]["id"];

export interface MsmeDemoCase {
  id: string;
  buyer: string;
  invoiceNumber: string;
  invoiceDate: string;
  dueDate: string;
  daysOverdue: number;
  outstandingPaise: number;
  invoiceAmountPaise: number;
  udyam: string | null;
  udyamCategory: string | null;
  evidence: { label: string; available: boolean }[];
  communications: { date: string; text: string }[];
  /** Pre-filled checklist facts the demo pretends were imported; the rest start unreviewed. */
  prefill: Partial<Record<ChecklistId, ChecklistValue>>;
}

export const MSME_DEMO_CASES: readonly MsmeDemoCase[] = [
  { id: "msme-1", buyer: "Northwind Retail Pvt. Ltd.", invoiceNumber: "SAMPLE-INV-2041", invoiceDate: "2026-07-02", dueDate: "2026-08-01", daysOverdue: 127, outstandingPaise: 8_45_000_00, invoiceAmountPaise: 9_20_000_00,
    udyam: "UDYAM-KR-00-0000001 (sample)", udyamCategory: "Small (sample)",
    evidence: [{ label: "Tax invoice", available: true }, { label: "Purchase order", available: true }, { label: "Signed delivery challan", available: true }, { label: "Goods receipt note", available: false }],
    communications: [{ date: "2026-08-05", text: "Payment reminder sent by email." }, { date: "2026-09-12", text: "Customer said invoice is with their approvals team." }, { date: "2026-10-20", text: "AI voice follow-up: customer could not give a payment date." }],
    prefill: { udyam: "verified", invoice_docs: "verified" } },
  { id: "msme-2", buyer: "Bluepeak Hospitality LLP", invoiceNumber: "SAMPLE-INV-1987", invoiceDate: "2026-06-11", dueDate: "2026-07-11", daysOverdue: 148, outstandingPaise: 3_60_000_00, invoiceAmountPaise: 3_60_000_00,
    udyam: "UDYAM-KR-00-0000002 (sample)", udyamCategory: "Micro (sample)",
    evidence: [{ label: "Tax invoice", available: true }, { label: "Service acceptance email", available: true }, { label: "Contract with payment terms", available: true }],
    communications: [{ date: "2026-07-15", text: "Reminder sent." }, { date: "2026-08-30", text: "Follow-up call: no response." }, { date: "2026-10-02", text: "Second reminder with statement of account." }],
    prefill: { udyam: "verified", classification: "verified", invoice_docs: "verified", terms: "verified" } },
  { id: "msme-3", buyer: "Metro Builders & Co.", invoiceNumber: "SAMPLE-INV-2102", invoiceDate: "2026-08-04", dueDate: "2026-09-03", daysOverdue: 94, outstandingPaise: 12_75_000_00, invoiceAmountPaise: 15_00_000_00,
    udyam: null, udyamCategory: null,
    evidence: [{ label: "Tax invoice", available: true }, { label: "Delivery proof", available: false }, { label: "Purchase order", available: true }],
    communications: [{ date: "2026-09-10", text: "Customer raised a quantity dispute on 2 line items." }, { date: "2026-10-18", text: "Partial payment of ₹2,25,000 received." }],
    prefill: { udyam: "missing", adjustments: "manual" } },
  { id: "msme-4", buyer: "Coastal Agro Exports", invoiceNumber: "SAMPLE-INV-2177", invoiceDate: "2026-08-28", dueDate: "2026-09-27", daysOverdue: 70, outstandingPaise: 5_10_000_00, invoiceAmountPaise: 5_10_000_00,
    udyam: "UDYAM-KR-00-0000004 (sample)", udyamCategory: "Small (sample)",
    evidence: [{ label: "Tax invoice", available: true }, { label: "E-way bill", available: true }, { label: "Goods receipt note", available: true }],
    communications: [{ date: "2026-10-01", text: "Reminder sent." }, { date: "2026-11-04", text: "Customer promised payment next week (not yet received)." }],
    prefill: {} },
  { id: "msme-5", buyer: "Sunrise Pharma Distributors", invoiceNumber: "SAMPLE-INV-2230", invoiceDate: "2026-09-20", dueDate: "2026-10-20", daysOverdue: 47, outstandingPaise: 2_40_000_00, invoiceAmountPaise: 2_40_000_00,
    udyam: "UDYAM-KR-00-0000005 (sample)", udyamCategory: "Micro (sample)",
    evidence: [{ label: "Tax invoice", available: true }],
    communications: [{ date: "2026-10-25", text: "Reminder sent." }],
    prefill: {} },
];

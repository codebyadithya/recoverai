import { render } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { vi } from "vitest";
import { routes } from "../src/app/router";
import type { Invoice } from "../src/types/invoice";

export interface Call { method: string; path: string; url: URL; init?: RequestInit }
type Handler = (call: Call) => unknown | Response | Promise<unknown | Response>;

export function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}
export const apiError = (status: number, code: string, message: string) => json({ error: { code, message, details: null } }, status);

/** Route-based fetch mock. Keys are "METHOD /path". Unhandled routes reject like a down server. */
export function mockApi(handlers: Record<string, Handler>) {
  const calls: Call[] = [];
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input));
    const method = (init?.method ?? "GET").toUpperCase();
    const call: Call = { method, path: url.pathname, url, init };
    calls.push(call);
    if (url.pathname === "/api/health" && !handlers["GET /api/health"]) {
      return json({ status: "ok", service: "recoverai-api", database: "ok", timestamp_utc: "2026-12-05T08:30:00Z" });
    }
    // Invoice pages also load this invoice's outbound-call history (read-only). Default: none, unless a test handles it.
    if (method === "GET" && url.pathname === "/api/outbound/calls" && !handlers["GET /api/outbound/calls"]) {
      return json({ items: [], total: 0, limit: 20, offset: 0 });
    }
    const h = handlers[`${method} ${url.pathname}`];
    if (!h) throw new TypeError("no handler");
    const out = await h(call);
    return out instanceof Response ? out : json(out);
  });
  vi.stubGlobal("fetch", fetchMock);
  return { calls, fetchMock, count: (key: string) => calls.filter((c) => `${c.method} ${c.path}` === key).length, last: (key: string) => calls.filter((c) => `${c.method} ${c.path}` === key).at(-1) };
}

export function renderAt(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  return { router, ...render(<RouterProvider router={router} />) };
}

export function makeInvoice(over: Partial<Invoice> = {}): Invoice {
  return {
    id: "inv-1",
    invoice_number: "INV-1042",
    customer_name: "ABC Foods Pvt. Ltd.",
    contact_name: "Ravi Kulkarni",
    contact_email: "accounts@abcfoods.example",
    contact_phone: "+91 90000 00001",
    amount_paise: 12500000,
    paid_amount_paise: 2500000,
    balance_due_paise: 10000000,
    days_overdue: 30,
    currency: "INR",
    invoice_date: "2026-09-21",
    due_date: "2026-11-05",
    payment_status: "PARTIALLY_PAID",
    workflow_status: "ACTION_REQUIRED",
    blocker_type: "MISSING_PO",
    source: "DEMO",
    is_demo: true,
    created_at: "2026-12-05T07:57:46.357751Z",
    updated_at: "2026-12-05T07:57:46.357754Z",
    ...over,
  };
}

export const page = (items: Invoice[], total = items.length, limit = 25, offset = 0) => ({ items, total, limit, offset });

export const summary = {
  as_of_date: "2026-12-05",
  total_invoice_count: 8,
  unpaid_invoice_count: 4,
  partially_paid_invoice_count: 1,
  paid_invoice_count: 2,
  overdue_invoice_count: 5,
  due_soon_invoice_count: 2,
  unresolved_blocker_count: 3,
  open_task_count: 6,
  total_invoiced_amount_paise: 50000000,
  total_paid_amount_paise: 12500000,
  total_outstanding_amount_paise: 37500000,
  total_overdue_amount_paise: 25000000,
  ageing_buckets: [
    { bucket: "1-30", invoice_count: 2, outstanding_amount_paise: 2500000 },
    { bucket: "31-60", invoice_count: 1, outstanding_amount_paise: 10000000 },
    { bucket: "61-90", invoice_count: 1, outstanding_amount_paise: 7500000 },
    { bucket: "90+", invoice_count: 1, outstanding_amount_paise: 5000000 },
  ],
};

export const csvFile = (name = "invoices.csv", body = "invoice_number\nINV-1\n") => new File([body], name, { type: "text/csv" });

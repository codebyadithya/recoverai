import { vi } from "vitest";
import { getInvoices, getInvoiceTimeline, importInvoices, request } from "../src/lib/api";
import { ApiError } from "../src/lib/api-error";
import { formatTimestamp } from "../src/lib/formatters";
import { apiError, csvFile, json } from "./helpers";

describe("F2 API client", () => {
  it("builds invoice queries: skips empty values and false booleans, keeps true booleans", async () => {
    const f = vi.fn().mockResolvedValue(json({ items: [], total: 0, limit: 25, offset: 0 }));
    vi.stubGlobal("fetch", f);
    await getInvoices({ search: "", payment_status: "PAID", overdue_only: false, limit: 25, offset: 0 });
    const url = new URL(f.mock.calls[0]![0] as string);
    expect(url.searchParams.get("payment_status")).toBe("PAID");
    expect(url.searchParams.has("search")).toBe(false);
    expect(url.searchParams.has("overdue_only")).toBe(false);
    expect(url.searchParams.get("offset")).toBe("0");
    await getInvoices({ overdue_only: true });
    expect(new URL(f.mock.calls[1]![0] as string).searchParams.get("overdue_only")).toBe("true");
  });

  it("encodes the invoice id in the timeline path", async () => {
    const f = vi.fn().mockResolvedValue(json({ items: [], total: 0, limit: 50, offset: 0 }));
    vi.stubGlobal("fetch", f);
    await getInvoiceTimeline("a/b");
    expect(String(f.mock.calls[0]![0])).toContain("/api/invoices/a%2Fb/timeline");
  });

  it("uploads multipart without a Content-Type header", async () => {
    const f = vi.fn().mockResolvedValue(json({ status: "completed", total_rows: 0, created_count: 0, skipped_existing_count: 0, skipped_duplicate_in_file_count: 0, rejected_count: 0, results: [] }));
    vi.stubGlobal("fetch", f);
    await importInvoices(csvFile());
    const init = f.mock.calls[0]![1] as RequestInit;
    expect(init.method).toBe("POST");
    expect(init.body).toBeInstanceOf(FormData);
    expect(new Headers(init.headers).has("Content-Type")).toBe(false);
  });

  it("parses the backend error envelope (code and message)", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(apiError(403, "SEED_DISABLED", "Demo seeding is disabled")));
    const err = (await request("/x", { method: "POST" }).catch((e: unknown) => e)) as ApiError;
    expect(err.code).toBe("SEED_DISABLED");
    expect(err.status).toBe(403);
    expect(err.detail).toBe("Demo seeding is disabled");
  });

  it("handles non-JSON error bodies safely", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("<html>Bad gateway</html>", { status: 502 })));
    const err = (await request("/x").catch((e: unknown) => e)) as ApiError;
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(502);
  });

  it("formats UTC timestamps in Asia/Kolkata", () => {
    expect(formatTimestamp("2026-12-05T20:00:00Z")).toBe("06 Dec 2026, 01:30 am");
  });
});

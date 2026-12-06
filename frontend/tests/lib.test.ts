import { vi } from "vitest";
import { getHealth, getInvoices, createTask, request } from "../src/lib/api";
import { ApiError } from "../src/lib/api-error";
import { formatPaise, formatDate } from "../src/lib/formatters";

const jsonResponse = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

describe("api client", () => {
  it("returns parsed JSON on success", async () => {
    const body = { status: "ok", service: "recoverai", database: "ok", timestamp_utc: "2026-01-01T00:00:00Z" };
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(body));
    vi.stubGlobal("fetch", fetchMock);
    await expect(getHealth()).resolves.toEqual(body);
    expect(String(fetchMock.mock.calls[0]![0])).toMatch(/\/api\/health$/);
  });

  it("adds query parameters", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ items: [], total: 0, limit: 5, offset: 10 }));
    vi.stubGlobal("fetch", fetchMock);
    await getInvoices({ limit: 5, offset: 10 });
    expect(String(fetchMock.mock.calls[0]![0])).toContain("limit=5&offset=10");
  });

  it("sends JSON bodies on POST", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({}, 201));
    vi.stubGlobal("fetch", fetchMock);
    await createTask({ invoice_id: "i1", title: "t", task_type: "X", priority: "LOW" });
    const init = fetchMock.mock.calls[0]![1] as RequestInit;
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body as string)).toMatchObject({ invoice_id: "i1" });
  });

  it.each([400, 404, 422, 500])("throws ApiError for HTTP %i with safe detail", async (status) => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse({ detail: "bad thing" }, status)));
    const err = await getHealth().catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).status).toBe(status);
    expect((err as ApiError).detail).toBe("bad thing");
    expect((err as ApiError).userMessage).not.toMatch(/bad thing/);
  });

  it("handles non-JSON error bodies", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("<html>oops</html>", { status: 502 })));
    const err = (await getHealth().catch((e: unknown) => e)) as ApiError;
    expect(err.kind).toBe("http");
    expect(err.status).toBe(502);
  });

  it("handles invalid JSON on a 200", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("not json", { status: 200 })));
    const err = (await getHealth().catch((e: unknown) => e)) as ApiError;
    expect(err.kind).toBe("parse");
  });

  it("maps network failures to ApiError", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    const err = (await getHealth().catch((e: unknown) => e)) as ApiError;
    expect(err.kind).toBe("network");
  });

  it("times out", async () => {
    vi.stubGlobal("fetch", vi.fn((_u: string, init: RequestInit) => new Promise((_r, rej) => {
      init.signal!.addEventListener("abort", () => rej(new DOMException("aborted", "AbortError")));
    })));
    const err = (await request("/x", { timeoutMs: 20 }).catch((e: unknown) => e)) as ApiError;
    expect(err.kind).toBe("timeout");
  });

  it("reports caller aborts", async () => {
    vi.stubGlobal("fetch", vi.fn((_u: string, init: RequestInit) => new Promise((_r, rej) => {
      init.signal!.addEventListener("abort", () => rej(new DOMException("aborted", "AbortError")));
    })));
    const c = new AbortController();
    const p = request("/x", { signal: c.signal }).catch((e: unknown) => e);
    c.abort();
    expect(((await p) as ApiError).kind).toBe("aborted");
  });
});

describe("formatters", () => {
  it("formats paise as Indian-grouped rupees", () => {
    expect(formatPaise(12500000)).toBe("₹1,25,000");
    expect(formatPaise(12500050, { withPaise: true })).toBe("₹1,25,000.50");
    expect(formatPaise(-5000)).toBe("-₹50");
  });
  it("rejects non-integer paise", () => {
    expect(formatPaise(10.5)).toBe("—");
  });
  it("formats date-only strings without timezone drift", () => {
    expect(formatDate("2026-03-01")).toBe("01 Mar 2026");
    expect(formatDate(null)).toBe("—");
  });
});

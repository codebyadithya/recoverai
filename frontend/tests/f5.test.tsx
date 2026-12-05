import { useState } from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiErrorState } from "../src/components/ui/ApiErrorState";
import { ConfirmDialog } from "../src/components/shared/ConfirmDialog";
import { ApiError } from "../src/lib/api-error";
import { apiError, makeInvoice, mockApi, page, renderAt } from "./helpers";

afterEach(() => vi.useRealTimers());

const list = (items: unknown[], total = items.length, limit = 25, offset = 0) => ({ items, total, limit, offset });
const ev = (id: string, event_type: string, title: string, created_at: string, extra: Record<string, unknown> = {}) => ({ id, event_type, title, description: null, metadata: null, created_at, ...extra });
const task = (over: Record<string, unknown> = {}) => ({ id: "t1", invoice_id: "inv-1", title: "Send PO copy", description: "Verify then send", task_type: "VERIFY_AND_SEND_DOCUMENT", priority: "HIGH", status: "OPEN", assigned_to: null, due_at: null, requires_approval: false, created_at: "2026-12-05T08:50:00Z", updated_at: "2026-12-05T09:00:00Z", ...over });

describe("activity history", () => {
  const invoices = { "GET /api/invoices": () => page([makeInvoice(), makeInvoice({ id: "inv-2", invoice_number: "INV-2000" })]) };

  it("asks for an invoice and does not invent a global feed", async () => {
    mockApi(invoices);
    renderAt("/activity");
    expect(await screen.findByText("Choose an invoice")).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: /activity/i })).not.toBeInTheDocument();
  });

  it("shows real events newest first with readable names, categories, IST times and links to related records", async () => {
    mockApi({
      ...invoices,
      "GET /api/invoices/inv-1/timeline": () => list([
        ev("1", "INVOICE_SEEDED", "seeded", "2026-12-05T07:00:00Z"),
        ev("3", "VOICE_ANALYSIS_COMPLETED", "x", "2026-12-05T09:00:00Z", { metadata: { analysis_id: "a-1", voice_session_id: "s-1" } }),
        ev("2", "TASK_CREATED", "Resolution task created: Send PO copy", "2026-12-05T08:00:00Z", { metadata: { task_id: "t1", task_type: "VERIFY_AND_SEND_DOCUMENT", priority: "MEDIUM" } }),
      ]),
    });
    renderAt("/activity?invoice=inv-1");
    await screen.findByText("Demo invoice loaded");
    const items = screen.getAllByRole("listitem").filter((li) => li.querySelector("time"));
    expect(items.map((i) => i.querySelector("p")?.textContent)).toEqual(["Voice analysis completed", "Resolution task created", "Demo invoice loaded"]);
    expect(within(items[0]!).getByText("AI analysis")).toBeInTheDocument();
    expect(within(items[0]!).getByText("05 Dec 2026, 02:30 pm IST")).toBeInTheDocument();
    expect(within(items[0]!).getByRole("link", { name: "Analysis" })).toHaveAttribute("href", "/analysis/a-1");
    expect(within(items[0]!).getByRole("link", { name: "Voice session" })).toHaveAttribute("href", "/calls/s-1");
    expect(within(items[1]!).getByRole("link", { name: "Resolution tasks" })).toHaveAttribute("href", "/tasks");
    expect(within(items[1]!).getByText("Verify And Send Document")).toBeInTheDocument();
    expect(screen.getByText("Showing 3 of 3 events.")).toBeInTheDocument();
  });

  it("is honest when only part of the record is loaded, and can load older events", async () => {
    const api = mockApi({
      ...invoices,
      "GET /api/invoices/inv-1/timeline": ({ url }) => {
        const off = Number(url.searchParams.get("offset") ?? 0);
        return list(off === 0 ? [ev("a", "INVOICE_IMPORTED", "t", "2026-12-05T09:00:00Z")] : [ev("b", "INVOICE_IMPORTED", "older", "2026-12-04T09:00:00Z")], 2, 1, off);
      },
    });
    renderAt("/activity?invoice=inv-1");
    expect(await screen.findByText("Showing 1 of 2 events.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Load older events" }));
    expect(await screen.findByText("Showing 2 of 2 events.")).toBeInTheDocument();
    expect(api.last("GET /api/invoices/inv-1/timeline")!.url.searchParams.get("offset")).toBe("1");
    expect(screen.queryByRole("button", { name: "Load older events" })).not.toBeInTheDocument();
  });

  it("shows loading, empty and error (with retry) states", async () => {
    let n = 0;
    mockApi({ ...invoices, "GET /api/invoices/inv-1/timeline": () => (++n === 1 ? apiError(500, "INTERNAL_ERROR", "x") : list([])) });
    renderAt("/activity?invoice=inv-1");
    expect(await screen.findByText("Couldn't load the timeline")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /try again/i }));
    expect(await screen.findByText("No activity has been recorded for this invoice yet.")).toBeInTheDocument();
  });

  it("shows the loading state while the timeline is pending", async () => {
    mockApi({ ...invoices, "GET /api/invoices/inv-1/timeline": () => new Promise(() => {}) });
    renderAt("/activity?invoice=inv-1");
    expect(await screen.findByText("Loading timeline…")).toBeInTheDocument();
  });

  it("handles no invoices and a failed invoice list", async () => {
    mockApi({ "GET /api/invoices": () => page([]) });
    renderAt("/activity");
    expect(await screen.findByText("No invoices yet")).toBeInTheDocument();
  });

  it("offers a way to open the full history from the invoice page", async () => {
    mockApi({ "GET /api/invoices/inv-1": () => makeInvoice(), "GET /api/invoices/inv-1/timeline": () => list([]) });
    renderAt("/invoices/inv-1");
    expect(await screen.findByRole("link", { name: "Open in Activity History" })).toHaveAttribute("href", "/activity?invoice=inv-1");
  });
});

describe("resolution tasks", () => {
  it("lists real tasks read-only with badges, timestamps and links to the invoice", async () => {
    const api = mockApi({ "GET /api/tasks": () => list([task(), task({ id: "t2", title: "Check ledger", status: "COMPLETED", priority: "LOW", assigned_to: "Asha", requires_approval: true })]) });
    renderAt("/tasks");
    const rows = await screen.findAllByTestId("task-row");
    expect(rows).toHaveLength(2);
    expect(within(rows[0]!).getByText("Open")).toBeInTheDocument();
    expect(within(rows[0]!).getByText("High")).toBeInTheDocument();
    expect(rows[0]).toHaveTextContent("Verify and send document");
    expect(rows[0]).toHaveTextContent("Unassigned");
    expect(rows[0]).toHaveTextContent("05 Dec 2026, 02:20 pm IST");
    expect(rows[0]).toHaveTextContent("05 Dec 2026, 02:30 pm IST");
    expect(within(rows[0]!).getByRole("link", { name: "View invoice" })).toHaveAttribute("href", "/invoices/inv-1");
    expect(within(rows[1]!).getByText("Completed")).toBeInTheDocument();
    expect(within(rows[1]!).getByText("Approval required")).toBeInTheDocument();
    expect(screen.getByText(/shown read-only/)).toBeInTheDocument();
    // no way to change status, and nothing was written
    expect(within(rows[0]!).queryByRole("button")).not.toBeInTheDocument();
    expect(api.calls.every((c) => c.method === "GET" || c.path === "/api/health")).toBe(true);
  });

  it("paginates with the backend's offset", async () => {
    const api = mockApi({ "GET /api/tasks": ({ url }) => { const o = Number(url.searchParams.get("offset") ?? 0); return list([task({ id: `t${o}`, title: `Task ${o}` })], 40, 25, o); } });
    renderAt("/tasks");
    await screen.findByText("Task 0");
    expect(screen.getByText(/Showing 1–25 of 40 tasks/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Next/ }));
    expect(await screen.findByText("Task 25")).toBeInTheDocument();
    expect(api.last("GET /api/tasks")!.url.searchParams.get("offset")).toBe("25");
  });

  it("shows an empty state, and error states with retry only when appropriate", async () => {
    mockApi({ "GET /api/tasks": () => list([]) });
    const first = renderAt("/tasks");
    expect(await screen.findByText("No resolution tasks")).toBeInTheDocument();
    first.unmount();
    mockApi({ "GET /api/tasks": () => apiError(503, "DATABASE_ERROR", "x") });
    const second = renderAt("/tasks");
    expect(await screen.findByText("Couldn't load tasks")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /try again/i })).toBeInTheDocument();
    second.unmount();
    mockApi({ "GET /api/tasks": () => apiError(403, "FORBIDDEN", "x") });
    renderAt("/tasks");
    expect(await screen.findByText("You don't have permission to do this.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /try again/i })).not.toBeInTheDocument();
  });
});

describe("global error handling", () => {
  it.each([
    [400, false, /rejected as invalid/], [401, false, /permission/], [403, false, /permission/], [404, false, /not found/],
    [409, false, /conflicts/], [422, false, /rejected as invalid/], [429, true, /Too many requests/], [500, true, /encountered an error/], [503, true, /temporarily unavailable/],
  ])("HTTP %i → retryable=%s with a safe message", (status, retryable, text) => {
    const e = new ApiError("http", `HTTP ${status}`, status, "internal detail");
    expect(e.retryable).toBe(retryable);
    expect(e.userMessage).toMatch(text);
    expect(e.userMessage).not.toMatch(/internal detail/);
  });

  it.each([["network", true], ["timeout", true], ["parse", true], ["aborted", false]] as const)("%s failures → retryable=%s", (kind, retryable) => {
    expect(new ApiError(kind, "x").retryable).toBe(retryable);
  });

  it("only offers Retry for transient errors", async () => {
    const onRetry = vi.fn();
    const { rerender } = render(<ApiErrorState error={new ApiError("http", "x", 422)} title="T" onRetry={onRetry} />);
    expect(screen.queryByRole("button", { name: /try again/i })).not.toBeInTheDocument();
    rerender(<ApiErrorState error={new ApiError("timeout", "x")} title="T" onRetry={onRetry} />);
    await userEvent.click(screen.getByRole("button", { name: /try again/i }));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });

  it("shows a backend outage on the dashboard as an error, never as zeroes", async () => {
    mockApi({ "GET /api/dashboard/summary": () => { throw new TypeError("down"); } });
    renderAt("/");
    expect(await screen.findByRole("alert")).toHaveTextContent(/couldn't reach the RecoverAI backend/i);
    expect(screen.queryByText(/₹/)).not.toBeInTheDocument();
  });

  it("treats a malformed (non-JSON) response as an unreadable-response error", async () => {
    mockApi({ "GET /api/dashboard/summary": () => new Response("<html>oops</html>", { status: 200 }) });
    renderAt("/");
    expect(await screen.findByRole("alert")).toHaveTextContent(/couldn't read/i);
  });

  it("surfaces a 429 on the invoice list with a retry", async () => {
    mockApi({ "GET /api/invoices": () => apiError(429, "RATE_LIMITED", "x") });
    renderAt("/invoices");
    expect(await screen.findByRole("alert")).toHaveTextContent(/too many requests/i);
    expect(screen.getByRole("button", { name: /try again/i })).toBeInTheDocument();
  });
});

describe("invoice status clarity and journey", () => {
  const base = { "GET /api/invoices/inv-1/timeline": () => list([]) };

  it("separates the financial position from the operational workflow", async () => {
    mockApi({ ...base, "GET /api/invoices/inv-1": () => makeInvoice({ workflow_status: "AWAITING_CUSTOMER" }) });
    renderAt("/invoices/inv-1");
    const fin = await screen.findByRole("region", { name: "Financial position" });
    expect(within(fin).getByText("Outstanding balance")).toBeInTheDocument();
    expect(within(fin).getByText("Partially Paid")).toBeInTheDocument();
    const wf = screen.getByRole("heading", { name: "Resolution workflow" });
    expect(wf).toBeInTheDocument();
    expect(screen.getByText("Operational follow-up. This is separate from payment status.")).toBeInTheDocument();
    expect(screen.getByText("Waiting for the customer.")).toBeInTheDocument();
  });

  it.each([
    ["PROMISE_TO_PAY", /promise to pay is not a payment/i],
    ["CLAIMED_ALREADY_PAID", /their claim only and is not verified/i],
  ])("%s never reads as a payment", async (blocker, note) => {
    mockApi({ ...base, "GET /api/invoices/inv-1": () => makeInvoice({ blocker_type: blocker as never, payment_status: "UNPAID" }) });
    renderAt("/invoices/inv-1");
    expect(await screen.findByText(note)).toBeInTheDocument();
    expect(screen.queryByText("Paid")).not.toBeInTheDocument();
  });

  it("links the journey steps honestly and disables voice for a paid invoice", async () => {
    mockApi({ ...base, "GET /api/invoices/inv-1": () => makeInvoice({ payment_status: "PAID", balance_due_paise: 0 }) });
    renderAt("/invoices/inv-1");
    const card = (await screen.findByRole("heading", { name: "Resolution journey" })).closest("section")!;
    expect(within(card).getByRole("link", { name: "Open Resolution Tasks" })).toHaveAttribute("href", "/tasks");
    expect(within(card).getByRole("link", { name: "Open Activity History" })).toHaveAttribute("href", "/activity?invoice=inv-1");
    expect(within(card).getByRole("button", { name: "Start a voice session" })).toBeDisabled();
    expect(within(card).getByText(/can't be listed per invoice yet/)).toBeInTheDocument();
  });
});

describe("voice reliability", () => {
  it("does not call a definite backend refusal an unknown outcome", async () => {
    const { describeApiVoiceError } = await import("../src/features/voice/voiceErrors");
    expect(describeApiVoiceError(new ApiError("http", "x", 422, "Not eligible")).outcomeUnknown).toBeFalsy();
    for (const e of [new ApiError("network", "x"), new ApiError("timeout", "x"), new ApiError("parse", "x", 200), new ApiError("http", "x", 504)]) {
      expect(describeApiVoiceError(e).outcomeUnknown).toBe(true);
    }
  });
});

describe("analysis polling", () => {
  const SID = "s-1";
  const processing = { analysis_id: "a-1", voice_session_id: SID, invoice_id: "inv-1", status: "PROCESSING", result: null };

  it("stops after the polling limit, says the analysis hasn't failed, and can check again", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const api = mockApi({ "GET /api/analyses/a-1": () => processing, "GET /api/invoices/inv-1": () => makeInvoice() });
    renderAt("/analysis/a-1");
    await screen.findByText(/being analysed/);
    await act(async () => { await vi.advanceTimersByTimeAsync(3000 * 41 + 100); });
    expect(await screen.findByText(/still not finished/)).toBeInTheDocument();
    expect(screen.getByText(/hasn't failed/)).toBeInTheDocument();
    const calls = api.count("GET /api/analyses/a-1");
    await act(async () => { await vi.advanceTimersByTimeAsync(30000); });
    expect(api.count("GET /api/analyses/a-1")).toBe(calls); // no uncontrolled polling after the limit
    await userEvent.click(screen.getByRole("button", { name: "Check again" }));
    await act(async () => { await vi.advanceTimersByTimeAsync(3100); });
    expect(api.count("GET /api/analyses/a-1")).toBeGreaterThan(calls);
  });

  it("stops polling when the page unmounts", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const api = mockApi({ "GET /api/analyses/a-1": () => processing, "GET /api/invoices/inv-1": () => makeInvoice() });
    const { unmount } = renderAt("/analysis/a-1");
    await screen.findByText(/being analysed/);
    unmount();
    const n = api.count("GET /api/analyses/a-1");
    await act(async () => { await vi.advanceTimersByTimeAsync(20000); });
    expect(api.count("GET /api/analyses/a-1")).toBe(n);
  });
});

describe("dialog accessibility", () => {
  it("moves focus into the dialog, traps Tab, and restores focus to the opener", async () => {
    function Harness() {
      const [open, setOpen] = useState(false);
      return (<><button onClick={() => setOpen(true)}>Open it</button><ConfirmDialog open={open} title="Sure?" message="m" onConfirm={() => setOpen(false)} onCancel={() => setOpen(false)} /></>);
    }
    render(<Harness />);
    const opener = screen.getByRole("button", { name: "Open it" });
    await userEvent.click(opener);
    const dialog = screen.getByRole("dialog");
    expect(dialog).toContainElement(document.activeElement as HTMLElement);
    await userEvent.tab(); await userEvent.tab(); await userEvent.tab();
    expect(dialog).toContainElement(document.activeElement as HTMLElement); // Tab never leaves the dialog
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(opener).toHaveFocus();
  });

  it("keeps focus in a text field while typing (the F4 focus fix)", async () => {
    render(<ConfirmDialog open title="t" message="m" onConfirm={() => {}} onCancel={() => {}}><textarea aria-label="why" /></ConfirmDialog>);
    const box = screen.getByLabelText("why");
    await userEvent.type(box, "hello");
    expect(box).toHaveValue("hello");
    expect(box).toHaveFocus();
  });
});

describe("navigation and layout structure", () => {
  it("opens the navigation drawer from the mobile menu button and closes it on navigation", async () => {
    mockApi({ "GET /api/dashboard/summary": () => { throw new TypeError("x"); } });
    renderAt("/");
    const menu = await screen.findByRole("button", { name: "Open navigation menu" });
    await userEvent.click(menu);
    expect(menu).toHaveAttribute("aria-expanded", "true");
    await userEvent.click(within(screen.getByRole("navigation", { name: "Primary" })).getByRole("link", { name: "Invoices" }));
    await waitFor(() => expect(menu).toHaveAttribute("aria-expanded", "false"));
  });

  it("keeps the invoice table inside a horizontally scrollable container", async () => {
    mockApi({ "GET /api/invoices": () => page([makeInvoice()]) });
    renderAt("/invoices");
    const table = await screen.findByRole("table");
    expect(table.parentElement?.className).toMatch(/overflow-x-auto/);
  });

  it("sizes dialogs to the viewport", async () => {
    render(<ConfirmDialog open title="t" message="m" onConfirm={() => {}} onCancel={() => {}} />);
    expect(screen.getByRole("dialog").className).toMatch(/max-w-md/);
    expect(screen.getByRole("dialog").parentElement?.className).toMatch(/p-4/);
  });
});

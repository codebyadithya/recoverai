import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { apiError, mockApi, renderAt, summary } from "./helpers";

describe("dashboard", () => {
  it("shows a loading state first", () => {
    mockApi({ "GET /api/dashboard/summary": () => new Promise(() => {}) });
    renderAt("/");
    expect(screen.getByText("Loading financial summary…")).toBeInTheDocument();
  });

  it("shows API-provided metrics formatted from integer paise", async () => {
    mockApi({ "GET /api/dashboard/summary": () => summary });
    renderAt("/");
    const key = await screen.findByRole("region", { name: "Key metrics" });
    expect(within(key).getByText("₹3,75,000")).toBeInTheDocument(); // 37500000 paise
    expect(within(key).getByText("₹2,50,000")).toBeInTheDocument(); // 25000000 paise
    expect(within(key).getByText("5")).toBeInTheDocument(); // at-risk = overdue invoice count
    expect(within(key).getByText("25%")).toBeInTheDocument(); // recovery = paid / invoiced
    // the only synthetic KPI is visibly labelled
    const collected = within(key).getByText("Collected This Month").closest("div")!.parentElement!;
    expect(collected).toHaveTextContent("Demo");
    const totals = screen.getByRole("region", { name: "Financial totals" });
    expect(within(totals).getByText("6")).toBeInTheDocument();
    expect(within(totals).getByText("₹5,00,000")).toBeInTheDocument();
    expect(within(totals).getByText("₹1,25,000")).toBeInTheDocument();
    expect(screen.getByText("Unresolved blockers")).toBeInTheDocument();
    expect(screen.getByText(/As of 05 Dec 2026/)).toBeInTheDocument();
  });

  it("renders ageing buckets with textual values", async () => {
    mockApi({ "GET /api/dashboard/summary": () => summary });
    renderAt("/");
    expect(await screen.findByText("1–30 days overdue")).toBeInTheDocument();
    expect(screen.getByText("90+ days overdue")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "31–60 days overdue: ₹1,00,000 across 1 invoices" })).toBeInTheDocument();
    // "Current" = outstanding - overdue (both backend totals): 3,75,000 - 2,50,000
    expect(screen.getByRole("img", { name: "Current (not yet due): ₹1,25,000" })).toBeInTheDocument();
  });

  it("links overdue cards to the overdue invoice filter", async () => {
    mockApi({ "GET /api/dashboard/summary": () => summary });
    renderAt("/");
    await screen.findByRole("region", { name: "Key metrics" });
    expect(screen.getByRole("link", { name: /Overdue Amount/ })).toHaveAttribute("href", "/invoices?overdue_only=true");
  });

  it("does not fabricate values when the API fails, and retries", async () => {
    let n = 0;
    const api = mockApi({
      "GET /api/dashboard/summary": () => (++n === 1 ? apiError(500, "INTERNAL_ERROR", "boom") : summary),
    });
    renderAt("/");
    expect(await screen.findByRole("alert")).toHaveTextContent(/couldn't load the financial summary/i);
    expect(screen.queryByText(/₹/)).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /try again/i }));
    expect((await screen.findAllByText("₹3,75,000")).length).toBeGreaterThan(0);
    expect(api.count("GET /api/dashboard/summary")).toBe(2);
  });

  it("refreshes on demand", async () => {
    const api = mockApi({ "GET /api/dashboard/summary": () => summary });
    renderAt("/");
    await screen.findByRole("region", { name: "Key metrics" });
    await userEvent.click(screen.getByRole("button", { name: "Refresh" }));
    await waitFor(() => expect(api.count("GET /api/dashboard/summary")).toBe(2));
  });

  it("reloads aggregates when returning to the dashboard", async () => {
    const api = mockApi({ "GET /api/dashboard/summary": () => summary, "GET /api/invoices": () => ({ items: [], total: 0, limit: 25, offset: 0 }) });
    renderAt("/invoices");
    await screen.findByText("No invoices yet");
    await userEvent.click(within(screen.getByRole("navigation", { name: "Primary" })).getByRole("link", { name: "Overview" }));
    await screen.findByRole("region", { name: "Key metrics" });
    expect(api.count("GET /api/dashboard/summary")).toBe(1);
  });
});

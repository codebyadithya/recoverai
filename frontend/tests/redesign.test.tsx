import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { json, makeInvoice, mockApi, page, renderAt, summary } from "./helpers";

const overdue = makeInvoice({ id: "inv-9", invoice_number: "INV-9", customer_name: "Northwind Ltd", days_overdue: 75, blocker_type: null, is_demo: false });
const backend = (extra: Parameters<typeof mockApi>[0] = {}) => mockApi({
  "GET /api/dashboard/summary": () => summary,
  "GET /api/invoices": () => page([overdue]),
  "GET /api/invoices/inv-9/timeline": () => json({ items: [{ id: "e1", event_type: "VOICE_SESSION_CREATED", title: "Voice session created", created_at: "2026-12-01T05:00:00Z" }], total: 1, limit: 20, offset: 0 }),
  ...extra,
});
beforeEach(() => localStorage.clear());
afterEach(() => vi.unstubAllGlobals());
const nonGet = (api: ReturnType<typeof mockApi>) => api.calls.filter((c) => c.method !== "GET");

describe("shell", () => {
  it("groups navigation into sections, collapses, and uses the supplied brand mark", async () => {
    backend();
    renderAt("/");
    const nav = screen.getByRole("navigation", { name: "Primary" });
    for (const name of ["Overview", "Receivables", "Integrations", "Overdue Monitoring", "MSME Samadhaan", "Settings"]) expect(within(nav).getByRole("link", { name: new RegExp(`^${name}`) })).toBeInTheDocument();
    expect(document.querySelector('img[src="/brand/recoverai-mark.jpeg"]')).not.toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Collapse sidebar" }));
    expect(screen.getByRole("button", { name: "Expand sidebar" })).toHaveAttribute("aria-pressed", "true");
    expect(within(nav).getByRole("link", { name: /^Invoices/ })).toBeInTheDocument(); // still labelled for AT
  });
  it("notifications and profile menus open and link to real routes", async () => {
    backend();
    renderAt("/");
    await userEvent.click(screen.getByRole("button", { name: /Notifications/ }));
    expect(screen.getByRole("link", { name: /Connect your accounting software/ })).toHaveAttribute("href", "/integrations");
    await userEvent.click(screen.getByRole("button", { name: "Open profile menu" }));
    expect(screen.getAllByRole("link", { name: "Settings" }).every((l) => l.getAttribute("href") === "/settings")).toBe(true);
    expect(screen.getByText("Local workspace · no sign-in configured")).toBeInTheDocument();
  });
});

describe("command center", () => {
  it("labels synthetic charts as demo and shows the live priority queue with activity", async () => {
    backend();
    renderAt("/");
    expect(await screen.findByRole("heading", { level: 1, name: "Receivables Command Center" })).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /^Demo data: monthly/ })).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: "INV-9" })).toHaveAttribute("href", "/invoices/inv-9");
    expect(screen.getByText("Review for formal escalation")).toBeInTheDocument(); // 75 days >= default 60
    expect(await screen.findByText("Voice session created")).toBeInTheDocument();
  });
});

describe("integrations", () => {
  it("runs the Zoho Books demo wizard end to end without any network write", async () => {
    const api = backend();
    renderAt("/integrations");
    const zoho = await screen.findByRole("article", { name: "Zoho Books" });
    expect(within(zoho).getByText("Not connected")).toBeInTheDocument();
    for (const name of ["TallyPrime", "QuickBooks", "Xero"]) {
      const card = screen.getByRole("article", { name });
      expect(within(card).getAllByText("Coming soon").length).toBeGreaterThan(0);
      expect(within(card).queryByRole("button")).toBeNull();
    }
    await userEvent.click(within(zoho).getByRole("button", { name: "Connect (Demo)" }));
    const dlg = screen.getByRole("dialog", { name: "Connect your Zoho Books account" });
    expect(dlg).toHaveTextContent("Keep Zoho Books as your accounting source of truth");
    await userEvent.click(within(dlg).getByRole("button", { name: "Connect Zoho Books (Demo)" }));
    const cont = within(dlg).getByRole("button", { name: "Continue" });
    expect(cont).toBeDisabled();
    await userEvent.click(within(dlg).getByRole("radio", { name: /Kaveri/ }));
    await userEvent.click(cont);
    expect(within(dlg).getByText("Write-back, only after approval")).toBeInTheDocument();
    expect(within(dlg).getByRole("button", { name: "Continue" })).toBeDisabled();
    await userEvent.click(within(dlg).getByRole("checkbox"));
    await userEvent.click(within(dlg).getByRole("button", { name: "Continue" }));
    expect(within(dlg).getByText("Outstanding balance")).toBeInTheDocument();
    await userEvent.click(within(dlg).getByRole("button", { name: "Continue" }));
    expect(within(dlg).getByText("Sample Data")).toBeInTheDocument();
    await userEvent.click(within(dlg).getByRole("button", { name: "Finish demo connection" }));
    expect(screen.getByRole("dialog", { name: "Your accounting workflow is ready for RecoverAI." })).toHaveTextContent("no Zoho account was accessed");
    await userEvent.click(screen.getByRole("button", { name: "Done" }));
    expect(within(screen.getByRole("article", { name: "Zoho Books" })).getByText("Demo connection")).toBeInTheDocument();
    for (const a of screen.getAllByRole("article")) expect(within(a).queryByText(/^Connected$/)).toBeNull();
    expect(nonGet(api)).toEqual([]);
  });
});

describe("overdue monitoring", () => {
  it("shows live overdue rows with risk and validates configurable rules", async () => {
    backend();
    renderAt("/monitoring");
    expect(await screen.findByRole("link", { name: "INV-9" })).toBeInTheDocument();
    expect(screen.getByText("High")).toBeInTheDocument();
    expect(screen.getByText(/not statutory deadlines/)).toBeInTheDocument();
    const remind = screen.getByLabelText(/Send first reminder/);
    await userEvent.clear(remind);
    await userEvent.type(remind, "90");
    expect(screen.getByRole("alert")).toHaveTextContent("reminder ≤ escalation");
    expect(screen.getByRole("button", { name: "Save rules" })).toBeDisabled();
    await userEvent.clear(remind);
    await userEvent.type(remind, "5");
    await userEvent.click(screen.getByRole("button", { name: "Save rules" }));
    expect(screen.getByText("Rules saved")).toBeInTheDocument();
    expect(JSON.parse(localStorage.getItem("recoverai.demo.v1")!).rules.reminderAfterDays).toBe(5);
  });
});

describe("MSME Samadhaan", () => {
  it("requires review, blocks on missing data, needs named approval and never submits", async () => {
    const api = backend();
    renderAt("/msme");
    expect(await screen.findByText(/no information has been submitted|never files claims/)).toBeInTheDocument();
    // the 47-day demo case is below the default 60-day internal threshold
    expect(screen.queryByText("SAMPLE-INV-2230")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Open case SAMPLE-INV-1987" }));
    await userEvent.click(screen.getByRole("button", { name: "Start eligibility review" }));
    const send = screen.getByRole("button", { name: "Send for approval" });
    expect(send).toBeDisabled();
    const selects = screen.getAllByRole("combobox");
    for (const s of selects) await userEvent.selectOptions(s, "verified");
    await userEvent.selectOptions(selects[8]!, "missing");
    expect(send).toBeDisabled();
    await userEvent.selectOptions(selects[8]!, "manual");
    await userEvent.click(send);
    await userEvent.click(screen.getByRole("button", { name: "Review and approve" }));
    const dlg = screen.getByRole("dialog", { name: "Approve preparation of filing package" });
    const approve = within(dlg).getByRole("button", { name: "Approve preparation of filing package" });
    expect(approve).toBeDisabled();
    await userEvent.type(within(dlg).getByLabelText("Approver name"), "Priya Rao");
    await userEvent.click(within(dlg).getByRole("checkbox"));
    await userEvent.click(approve);
    const pkg = await screen.findByRole("dialog", { name: /Draft filing package/ });
    expect(pkg).toHaveTextContent("Demo preview — no information has been submitted to the MSME Samadhaan portal.");
    expect(pkg).toHaveTextContent("Priya Rao");
    expect(within(pkg).getByRole("button", { name: /Submit to portal/ })).toBeDisabled();
    await userEvent.click(within(pkg).getByRole("button", { name: "Close" }));
    await waitFor(() => expect(screen.getAllByText("Draft Package Ready").length).toBeGreaterThan(0));
    expect(screen.getAllByText("Submission Not Connected").length).toBeGreaterThan(0);
    expect(nonGet(api)).toEqual([]);
  });
});

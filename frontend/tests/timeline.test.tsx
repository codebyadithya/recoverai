import { screen, within } from "@testing-library/react";
import { apiError, makeInvoice, mockApi, renderAt } from "./helpers";

const ev = (id: string, title: string, created_at: string, extra = {}) => ({ id, event_type: "X", title, description: null, metadata: null, created_at, ...extra });

describe("invoice timeline", () => {
  const base = { "GET /api/invoices/inv-1": () => makeInvoice() };

  it("renders events in API order with IST timestamps and safe metadata", async () => {
    mockApi({
      ...base,
      "GET /api/invoices/inv-1/timeline": () => ({
        items: [
          ev("2", "Resolution task created", "2026-12-05T08:30:00Z", { description: "Send PO copy", metadata: { task_type: "MANUAL_REVIEW", contact_email: "secret@x.example" } }),
          ev("1", "Invoice seeded", "2026-12-04T20:00:00Z"),
        ],
        total: 2, limit: 50, offset: 0,
      }),
    });
    renderAt("/invoices/inv-1");
    await screen.findByText("Invoice seeded");
    const items = screen.getAllByRole("listitem");
    const titles = items.map((i) => within(i).queryByText(/Resolution task created|Invoice seeded/)?.textContent).filter(Boolean);
    expect(titles).toEqual(["Resolution task created", "Invoice seeded"]);
    expect(screen.getByText("05 Dec 2026, 02:00 pm IST")).toBeInTheDocument(); // 08:30Z = 14:00 IST
    expect(screen.getByText("05 Dec 2026, 01:30 am IST")).toBeInTheDocument(); // 20:00Z previous day
    expect(screen.getByText("Send PO copy")).toBeInTheDocument();
    expect(screen.getByText("Manual Review")).toBeInTheDocument();
    expect(screen.queryByText(/secret@x/)).not.toBeInTheDocument();
  });

  it("handles an empty timeline", async () => {
    mockApi({ ...base, "GET /api/invoices/inv-1/timeline": () => ({ items: [], total: 0, limit: 50, offset: 0 }) });
    renderAt("/invoices/inv-1");
    expect(await screen.findByText("No activity has been recorded for this invoice yet.")).toBeInTheDocument();
  });

  it("handles a timeline failure separately from the invoice", async () => {
    mockApi({ ...base, "GET /api/invoices/inv-1/timeline": () => apiError(500, "INTERNAL_ERROR", "x") });
    renderAt("/invoices/inv-1");
    expect(await screen.findByText("Couldn't load the timeline")).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1, name: "INV-1042" })).toBeInTheDocument();
  });
});

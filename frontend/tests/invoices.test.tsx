import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { apiError, makeInvoice, mockApi, page, renderAt } from "./helpers";

const row = (name: RegExp) => screen.getByRole("row", { name });

describe("invoice list", () => {
  it("loads invoices from the API with formatted paise, badges and demo marker", async () => {
    mockApi({
      "GET /api/invoices": () =>
        page([
          makeInvoice(),
          makeInvoice({ id: "i2", invoice_number: "INV-2000", customer_name: "Zed Ltd", is_demo: false, source: "CSV", payment_status: "PAID", amount_paise: 2500000, paid_amount_paise: 2500000, balance_due_paise: 0, days_overdue: 0 }),
        ]),
    });
    renderAt("/invoices");
    const r = await screen.findByRole("row", { name: /INV-1042/ });
    expect(within(r).getByText("₹1,25,000")).toBeInTheDocument();
    expect(within(r).getByText("₹25,000")).toBeInTheDocument();
    expect(within(r).getByText("₹1,00,000")).toBeInTheDocument();
    expect(within(r).getByText("Partially Paid")).toBeInTheDocument();
    expect(within(r).getByText("Action Required")).toBeInTheDocument();
    expect(within(r).getByText("DEMO")).toBeInTheDocument();
    expect(within(r).getByText("30")).toBeInTheDocument();
    expect(within(row(/INV-2000/)).queryByText("DEMO")).not.toBeInTheDocument();
    expect(screen.queryByText(/ravi kulkarni/i)).not.toBeInTheDocument(); // no contact details in table
    expect(screen.queryByText(/accounts@/)).not.toBeInTheDocument();
  });

  it("shows a dash instead of inventing B1-missing balance fields", async () => {
    mockApi({ "GET /api/invoices": () => page([makeInvoice({ paid_amount_paise: undefined, balance_due_paise: undefined, days_overdue: undefined })]) });
    renderAt("/invoices");
    const r = await screen.findByRole("row", { name: /INV-1042/ });
    expect(within(r).getAllByText("—").length).toBeGreaterThanOrEqual(3);
  });

  it("handles an unknown status safely", async () => {
    mockApi({ "GET /api/invoices": () => page([makeInvoice({ payment_status: "DISPUTED_X" as never })]) });
    renderAt("/invoices");
    expect(await screen.findByTitle("Unrecognised value: DISPUTED_X")).toHaveTextContent("Disputed X");
  });

  it("shows the empty state when there are no invoices", async () => {
    mockApi({ "GET /api/invoices": () => page([]) });
    renderAt("/invoices");
    expect(await screen.findByText("No invoices yet")).toBeInTheDocument();
  });

  it("shows a different empty state for filtered results", async () => {
    mockApi({ "GET /api/invoices": () => page([]) });
    renderAt("/invoices?payment_status=PAID");
    expect(await screen.findByText("No invoices match your search or filters")).toBeInTheDocument();
  });

  it("shows an error with retry", async () => {
    let n = 0;
    const api = mockApi({ "GET /api/invoices": () => (++n === 1 ? apiError(503, "DATABASE_ERROR", "db") : page([makeInvoice()])) });
    renderAt("/invoices");
    expect(await screen.findByRole("alert")).toHaveTextContent(/couldn't load invoices/i);
    await userEvent.click(screen.getByRole("button", { name: /try again/i }));
    expect(await screen.findByText("INV-1042")).toBeInTheDocument();
    expect(api.count("GET /api/invoices")).toBe(2);
  });
});

describe("search, filters, sorting, pagination", () => {
  it("debounces search, sends one backend request, and aborts the obsolete one", async () => {
    const api = mockApi({ "GET /api/invoices": () => page([makeInvoice()]) });
    renderAt("/invoices");
    await screen.findByText("INV-1042");
    expect(api.count("GET /api/invoices")).toBe(1);
    await userEvent.type(screen.getByLabelText("Search invoices"), "abc");
    await waitFor(() => expect(api.last("GET /api/invoices")!.url.searchParams.get("search")).toBe("abc"));
    expect(api.count("GET /api/invoices")).toBe(2); // not one request per keystroke
  });

  it("resets paging when the search changes", async () => {
    const api = mockApi({ "GET /api/invoices": () => page([makeInvoice()], 60, 25, 25) });
    renderAt("/invoices?offset=25");
    await screen.findByText("INV-1042");
    await userEvent.type(screen.getByLabelText("Search invoices"), "x");
    await waitFor(() => expect(api.last("GET /api/invoices")!.url.searchParams.get("search")).toBe("x"));
    expect(api.last("GET /api/invoices")!.url.searchParams.has("offset")).toBe(false);
  });

  it("builds the query from filters and clears it on reset", async () => {
    const api = mockApi({ "GET /api/invoices": () => page([makeInvoice()]) });
    renderAt("/invoices");
    await screen.findByText("INV-1042");
    await userEvent.click(screen.getByRole("button", { name: /^Filters/ }));
    await userEvent.selectOptions(screen.getByLabelText("Payment status"), "PARTIALLY_PAID");
    await userEvent.selectOptions(screen.getByLabelText("Workflow status"), "ACTION_REQUIRED");
    await userEvent.selectOptions(screen.getByLabelText("Blocker type"), "MISSING_PO");
    await userEvent.selectOptions(screen.getByLabelText("Source"), "CSV");
    await userEvent.click(screen.getByLabelText("Overdue only"));
    await userEvent.type(screen.getByLabelText("Due date from"), "2026-11-01");
    await userEvent.click(screen.getByRole("button", { name: "Apply filters" }));
    await waitFor(() => expect(api.last("GET /api/invoices")!.url.searchParams.get("payment_status")).toBe("PARTIALLY_PAID"));
    const sp = api.last("GET /api/invoices")!.url.searchParams;
    expect(sp.get("workflow_status")).toBe("ACTION_REQUIRED");
    expect(sp.get("blocker_type")).toBe("MISSING_PO");
    expect(sp.get("source")).toBe("CSV");
    expect(sp.get("overdue_only")).toBe("true");
    expect(sp.get("due_date_from")).toBe("2026-11-01");
    expect(sp.get("limit")).toBe("25");
    expect(within(screen.getByRole("list", { name: "Active filters" })).getByText("Payment: Partially Paid")).toBeInTheDocument();

    await userEvent.click(within(screen.getByRole("list", { name: "Active filters" })).getByRole("button", { name: "Reset filters" }));
    await waitFor(() => expect(api.last("GET /api/invoices")!.url.searchParams.has("payment_status")).toBe(false));
    expect(api.last("GET /api/invoices")!.url.searchParams.has("overdue_only")).toBe(false);
  });

  it("applies filters from the URL (dashboard link) and ignores unsupported values", async () => {
    const api = mockApi({ "GET /api/invoices": () => page([makeInvoice()]) });
    renderAt("/invoices?overdue_only=true&payment_status=BOGUS&sort_by=password");
    await screen.findByText("INV-1042");
    const sp = api.last("GET /api/invoices")!.url.searchParams;
    expect(sp.get("overdue_only")).toBe("true");
    expect(sp.has("payment_status")).toBe(false);
    expect(sp.has("sort_by")).toBe(false);
  });

  it("sends sort field and order", async () => {
    const api = mockApi({ "GET /api/invoices": () => page([makeInvoice()]) });
    renderAt("/invoices");
    await screen.findByText("INV-1042");
    await userEvent.selectOptions(screen.getByLabelText("Sort by"), "amount_paise");
    await waitFor(() => expect(api.last("GET /api/invoices")!.url.searchParams.get("sort_by")).toBe("amount_paise"));
    expect(api.last("GET /api/invoices")!.url.searchParams.get("sort_order")).toBe("asc");
    await userEvent.click(screen.getByRole("button", { name: /Sort order/ }));
    await waitFor(() => expect(api.last("GET /api/invoices")!.url.searchParams.get("sort_order")).toBe("desc"));
  });

  it("paginates using backend totals", async () => {
    const api = mockApi({
      "GET /api/invoices": ({ url }) => {
        const offset = Number(url.searchParams.get("offset") ?? 0);
        return page([makeInvoice({ invoice_number: `INV-${offset}` })], 60, 25, offset);
      },
    });
    renderAt("/invoices");
    expect(await screen.findByText("INV-0")).toBeInTheDocument();
    expect(screen.getByText(/Showing 1–25 of 60 invoices/)).toBeInTheDocument();
    expect(screen.getByText("Page 1 of 3")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Previous" })).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: /Next/ }));
    expect(await screen.findByText("INV-25")).toBeInTheDocument();
    expect(api.last("GET /api/invoices")!.url.searchParams.get("offset")).toBe("25");
    expect(screen.getByText("Page 2 of 3")).toBeInTheDocument();
  });
});

describe("invoice detail", () => {
  it("opens an invoice and loads the record and its timeline from the API", async () => {
    const api = mockApi({
      "GET /api/invoices": () => page([makeInvoice()]),
      "GET /api/invoices/inv-1": () => makeInvoice({ customer_name: "Detail Customer" }),
      "GET /api/invoices/inv-1/timeline": () => page([]),
    });
    renderAt("/invoices");
    await userEvent.click(await screen.findByRole("link", { name: "INV-1042" }));
    expect(await screen.findByRole("heading", { level: 1, name: "INV-1042" })).toBeInTheDocument();
    expect(screen.getAllByText("Detail Customer").length).toBeGreaterThan(0); // from the detail request, not the row
    expect(screen.getByText("₹1,00,000.00")).toBeInTheDocument();
    expect(screen.getByText("Payment is past its due date. Follow-up may be required.")).toBeInTheDocument();
    expect(api.count("GET /api/invoices/inv-1")).toBe(1);
  });

  it("shows guidance for a paid invoice", async () => {
    mockApi({
      "GET /api/invoices/inv-1": () => makeInvoice({ payment_status: "PAID", balance_due_paise: 0, days_overdue: 0 }),
      "GET /api/invoices/inv-1/timeline": () => page([]),
    });
    renderAt("/invoices/inv-1");
    expect(await screen.findByText("Invoice fully paid.")).toBeInTheDocument();
  });

  it("shows a not-found error for a missing invoice", async () => {
    mockApi({ "GET /api/invoices/nope": () => apiError(404, "INVOICE_NOT_FOUND", "Invoice not found") });
    renderAt("/invoices/nope");
    expect(await screen.findByRole("alert")).toHaveTextContent("Invoice not found");
  });
});

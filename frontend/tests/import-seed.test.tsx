import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { apiError, csvFile, makeInvoice, mockApi, page, renderAt, summary } from "./helpers";

const importResponse = {
  status: "completed_with_errors",
  total_rows: 5,
  created_count: 2,
  skipped_existing_count: 1,
  skipped_duplicate_in_file_count: 1,
  rejected_count: 1,
  results: [
    { row_number: 2, invoice_number: "INV-2001", status: "CREATED", message: "Invoice imported successfully" },
    { row_number: 3, invoice_number: "INV-2002", status: "CREATED", message: "Invoice imported successfully" },
    { row_number: 4, invoice_number: "INV-1042", status: "SKIPPED_EXISTING", message: "exists" },
    { row_number: 5, invoice_number: "INV-2001", status: "SKIPPED_DUPLICATE_IN_FILE", message: "dup" },
    { row_number: 6, invoice_number: "INV-2003", status: "REJECTED", message: "due_date must not be before invoice_date" },
  ],
};

async function openDialog() {
  await screen.findByText("No invoices yet");
  await userEvent.click(screen.getAllByRole("button", { name: "Import CSV" })[0]!);
  return screen.findByRole("dialog", { name: /import invoices from csv/i });
}
const chooseFile = (file: File, user = userEvent.setup({ applyAccept: false })) => user.upload(screen.getByLabelText("Choose file"), file);

describe("CSV import", () => {
  const emptyList = { "GET /api/invoices": () => page([]) };

  it("selects a file and shows its name", async () => {
    mockApi(emptyList);
    renderAt("/invoices");
    await openDialog();
    await chooseFile(csvFile("march.csv"));
    expect(screen.getByTestId("selected-file")).toHaveTextContent("march.csv");
  });

  it("rejects an unsupported extension, an empty file and an oversized file before any request", async () => {
    const api = mockApi({ ...emptyList, "POST /api/invoices/import": () => importResponse });
    renderAt("/invoices");
    await openDialog();
    await chooseFile(csvFile("data.xlsx"));
    expect(screen.getByRole("alert")).toHaveTextContent("Only .csv files are supported.");
    await chooseFile(csvFile("empty.csv", ""));
    expect(screen.getByRole("alert")).toHaveTextContent("This file is empty.");
    const big = csvFile("big.csv");
    Object.defineProperty(big, "size", { value: 5 * 1024 * 1024 + 1 });
    await chooseFile(big);
    expect(screen.getByRole("alert")).toHaveTextContent("larger than the 5 MB limit");
    expect(screen.getByRole("button", { name: "Upload and import" })).toBeDisabled();
    expect(api.count("POST /api/invoices/import")).toBe(0);
  });

  it("sends multipart FormData without a hand-set Content-Type", async () => {
    const api = mockApi({ ...emptyList, "POST /api/invoices/import": () => importResponse });
    renderAt("/invoices");
    await openDialog();
    const file = csvFile("march.csv");
    await chooseFile(file);
    await userEvent.click(screen.getByRole("button", { name: "Upload and import" }));
    await screen.findByText(/import completed/i);
    const call = api.last("POST /api/invoices/import")!;
    expect(call.init!.body).toBeInstanceOf(FormData);
    expect((call.init!.body as FormData).get("file")).toBe(file);
    const headers = new Headers(call.init!.headers);
    expect(headers.has("Content-Type")).toBe(false);
  });

  it("displays counts and row-level results, distinguishing duplicates from rejections", async () => {
    mockApi({ ...emptyList, "POST /api/invoices/import": () => importResponse });
    renderAt("/invoices");
    const dialog = await openDialog();
    await chooseFile(csvFile());
    await userEvent.click(screen.getByRole("button", { name: "Upload and import" }));
    expect(await within(dialog).findByText("Import completed with some skipped or rejected rows")).toBeInTheDocument();
    const stat = (label: string) => within(dialog).getByText(label, { selector: "dt" }).nextElementSibling!.textContent;
    expect(stat("Total rows")).toBe("5");
    expect(stat("Imported")).toBe("2");
    expect(stat("Existing skipped")).toBe("1");
    expect(stat("Duplicates in file")).toBe("1");
    expect(stat("Rejected")).toBe("1");
    expect(within(dialog).getByText(/preserved and not overwritten/)).toBeInTheDocument();
    expect(within(dialog).getByText(/only the first occurrence was used/)).toBeInTheDocument();
    const rejected = within(dialog).getByRole("row", { name: /INV-2003/ });
    expect(within(rejected).getByText("Rejected")).toBeInTheDocument();
    expect(within(rejected).getByText("due_date must not be before invoice_date")).toBeInTheDocument();
    // dialog stays open so results are not dismissed prematurely
    expect(within(dialog).getByRole("button", { name: "Close" })).toBeInTheDocument();
  });

  it("refreshes the invoice list and shows an accurate notice after import", async () => {
    let imported = false;
    const api = mockApi({
      "GET /api/invoices": () => page(imported ? [makeInvoice({ invoice_number: "INV-2001", is_demo: false })] : []),
      "POST /api/invoices/import": () => { imported = true; return importResponse; },
    });
    renderAt("/invoices");
    await openDialog();
    await chooseFile(csvFile());
    await userEvent.click(screen.getByRole("button", { name: "Upload and import" }));
    await waitFor(() => expect(api.count("GET /api/invoices")).toBe(2));
    expect(await screen.findByText(/Import finished: 2 imported, 2 skipped as duplicates, 1 rejected\./)).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: "INV-2001" })).toBeInTheDocument();
  });

  it("makes dashboard aggregates reload after an import", async () => {
    const api = mockApi({ ...emptyList, "POST /api/invoices/import": () => importResponse, "GET /api/dashboard/summary": () => summary });
    renderAt("/invoices");
    await openDialog();
    await chooseFile(csvFile());
    await userEvent.click(screen.getByRole("button", { name: "Upload and import" }));
    await screen.findByText(/import completed/i);
    await userEvent.click(screen.getByRole("button", { name: "Close" }));
    await userEvent.click(within(screen.getByRole("navigation", { name: "Primary" })).getByRole("link", { name: "Overview" }));
    await screen.findByRole("region", { name: "Key metrics" });
    expect(api.count("GET /api/dashboard/summary")).toBe(1);
  });

  it("does not claim success when the API fails, and shows the backend's file-level message", async () => {
    const api = mockApi({ ...emptyList, "POST /api/invoices/import": () => apiError(422, "VALIDATION_ERROR", "Missing required column: due_date") });
    renderAt("/invoices");
    await openDialog();
    await chooseFile(csvFile());
    await userEvent.click(screen.getByRole("button", { name: "Upload and import" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The file could not be imported. Missing required column: due_date");
    expect(screen.queryByText(/import completed/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Import finished/)).not.toBeInTheDocument();
    expect(api.count("GET /api/invoices")).toBe(1); // no refresh
  });

  it("blocks repeated clicks while an upload is running", async () => {
    let release!: () => void;
    const api = mockApi({
      ...emptyList,
      "POST /api/invoices/import": () => new Promise((res) => { release = () => res(importResponse); }),
    });
    renderAt("/invoices");
    await openDialog();
    await chooseFile(csvFile());
    const btn = screen.getByRole("button", { name: "Upload and import" });
    await userEvent.dblClick(btn);
    expect(screen.getByText(/Uploading and validating/)).toBeInTheDocument();
    expect(api.count("POST /api/invoices/import")).toBe(1);
    expect(screen.getByRole("button", { name: "Cancel" })).toBeDisabled();
    release();
    await screen.findByText(/import completed/i);
    expect(api.count("POST /api/invoices/import")).toBe(1);
  });
});

describe("demo seeding", () => {
  const seedOk = { inserted_count: 8, skipped_count: 0, total_count: 8 };

  it("asks for confirmation and does not call the API when cancelled", async () => {
    const api = mockApi({ "GET /api/invoices": () => page([]), "POST /api/invoices/seed": () => seedOk });
    renderAt("/invoices");
    await screen.findByText("No invoices yet");
    await userEvent.click(screen.getByRole("button", { name: "Load Demo Invoices" }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText(/synthetic demonstration invoices.*Existing invoices will not be overwritten/)).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(api.count("POST /api/invoices/seed")).toBe(0);
  });

  it("calls the endpoint once on confirm, shows real counts and refreshes the list", async () => {
    let seeded = false;
    let release!: () => void;
    const api = mockApi({
      "GET /api/invoices": () => page(seeded ? [makeInvoice()] : []),
      "POST /api/invoices/seed": () => new Promise((res) => { release = () => { seeded = true; res(seedOk); }; }),
    });
    renderAt("/invoices");
    await screen.findByText("No invoices yet");
    await userEvent.click(screen.getByRole("button", { name: "Load Demo Invoices" }));
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Load demo invoices" }));
    const confirm = within(screen.getByRole("dialog")).getByRole("button", { name: "Load demo invoices" });
    expect(confirm).toBeDisabled(); // loading state
    release();
    expect(await screen.findByText("Demo invoices loaded: 8 added, 0 already existed (8 in the demo set).")).toBeInTheDocument();
    expect(await screen.findByText("INV-1042")).toBeInTheDocument();
    expect(api.count("POST /api/invoices/seed")).toBe(1);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("explains when seeding is disabled (HTTP 403)", async () => {
    const api = mockApi({ "GET /api/invoices": () => page([]), "POST /api/invoices/seed": () => apiError(403, "SEED_DISABLED", "Demo seeding is disabled") });
    renderAt("/invoices");
    await screen.findByText("No invoices yet");
    await userEvent.click(screen.getByRole("button", { name: "Load Demo Invoices" }));
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Load demo invoices" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Demo data seeding is currently disabled.");
    expect(api.count("GET /api/invoices")).toBe(1);
  });
});

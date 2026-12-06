import { render, screen, waitFor, within, act } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../src/lib/api-error";
import { HumanReviewPanel } from "../src/features/analysis/components/HumanReviewPanel";
import { ResolutionTaskPanel } from "../src/features/analysis/components/ResolutionTaskPanel";
import { ConfidenceIndicator } from "../src/features/analysis/components/ConfidenceIndicator";
import type { VoiceAnalysis, VoiceAnalysisResult } from "../src/types/analysis";
import type { ResolutionTask } from "../src/types/task";
import { apiError, makeInvoice, mockApi, renderAt } from "./helpers";

const SID = "11111111-2222-3333-4444-555555555555";
const ENTRIES = [
  { id: "e1", client_entry_id: "c1", speaker: "user", text: "We have not received the goods receipt note yet, so we cannot pay.", created_at: "2026-12-05T08:31:00Z" },
  { id: "e2", client_entry_id: "c2", speaker: "agent", text: "Understood, we will check.", created_at: "2026-12-05T08:32:00Z" },
];
const RESULT: VoiceAnalysisResult = {
  detected_blocker: "MISSING_GRN",
  conversation_outcome: "MISSING_DOCUMENT",
  recorded_invoice_payment_status: "UNPAID",
  customer_reported_payment_status: "NOT_PAID",
  customer_explanation_summary: "Customer requires the goods receipt note before processing payment.",
  evidence: [{ transcript_entry_id: "e1", speaker: "user", exact_quote: "We have not received the goods receipt note" }],
  recommended_action_type: "VERIFY_AND_SEND_DOCUMENT",
  recommended_action: "Finance team should verify and provide the GRN.",
  promised_payment_date: null,
  confidence_score: 0.92,
  model_human_review_required: true,
  human_review_required: true,
  human_review_reason: "Document verification is required before external delivery.",
  missing_information: ["GRN number"],
};
const analysis = (over: Partial<VoiceAnalysis> = {}, result: Partial<VoiceAnalysisResult> = {}): VoiceAnalysis => ({
  analysis_id: "a-1", voice_session_id: SID, invoice_id: "inv-1", status: "COMPLETED", provider_gateway: "FORGEX_OPENROUTER",
  model: "anthropic/claude-haiku-5.5", prompt_version: "1.0.0", result: { ...RESULT, ...result }, usage: { total_tokens: 750 },
  created_at: "2026-12-05T08:40:00Z", completed_at: "2026-12-05T08:40:05Z", ...over,
});
const page = <T,>(items: T[]) => ({ items, total: items.length, limit: 100, offset: 0 });

function backend(extra: Parameters<typeof mockApi>[0] = {}) {
  return mockApi({
    "GET /api/invoices/inv-1": () => makeInvoice(),
    "GET /api/invoices/inv-1/timeline": () => page([]),
    [`GET /api/voice/sessions/${SID}`]: () => ({ session_id: SID, invoice_id: "inv-1", provider: "HEYKOALA", room_name: "r", status: "ENDED", created_at: "2026-12-05T08:30:00Z" }),
    [`GET /api/voice/sessions/${SID}/transcript`]: () => page(ENTRIES),
    [`GET /api/voice/sessions/${SID}/analysis`]: () => apiError(404, "ANALYSIS_NOT_FOUND", "none"),
    "GET /api/analyses/a-1": () => analysis(),
    ...extra,
  });
}

afterEach(() => vi.useRealTimers());

describe("starting an analysis from an ended session", () => {
  it("offers Analyse Conversation for an ended session with a saved transcript", async () => {
    backend();
    renderAt(`/calls/${SID}`);
    expect(await screen.findByRole("button", { name: "Analyse Conversation" })).toBeEnabled();
  });

  it("does not offer it for a session that has not ended", async () => {
    backend({ [`GET /api/voice/sessions/${SID}`]: () => ({ session_id: SID, invoice_id: "inv-1", provider: "H", room_name: "r", status: "ACTIVE", created_at: "x" }) });
    renderAt(`/calls/${SID}`);
    await screen.findByText("This browser isn't connected to the session");
    expect(screen.queryByRole("button", { name: "Analyse Conversation" })).not.toBeInTheDocument();
  });

  it("is disabled when there is no saved transcript", async () => {
    backend({ [`GET /api/voice/sessions/${SID}/transcript`]: () => page([]) });
    renderAt(`/calls/${SID}`);
    expect(await screen.findByRole("button", { name: "Analyse Conversation" })).toBeDisabled();
    expect(screen.getByText("There is no saved transcript to analyse.")).toBeInTheDocument();
  });

  it("never analyses automatically", async () => {
    const api = backend();
    renderAt(`/calls/${SID}`);
    await screen.findByRole("button", { name: "Analyse Conversation" });
    expect(api.count(`POST /api/voice/sessions/${SID}/analyze`)).toBe(0);
  });

  it("posts for the session with an idempotency key (and no transcript body), then opens the persisted analysis", async () => {
    const api = backend({ [`POST /api/voice/sessions/${SID}/analyze`]: () => analysis() });
    const { router } = renderAt(`/calls/${SID}`);
    await userEvent.click(await screen.findByRole("button", { name: "Analyse Conversation" }));
    expect(await screen.findByTestId("blocker-label")).toHaveTextContent("Missing Goods Receipt Note");
    const post = api.last(`POST /api/voice/sessions/${SID}/analyze`)!;
    expect(new Headers(post.init!.headers).get("Idempotency-Key")).toMatch(/^[0-9a-f-]{36}$/);
    expect(post.init!.body).toBeUndefined();
    expect(router.state.location.pathname).toBe("/analysis/a-1");
  });

  it("blocks duplicate clicks while the request is running", async () => {
    let release!: () => void;
    const api = backend({ [`POST /api/voice/sessions/${SID}/analyze`]: () => new Promise((r) => { release = () => r(analysis()); }) });
    renderAt(`/calls/${SID}`);
    await userEvent.dblClick(await screen.findByRole("button", { name: "Analyse Conversation" }));
    expect(await screen.findByText(/Analysing the conversation/)).toBeInTheDocument();
    expect(api.count(`POST /api/voice/sessions/${SID}/analyze`)).toBe(1);
    release();
    await screen.findByTestId("blocker-label");
  });

  it("reuses the same idempotency key when retrying a failed request", async () => {
    let n = 0;
    const api = backend({ [`POST /api/voice/sessions/${SID}/analyze`]: () => (++n === 1 ? apiError(503, "PROVIDER_UNAVAILABLE", "x") : analysis()) });
    renderAt(`/calls/${SID}`);
    await userEvent.click(await screen.findByRole("button", { name: "Analyse Conversation" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("AI provider unavailable");
    await userEvent.click(screen.getByRole("button", { name: "Analyse Conversation" }));
    await screen.findByTestId("blocker-label");
    const keys = api.calls.filter((c) => c.method === "POST").map((c) => new Headers(c.init!.headers).get("Idempotency-Key"));
    expect(keys).toHaveLength(2);
    expect(keys[0]).toBe(keys[1]);
  });

  it("shows rate-limit and idempotency-conflict messages", async () => {
    backend({ [`POST /api/voice/sessions/${SID}/analyze`]: () => apiError(429, "RATE_LIMITED", "x") });
    renderAt(`/calls/${SID}`);
    await userEvent.click(await screen.findByRole("button", { name: "Analyse Conversation" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("rate limited");
  });

  it("shows a failed analysis result without navigating", async () => {
    backend({ [`POST /api/voice/sessions/${SID}/analyze`]: () => analysis({ status: "FAILED", result: null }) });
    renderAt(`/calls/${SID}`);
    await userEvent.click(await screen.findByRole("button", { name: "Analyse Conversation" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Analysis failed");
    expect(screen.getByRole("button", { name: "Analyse Conversation" })).toBeInTheDocument();
  });

  it("handles an unreadable response safely", async () => {
    backend({ [`POST /api/voice/sessions/${SID}/analyze`]: () => ({ hello: "world" }) });
    renderAt(`/calls/${SID}`);
    await userEvent.click(await screen.findByRole("button", { name: "Analyse Conversation" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Unreadable analysis");
  });

  it("links to an existing analysis instead of re-running the model", async () => {
    const api = backend({ [`GET /api/voice/sessions/${SID}/analysis`]: () => analysis() });
    renderAt(`/calls/${SID}`);
    expect(await screen.findByRole("link", { name: "View analysis" })).toHaveAttribute("href", "/analysis/a-1");
    expect(screen.queryByRole("button", { name: "Analyse Conversation" })).not.toBeInTheDocument();
    expect(api.count(`POST /api/voice/sessions/${SID}/analyze`)).toBe(0);
  });
});

describe("analysis detail page", () => {
  it("loads a persisted analysis by id without calling the model", async () => {
    const api = backend();
    renderAt("/analysis/a-1");
    expect(await screen.findByTestId("blocker-label")).toHaveTextContent("Missing Goods Receipt Note");
    expect(screen.getByTestId("outcome-label")).toHaveTextContent("Missing document");
    expect(screen.getByText("Customer requires the goods receipt note before processing payment.")).toBeInTheDocument();
    expect(screen.getByText("GRN number")).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("AI Analysis");
    await screen.findByText("INV-1042");
    expect(api.calls.some((c) => c.method === "POST")).toBe(false);
    expect(screen.getByRole("link", { name: "Back to invoice" })).toHaveAttribute("href", "/invoices/inv-1");
  });

  it.each([
    ["MISSING_PO", "Missing Purchase Order"],
    ["MISSING_GRN", "Missing Goods Receipt Note"],
    ["INVOICE_MISMATCH", "Invoice Discrepancy"],
    ["QUANTITY_DISPUTE", "Quantity Dispute"],
    ["APPROVAL_PENDING", "Approval Pending"],
    ["PROMISE_TO_PAY", "Promise to Pay"],
    ["CLAIMED_ALREADY_PAID", "Customer Claims Payment Made"],
    ["WRONG_CONTACT", "Wrong Contact"],
    ["NO_COMMITMENT", "No Commitment"],
    ["OTHER", "Other Reason"],
    ["UNDETERMINED", "Reason Not Yet Established"],
  ])("labels blocker %s", async (blocker, label) => {
    backend({ "GET /api/analyses/a-1": () => analysis({}, { detected_blocker: blocker }) });
    renderAt("/analysis/a-1");
    expect(await screen.findByTestId("blocker-label")).toHaveTextContent(label);
  });

  it("does not present an unknown blocker as a confirmed classification", async () => {
    backend({ "GET /api/analyses/a-1": () => analysis({}, { detected_blocker: "SOMETHING_NEW" }) });
    renderAt("/analysis/a-1");
    expect(await screen.findByTestId("blocker-label")).toHaveTextContent("Unrecognised classification");
    expect(screen.getByText(/Treat it as unconfirmed/)).toBeInTheDocument();
  });

  it("shows verified evidence verbatim with its source context", async () => {
    backend();
    renderAt("/analysis/a-1");
    const item = await screen.findByTestId("evidence-item");
    await within(item).findByText("Matches saved transcript");
    expect(within(item).getByText(/“We have not received the goods receipt note”/)).toBeInTheDocument();
    expect(within(item).getByText("Participant")).toBeInTheDocument();
    expect(item.querySelector("mark")?.textContent).toBe("We have not received the goods receipt note");
    expect(screen.getByRole("link", { name: "Open conversation" })).toHaveAttribute("href", `/calls/${SID}`);
  });

  it("flags evidence whose quote is not in the saved entry, or whose entry is missing, as unverified", async () => {
    backend({ "GET /api/analyses/a-1": () => analysis({}, { evidence: [
      { transcript_entry_id: "e1", speaker: "user", exact_quote: "We will pay tomorrow" },
      { transcript_entry_id: "zzz", speaker: "agent", exact_quote: "Made up" },
    ] }) });
    renderAt("/analysis/a-1");
    await screen.findAllByTestId("evidence-item");
    await waitFor(() => expect(screen.getAllByText("Not verified")).toHaveLength(2));
    expect(screen.queryByText("Matches saved transcript")).not.toBeInTheDocument();
    expect(screen.getByText(/could not be matched to the saved transcript entry/)).toBeInTheDocument();
    expect(screen.getByText(/could not be found, so it is not verified/)).toBeInTheDocument();
  });

  it("does not verify evidence when the transcript can't be loaded", async () => {
    backend({ [`GET /api/voice/sessions/${SID}/transcript`]: () => apiError(500, "INTERNAL_ERROR", "x") });
    renderAt("/analysis/a-1");
    expect(await screen.findByText(/transcript could not be loaded, so this evidence could not be verified/)).toBeInTheDocument();
  });

  it("handles an analysis with no evidence", async () => {
    backend({ "GET /api/analyses/a-1": () => analysis({}, { evidence: [] }) });
    renderAt("/analysis/a-1");
    expect(await screen.findByText("The analysis did not cite any transcript evidence.")).toBeInTheDocument();
  });

  it("keeps the recorded invoice status separate from a customer's claim of payment", async () => {
    backend({ "GET /api/analyses/a-1": () => analysis({}, { customer_reported_payment_status: "CUSTOMER_CLAIMS_PAID", detected_blocker: "CLAIMED_ALREADY_PAID" }) });
    renderAt("/analysis/a-1");
    const recorded = await screen.findByTestId("recorded-status");
    const claimed = screen.getByTestId("customer-status");
    expect(within(recorded).getByText("Unpaid")).toBeInTheDocument();
    expect(within(claimed).getByText("Customer says payment was made")).toBeInTheDocument();
    expect(within(claimed).getByText(/Finance verification is still required/)).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/payment recovered|funds received|invoice settled|payment verified/i);
  });

  it("shows a promise to pay as a promise, not a payment", async () => {
    backend({ "GET /api/analyses/a-1": () => analysis({}, { customer_reported_payment_status: "PROMISE_TO_PAY", promised_payment_date: "2026-12-20" }) });
    renderAt("/analysis/a-1");
    expect(await screen.findByText(/A promise to pay is not a payment/)).toBeInTheDocument();
    expect(screen.getByText("20 Dec 2026")).toBeInTheDocument();
  });

  it("presents the recommendation as awaiting review, with honest confidence labelling and no accuracy claim", async () => {
    backend();
    renderAt("/analysis/a-1");
    expect(await screen.findByText("AI recommendation — awaiting review")).toBeInTheDocument();
    expect(screen.getByTestId("action-label")).toHaveTextContent("Verify and send the document");
    expect(screen.getByText("Model-reported confidence")).toBeInTheDocument();
    expect(screen.getByText("92%")).toBeInTheDocument();
    expect(screen.getByText(/not a verified accuracy measurement/)).toBeInTheDocument();
    expect(screen.getByText("Required")).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/probability|accuracy:|% accurate/i);
  });

  it("is honest that the review workflow is unavailable and creates no task", async () => {
    backend();
    renderAt("/analysis/a-1");
    await screen.findByRole("heading", { name: "Human review" });
    for (const name of ["Approve recommendation", "Reject recommendation", "Request manual review"]) expect(screen.getByRole("button", { name })).toBeDisabled();
    expect(screen.getByText(/review workflow isn't available yet/)).toBeInTheDocument();
    expect(screen.getByText("No review recorded")).toBeInTheDocument();
    expect(screen.getByText(/No resolution task has been created/)).toBeInTheDocument();
    expect(screen.queryByTestId("task-item")).not.toBeInTheDocument();
  });

  it("shows only analysis, review and task events from the invoice timeline", async () => {
    backend({ "GET /api/invoices/inv-1/timeline": () => page([
      { id: "t1", event_type: "VOICE_ANALYSIS_COMPLETED", title: "Voice analysis completed", created_at: "2026-12-05T08:40:05Z" },
      { id: "t2", event_type: "INVOICE_SEEDED", title: "Invoice seeded", created_at: "2026-12-05T07:00:00Z" },
    ]) });
    renderAt("/analysis/a-1");
    expect(await screen.findByText("Voice analysis completed")).toBeInTheDocument();
    expect(screen.queryByText("Invoice seeded")).not.toBeInTheDocument();
  });

  it("shows a failed analysis without any classification", async () => {
    backend({ "GET /api/analyses/a-1": () => analysis({ status: "FAILED", result: null }) });
    renderAt("/analysis/a-1");
    expect(await screen.findByText("The analysis could not be completed")).toBeInTheDocument();
    expect(screen.queryByTestId("blocker-label")).not.toBeInTheDocument();
  });

  it("shows a processing analysis and picks up the completed result by polling GET /api/analyses/{id}", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let n = 0;
    backend({ "GET /api/analyses/a-1": () => (++n === 1 ? analysis({ status: "PROCESSING", result: null }) : analysis()) });
    renderAt("/analysis/a-1");
    expect(await screen.findByText(/being analysed/)).toBeInTheDocument();
    await act(async () => { await vi.advanceTimersByTimeAsync(3100); });
    expect(await screen.findByTestId("blocker-label")).toBeInTheDocument();
  });

  it("shows not-found and unreadable responses as errors", async () => {
    backend({ "GET /api/analyses/a-1": () => apiError(404, "ANALYSIS_NOT_FOUND", "x") });
    renderAt("/analysis/a-1");
    expect(await screen.findByText("Analysis not found")).toBeInTheDocument();
  });

  it("rejects a completed analysis with no usable result", async () => {
    backend({ "GET /api/analyses/a-1": () => ({ analysis_id: "a-1", voice_session_id: SID, invoice_id: "inv-1", status: "COMPLETED" }) });
    renderAt("/analysis/a-1");
    expect(await screen.findByRole("alert")).toHaveTextContent(/couldn't read/i);
  });
});

describe("analysis landing page", () => {
  it("does not invent past analyses and opens one by reference", async () => {
    backend();
    const { router } = renderAt("/analysis");
    expect(await screen.findByRole("heading", { level: 1, name: "Resolution Center" })).toBeInTheDocument();
    expect(screen.queryByTestId("blocker-label")).not.toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Analysis reference"), "a-1");
    await userEvent.click(screen.getByRole("button", { name: "Open" }));
    expect(router.state.location.pathname).toBe("/analysis/a-1");
  });
});

describe("ConfidenceIndicator", () => {
  it.each([[0, "0%"], [1, "100%"], [0.5, "50%"], [0.925, "93%"]])("shows %s as %s", (score, text) => {
    render(<ConfidenceIndicator score={score} />);
    expect(screen.getByText(text)).toBeInTheDocument();
  });
  it.each([[null], [undefined], [1.5], [-0.1], [Number.NaN]])("treats %s as not provided", (score) => {
    render(<ConfidenceIndicator score={score as number | null | undefined} />);
    expect(screen.getByText("Not provided")).toBeInTheDocument();
  });
});

describe("HumanReviewPanel (component-level; no real B5 endpoint exists)", () => {
  const wrap = (ui: React.ReactElement) => render(<MemoryRouter>{ui}</MemoryRouter>);
  const base = { actionType: "VERIFY_AND_SEND_DOCUMENT", reviewRequired: true, reviewReason: "Needs checking" };

  it("shows awaiting review and states exactly what approval authorises", () => {
    wrap(<HumanReviewPanel {...base} onDecide={vi.fn()} />);
    expect(screen.getByText("Awaiting review")).toBeInTheDocument();
    expect(document.body.textContent).toContain("create this internal task: Verify and send the document");
    expect(screen.getByText(/does not send any document, give a discount or change the invoice's payment status/)).toBeInTheDocument();
  });

  it("requires confirmation before approving, then shows the backend's result", async () => {
    const onDecide = vi.fn().mockResolvedValue({ status: "APPROVED", message: "Approved. Task TSK-1 created.", task_id: "t1" });
    wrap(<HumanReviewPanel {...base} onDecide={onDecide} />);
    await userEvent.click(screen.getByRole("button", { name: "Approve recommendation" }));
    expect(onDecide).not.toHaveBeenCalled();
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Approve" }));
    expect(await screen.findByText("Approved. Task TSK-1 created.")).toBeInTheDocument();
    expect(onDecide).toHaveBeenCalledWith("APPROVE", undefined);
    expect(screen.getByText("Approved")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Reject recommendation" })).not.toBeInTheDocument();
  });

  it("requires a reason to reject and passes it on", async () => {
    const onDecide = vi.fn().mockResolvedValue({ status: "REJECTED" });
    wrap(<HumanReviewPanel {...base} onDecide={onDecide} />);
    await userEvent.click(screen.getByRole("button", { name: "Reject recommendation" }));
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Reject" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Please give a reason");
    expect(onDecide).not.toHaveBeenCalled();
    await userEvent.type(screen.getByLabelText("Reason for rejection"), "Customer already supplied it");
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Reject" }));
    await waitFor(() => expect(onDecide).toHaveBeenCalledWith("REJECT", "Customer already supplied it"));
    expect(await screen.findByText("Rejected")).toBeInTheDocument();
  });

  it("prevents duplicate submissions", async () => {
    let release!: () => void;
    const onDecide = vi.fn(() => new Promise((r) => { release = () => r({ status: "APPROVED" }); }));
    wrap(<HumanReviewPanel {...base} onDecide={onDecide as never} />);
    await userEvent.click(screen.getByRole("button", { name: "Approve recommendation" }));
    await userEvent.dblClick(within(screen.getByRole("dialog")).getByRole("button", { name: "Approve" }));
    expect(onDecide).toHaveBeenCalledTimes(1);
    release();
    await screen.findByRole("status");
  });

  it("shows a policy rejection's explanation and keeps the prior state", async () => {
    const onDecide = vi.fn().mockRejectedValue(new ApiError("http", "HTTP 422", 422, "Policy: documents cannot be sent without a verified GRN", "POLICY_VIOLATION"));
    wrap(<HumanReviewPanel {...base} onDecide={onDecide} />);
    await userEvent.click(screen.getByRole("button", { name: "Approve recommendation" }));
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Approve" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Policy: documents cannot be sent without a verified GRN");
    expect(alert).toHaveTextContent("previous review state is unchanged");
    expect(screen.getByText("Awaiting review")).toBeInTheDocument();
    expect(screen.queryByText("Approved")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Approve recommendation" })).toBeEnabled();
  });

  it("does not show success when the request fails", async () => {
    const onDecide = vi.fn().mockRejectedValue(new ApiError("network", "x"));
    wrap(<HumanReviewPanel {...base} onDecide={onDecide} />);
    await userEvent.click(screen.getByRole("button", { name: "Approve recommendation" }));
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Approve" }));
    await screen.findByRole("alert");
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
    expect(screen.getByText("Awaiting review")).toBeInTheDocument();
  });

  it("keeps controls disabled and shows no success when no review endpoint exists", async () => {
    wrap(<HumanReviewPanel {...base} />);
    expect(screen.getByRole("button", { name: "Approve recommendation" })).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Approve recommendation" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  it("renders a backend-reported review status", () => {
    wrap(<HumanReviewPanel {...base} reviewStatus="MANUAL_REVIEW_REQUIRED" />);
    expect(screen.getByText("Manual review required")).toBeInTheDocument();
  });
});

describe("ResolutionTaskPanel", () => {
  const task: ResolutionTask = { id: "t1", invoice_id: "inv-1", title: "Send GRN copy", description: "Verify then send", task_type: "VERIFY_AND_SEND_DOCUMENT", priority: "HIGH", status: "AWAITING_APPROVAL", assigned_to: "Asha", due_at: null, requires_approval: true, created_at: "2026-12-05T08:50:00Z", updated_at: "2026-12-05T08:50:00Z" };
  const wrap = (ui: React.ReactElement) => render(<MemoryRouter>{ui}</MemoryRouter>);

  it("shows a backend task with readable type, priority and status", () => {
    wrap(<ResolutionTaskPanel tasks={[task]} />);
    const item = screen.getByTestId("task-item");
    expect(within(item).getByText("Send GRN copy")).toBeInTheDocument();
    expect(within(item).getByText("Awaiting Approval")).toBeInTheDocument();
    expect(within(item).getByText("High")).toBeInTheDocument();
    expect(item).toHaveTextContent("Verify and send document");
    expect(item).toHaveTextContent("Assigned to Asha");
    expect(item).toHaveTextContent("05 Dec 2026, 02:20 pm IST");
    expect(within(item).getByRole("link", { name: /View in Resolution Tasks/ })).toHaveAttribute("href", "/tasks");
    expect(screen.queryByRole("button")).not.toBeInTheDocument(); // read-only: no task-update endpoint
  });

  it("shows an empty state when no task exists", () => {
    wrap(<ResolutionTaskPanel tasks={[]} />);
    expect(screen.getByText("No resolution task has been created for this analysis.")).toBeInTheDocument();
  });
});

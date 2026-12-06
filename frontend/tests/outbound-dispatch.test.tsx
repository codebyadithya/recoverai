import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { render } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { LiveOutboundCall } from "../src/features/outbound/LiveOutboundCall";
import { apiError, json, makeInvoice, mockApi } from "./helpers";

const inv = (over = {}) => makeInvoice({ is_demo: false, source: "MANUAL", contact_phone: "+91 98765 43210", ...over });
const READY = { outbound_enabled: true, provider_settings_complete: true, caller_id_configured: true, caller_id: "+918040001234", recording_disclosure_enabled: true, operator_token_configured: true, ready: true };
const LANGS = { languages: [{ language_code: "en-IN", display_name: "English", native_name: "English", enabled: true, selectable: true, validation_status: "CONFIGURED", stt_model: "m", tts_model: "m" }] };
const CALL = { outbound_call_id: "oc-1", invoice_id: "inv-1", voice_session_id: "vs-1", state: "ACCEPTED", destination_masked: "+91******3210", answered_confirmed: false, language_code: "en-IN", failure_code: null, failure_message: null, dispatched_at: "2026-12-05T08:30:00Z", callback_received_at: null, completed_at: null, created_at: "2026-12-05T08:30:00Z", updated_at: "2026-12-05T08:30:01Z", room_name: "r", reused: false };
const TOKEN = "operator-secret-token-value";

const base = (extra: Parameters<typeof mockApi>[0] = {}) => mockApi({ "GET /api/outbound/readiness": () => json(READY), "GET /api/voice/languages": () => json(LANGS), ...extra });
const open = (invoice = inv(), pollMs = 20) => render(<LiveOutboundCall invoice={invoice} onClose={() => {}} pollMs={pollMs} />);
async function arm(token = TOKEN) {
  const place = await screen.findByRole("button", { name: "Place Phone Call" });
  await screen.findByText("+91 80 4000 1234".replace(/ /g, " ")).catch(() => undefined);
  await userEvent.type(screen.getByLabelText("Operator authentication"), token);
  await userEvent.click(screen.getByRole("checkbox", { name: /verified the destination/ }));
  return place;
}
afterEach(() => { vi.unstubAllGlobals(); sessionStorage.clear(); localStorage.clear(); });

describe("live outbound dispatch", () => {
  it("shows loading then facts from readiness; place is disabled until token + confirmation", async () => {
    base();
    open();
    expect(screen.getByRole("button", { name: "Place Phone Call" })).toBeDisabled();
    expect(await screen.findByText("+918040001234")).toBeInTheDocument();
    const place = screen.getByRole("button", { name: "Place Phone Call" });
    await userEvent.click(screen.getByRole("checkbox"));
    expect(place).toBeDisabled(); // no token yet
    await userEvent.type(screen.getByLabelText("Operator authentication"), TOKEN);
    expect(place).toBeEnabled();
    expect(screen.getByLabelText("Operator authentication")).toHaveAttribute("type", "password");
  });

  it.each([
    [{ ...READY, outbound_enabled: false, ready: false }, /switched off/],
    [{ ...READY, operator_token_configured: false, ready: false }, /no operator token/],
    [{ ...READY, caller_id_configured: false, caller_id: null, ready: false }, /fully configured/],
  ])("stays disabled when the server isn't ready (%#)", async (r, text) => {
    base({ "GET /api/outbound/readiness": () => json(r) });
    open();
    expect(await screen.findByText(text)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Place Phone Call" })).toBeDisabled();
  });

  it("stays disabled when readiness cannot be loaded", async () => {
    base({ "GET /api/outbound/readiness": () => apiError(500, "INTERNAL", "x") });
    open();
    expect(await screen.findByText(/could not be loaded/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Place Phone Call" })).toBeDisabled();
  });

  it("warns about CALLTEST synthetic invoices", async () => {
    base();
    open(inv({ invoice_number: "CALLTEST-001" }));
    expect(await screen.findByText(/Synthetic demo invoice/)).toBeInTheDocument();
  });

  it("sends one authorised POST, clears the token, never stores it, and shows ACCEPTED honestly then polls", async () => {
    let state = "ACCEPTED";
    const api = base({
      "POST /api/outbound/operator/calls": () => json(CALL, 201),
      "GET /api/outbound/calls/oc-1": () => json({ ...CALL, state }),
    });
    open();
    await screen.findByText("+918040001234");
    const place = await arm();
    await userEvent.dblClick(place);
    const dlg = await screen.findByRole("dialog", { name: "Outbound call status" });
    expect(within(dlg).getByText("Provider accepted")).toBeInTheDocument();
    expect(dlg).toHaveTextContent("does not confirm that the customer answered");
    const posts = api.calls.filter((c) => c.method === "POST");
    expect(posts).toHaveLength(1);
    const headers = new Headers(posts[0]!.init!.headers);
    expect(headers.get("X-RecoverAI-Operator-Token")).toBe(TOKEN);
    expect(headers.get("Idempotency-Key")!.length).toBeGreaterThanOrEqual(8);
    expect(JSON.parse(String(posts[0]!.init!.body))).toEqual({ invoice_id: "inv-1", destination_number: "+919876543210", confirm: true, language_code: "en-IN" });
    expect(JSON.stringify({ ...sessionStorage }) + JSON.stringify({ ...localStorage })).not.toContain(TOKEN);
    expect(document.body.innerHTML).not.toContain(TOKEN);
    state = "ROOM_ACTIVE";
    expect(await within(dlg).findByText("Call activity detected")).toBeInTheDocument();
    state = "COMPLETED";
    expect(await within(dlg).findByText("Call completed")).toBeInTheDocument();
    expect(within(dlg).getByRole("link", { name: "View saved transcript" })).toHaveAttribute("href", "/calls/vs-1");
  });

  it("wrong token: shows error, clears the field, allows retry with the same key", async () => {
    let n = 0;
    const api = base({ "POST /api/outbound/operator/calls": () => (n++ === 0 ? apiError(401, "OPERATOR_TOKEN_INVALID", "bad") : json(CALL, 201)) });
    open();
    await screen.findByText("+918040001234");
    await userEvent.click(await arm("wrongtoken"));
    expect(await screen.findByRole("alert")).toHaveTextContent("not accepted. No call was placed");
    expect(screen.getByLabelText("Operator authentication")).toHaveValue("");
    await userEvent.type(screen.getByLabelText("Operator authentication"), TOKEN);
    await userEvent.click(screen.getByRole("button", { name: "Place Phone Call" }));
    await screen.findByRole("dialog", { name: "Outbound call status" });
    const keys = api.calls.filter((c) => c.method === "POST").map((c) => new Headers(c.init!.headers).get("Idempotency-Key"));
    expect(keys[0]).toBe(keys[1]);
  });

  it("provider failure with a saved record locks the form; no second dial", async () => {
    const api = base({ "POST /api/outbound/operator/calls": () => apiError(504, "HEYKOALA_TIMEOUT", "t") });
    open();
    await screen.findByText("+918040001234");
    await userEvent.click(await arm());
    expect(await screen.findByRole("alert")).toHaveTextContent("Do not place another call");
    expect(screen.getByRole("button", { name: "Place Phone Call" })).toBeDisabled();
    expect(api.calls.filter((c) => c.method === "POST")).toHaveLength(1);
  });

  it("network failure is reported as unknown outcome, with no auto-retry", async () => {
    const api = base({ "POST /api/outbound/operator/calls": () => { throw new TypeError("net"); } });
    open();
    await screen.findByText("+918040001234");
    await userEvent.click(await arm());
    expect(await screen.findByRole("alert")).toHaveTextContent("may or may not have been placed");
    await new Promise((r) => setTimeout(r, 100));
    expect(api.calls.filter((c) => c.method === "POST")).toHaveLength(1);
    await waitFor(() => expect(screen.getByLabelText("Operator authentication")).toHaveValue(""));
  });

  it("makes no readiness request for a demo invoice", async () => {
    const api = base();
    open(makeInvoice());
    expect(await screen.findByRole("alert")).toHaveTextContent("Demo record");
    expect(api.calls.filter((c) => c.path.startsWith("/api/outbound"))).toHaveLength(0);
  });
});

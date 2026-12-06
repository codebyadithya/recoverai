import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CallCustomerAction } from "../src/features/outbound/CallCustomerAction";
import { OutboundCallConfirmDialog } from "../src/features/outbound/OutboundCallConfirmDialog";
import type { OutboundReadiness } from "../src/features/outbound/OutboundCallConfirmDialog";
import { OutboundCallHistory } from "../src/features/outbound/OutboundCallHistory";
import { OutboundStatusBadge, OutboundStatusNotice } from "../src/features/outbound/OutboundStatusBadge";
import { OUTBOUND_CALL_STATUSES, OUTBOUND_STATUS_META } from "../src/features/outbound/outboundStatus";
import { assessDestination, maskPhone } from "../src/features/outbound/destination";
import { apiError, json, makeInvoice, mockApi, renderAt } from "./helpers";

const real = (over = {}) => makeInvoice({ is_demo: false, source: "MANUAL", contact_phone: "+91 98765 43210", contact_name: "Anita Desai", ...over });
const READY_API = { outbound_enabled: true, provider_settings_complete: true, caller_id_configured: true, caller_id: "+918040001234", recording_disclosure_enabled: true, operator_token_configured: true, ready: true };
const LANGS = { languages: [{ language_code: "en-IN", display_name: "English", native_name: "English", enabled: true, selectable: true, validation_status: "CONFIGURED", stt_model: "m", tts_model: "m" }] };
const READY: OutboundReadiness = { state: "ready", callerId: "+91 80 4000 1234", recordingDisclosure: "enabled" };
afterEach(() => vi.unstubAllGlobals());

describe("destination assessment", () => {
  it("accepts a real E.164 number and normalises formatting", () => {
    const d = assessDestination(real());
    expect(d).toMatchObject({ state: "valid", e164: "+919876543210", display: "+91 98765 43210" });
  });
  it("never offers demo records, even with a well-formed number", () => {
    expect(assessDestination(makeInvoice({ is_demo: true, contact_phone: "+919876543210" })).state).toBe("demo");
  });
  it.each([[null, "missing"], ["  ", "missing"], ["98765", "invalid"], ["+0123456789", "invalid"], ["+91 99999 99999", "placeholder"], ["+911234567890", "placeholder"]])("%s -> %s", (phone, state) => {
    expect(assessDestination({ is_demo: false, contact_phone: phone }).state).toBe(state);
  });
  it("masks all but country code and last two digits", () => {
    expect(maskPhone("+919876543210")).toBe("+91 ••••• ••10");
  });
});

describe("Call Customer action", () => {
  it("opens the confirmation dialog and makes no state-changing request", async () => {
    const api = mockApi({ "GET /api/outbound/readiness": () => json(READY_API), "GET /api/voice/languages": () => json(LANGS) });
    render(<CallCustomerAction invoice={real()} />);
    expect(screen.queryByRole("dialog")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Call Customer" }));
    expect(screen.getByRole("dialog", { name: "Confirm outbound call" })).toBeInTheDocument();
    expect(api.calls.some((c) => c.method !== "GET")).toBe(false);
  });
  it.each(["PAID", "CANCELLED"] as const)("is disabled for %s invoices", (payment_status) => {
    render(<CallCustomerAction invoice={real({ payment_status })} />);
    expect(screen.getByRole("button", { name: "Call Customer" })).toBeDisabled();
  });
  it("is disabled when nothing is outstanding", () => {
    render(<CallCustomerAction invoice={real({ balance_due_paise: 0 })} />);
    expect(screen.getByRole("button", { name: "Call Customer" })).toBeDisabled();
  });
});

describe("confirmation dialog", () => {
  const open = (inv = real(), readiness: OutboundReadiness = READY, onConfirm?: () => void, onClose = vi.fn()) => {
    render(<OutboundCallConfirmDialog invoice={inv} readiness={readiness} onConfirm={onConfirm} onClose={onClose} />);
    return { onClose, place: screen.getByRole("button", { name: "Place Phone Call" }), check: screen.getByRole("checkbox", { name: /verified the destination number/ }) };
  };

  it("shows invoice, contact, destination and caller ID as separate labelled values", () => {
    open();
    const dlg = screen.getByRole("dialog");
    expect(within(dlg).getByText("INV-1042")).toBeInTheDocument();
    expect(within(dlg).getByText("Anita Desai")).toBeInTheDocument();
    expect(within(dlg).getByText("₹1,00,000")).toBeInTheDocument();
    const dest = within(dlg).getByText("Calling (destination)").nextElementSibling!;
    const from = within(dlg).getByText("Calling from (caller ID)").nextElementSibling!;
    expect(dest).toHaveTextContent("+91 98765 43210");
    expect(dest).not.toHaveTextContent("80 4000 1234");
    expect(from).toHaveTextContent("+91 80 4000 1234");
    expect(from).not.toHaveTextContent("98765");
  });
  it("does not invent caller ID or recording status while readiness is unavailable", () => {
    open(real(), { state: "unavailable", reason: "Outbound calling status could not be loaded." });
    const dlg = screen.getByRole("dialog");
    expect(within(dlg).getByText("Calling from (caller ID)").nextElementSibling).toHaveTextContent("Not available");
    expect(within(dlg).getByText("Recording notice").nextElementSibling).toHaveTextContent("Not available");
    expect(within(dlg).getByRole("status")).toHaveTextContent("could not be loaded");
  });
  it("only states recording disclosure the backend reports", () => {
    open(real(), { state: "ready", callerId: "+918040001234", recordingDisclosure: "unknown" });
    expect(screen.getByText("Recording disclosure status isn't reported.")).toBeInTheDocument();
  });
  it("keeps Place Phone Call disabled until the checkbox is ticked, then enables it once", async () => {
    const onConfirm = vi.fn();
    const { place, check } = open(real(), READY, onConfirm);
    expect(place).toBeDisabled();
    await userEvent.click(check);
    expect(place).toBeEnabled();
    await userEvent.dblClick(place);
    expect(onConfirm).toHaveBeenCalledTimes(1);
  });
  it("blocks the final button while submitting", async () => {
    const onConfirm = vi.fn();
    const { rerender } = render(<OutboundCallConfirmDialog invoice={real()} readiness={READY} onConfirm={onConfirm} onClose={() => {}} />);
    await userEvent.click(screen.getByRole("checkbox"));
    rerender(<OutboundCallConfirmDialog invoice={real()} readiness={READY} onConfirm={onConfirm} submitting onClose={() => {}} />);
    expect(screen.getByRole("button", { name: "Place Phone Call" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Cancel" })).toBeDisabled();
  });
  it("stays disabled with no dispatch handler, even when ready and confirmed", async () => {
    const { place, check } = open(real(), READY, undefined);
    await userEvent.click(check);
    expect(place).toBeDisabled();
    expect(screen.getByText("Phone dispatch isn't connected yet.")).toBeInTheDocument();
  });
  it("stays disabled when readiness is unavailable", async () => {
    const { place, check } = open(real(), { state: "unavailable", reason: "x" }, vi.fn());
    await userEvent.click(check);
    expect(place).toBeDisabled();
  });
  it("blocks demo records with a clear warning and disables the checkbox", () => {
    const { place, check } = open(makeInvoice({ is_demo: true, contact_phone: "+919876543210" }), READY, vi.fn());
    expect(screen.getByRole("alert")).toHaveTextContent("Demo record");
    expect(screen.queryByText("+91 98765 43210")).toBeNull();
    expect(check).toBeDisabled();
    expect(place).toBeDisabled();
  });
  it.each([["+1234", "can't be dialled"], [null, "No phone number"]])("rejects %s", (phone, text) => {
    const { place } = open(real({ contact_phone: phone }), READY, vi.fn());
    expect(screen.getByRole("alert")).toHaveTextContent(text);
    expect(place).toBeDisabled();
  });
  it("Cancel and Escape close without calling confirm or the network", async () => {
    const api = mockApi({});
    const onConfirm = vi.fn();
    const { onClose } = open(real(), READY, onConfirm);
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    await userEvent.keyboard("{Escape}");
    expect(onClose).toHaveBeenCalledTimes(2);
    expect(onConfirm).not.toHaveBeenCalled();
    expect(api.fetchMock).not.toHaveBeenCalled();
  });
  it("is a modal dialog with focus inside, trapped on Tab, and restored on close", async () => {
    const opener = document.createElement("button");
    document.body.append(opener);
    opener.focus();
    const { unmount } = render(<OutboundCallConfirmDialog invoice={real()} readiness={READY} onClose={() => {}} />);
    const dlg = screen.getByRole("dialog");
    expect(dlg).toHaveAttribute("aria-modal", "true");
    expect(dlg.contains(document.activeElement)).toBe(true);
    for (let i = 0; i < 6; i++) await userEvent.tab();
    expect(dlg.contains(document.activeElement)).toBe(true);
    unmount();
    expect(opener).toHaveFocus();
    opener.remove();
  });
});

describe("status presentation", () => {
  it("renders every documented status with a text label", () => {
    for (const s of OUTBOUND_CALL_STATUSES) {
      const { unmount } = render(<OutboundStatusBadge status={s} />);
      expect(screen.getByText(OUTBOUND_STATUS_META[s].label)).toBeInTheDocument();
      unmount();
    }
  });
  it.each(["ACCEPTED", "ROOM_ACTIVE"] as const)("%s never claims the customer answered", (s) => {
    render(<OutboundStatusNotice status={s} />);
    const text = screen.getByRole("status").textContent!;
    expect(text).toMatch(/does not confirm that the customer answered/);
    expect(text).not.toMatch(/connected|conversation completed/i);
    expect(OUTBOUND_STATUS_META[s].label).not.toMatch(/answer|connected/i);
  });
  it("OUTCOME_UNKNOWN is a warning, not a failure, with a record link", () => {
    render(<OutboundStatusNotice status="OUTCOME_UNKNOWN" recordHref="/calls/abc" />);
    expect(screen.getByRole("alert")).toHaveTextContent("Do not place another call");
    expect(screen.getByRole("link", { name: /existing call record/ })).toHaveAttribute("href", "/calls/abc");
    expect(screen.queryByText(/failed/i)).toBeNull();
  });
  it("FAILED shows failure; EXPIRED is handled; unknown strings render verbatim", () => {
    render(<><OutboundStatusBadge status="FAILED" /><OutboundStatusBadge status="EXPIRED" /><OutboundStatusBadge status="RINGING" /></>);
    expect(screen.getByText("Call failed")).toBeInTheDocument();
    expect(screen.getByText("Record expired")).toBeInTheDocument();
    expect(screen.getByText("RINGING")).toBeInTheDocument();
  });
});

describe("call history", () => {
  it("shows unavailable, loading, empty and error-with-retry states", async () => {
    const onRetry = vi.fn();
    const { rerender } = render(<OutboundCallHistory state={{ kind: "unavailable" }} />);
    expect(screen.getByRole("status")).toHaveTextContent("once phone calling is connected");
    rerender(<OutboundCallHistory state={{ kind: "loading" }} />);
    expect(screen.getByRole("status", { name: "Loading outbound calls" })).toBeInTheDocument();
    rerender(<OutboundCallHistory state={{ kind: "loaded", rows: [] }} />);
    expect(screen.getByText("No outbound calls yet.")).toBeInTheDocument();
    rerender(<OutboundCallHistory state={{ kind: "error", message: "Couldn't load calls.", onRetry }} />);
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(onRetry).toHaveBeenCalled();
  });
  it("lists rows with IST time, masked destination and status", () => {
    render(<OutboundCallHistory state={{ kind: "loaded", rows: [{ id: "1", createdAt: "2026-12-05T08:30:00Z", maskedDestination: maskPhone("+919876543210"), status: "ACCEPTED", language: "English", detailHref: "/calls/1" }] }} />);
    expect(screen.getByText(/05 Dec 2026, 02:00 pm/i)).toBeInTheDocument();
    expect(screen.getByText("+91 ••••• ••10")).toBeInTheDocument();
    expect(screen.getByText("Provider accepted")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "View details" })).toHaveAttribute("href", "/calls/1");
  });
});

describe("invoice detail integration", () => {
  const none = { items: [], total: 0, limit: 20, offset: 0 };
  const setup = (inv = makeInvoice(), calls: unknown = none, extra: Parameters<typeof mockApi>[0] = {}) =>
    mockApi({ "GET /api/invoices/inv-1": () => json(inv), "GET /api/invoices/inv-1/timeline": () => json({ items: [], total: 0, limit: 50, offset: 0 }), "GET /api/outbound/calls": () => json(calls), ...extra });
  it("shows Call Customer next to the unchanged browser voice action and a distinct history card", async () => {
    setup();
    renderAt("/invoices/inv-1");
    expect(await screen.findByRole("button", { name: "Call Customer" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Start AI Voice Session" })).toBeEnabled();
    expect(screen.getByRole("heading", { name: "Outbound calls" })).toBeInTheDocument();
  });
  it("opening the dialog on a demo invoice issues no outbound request and blocks dialling", async () => {
    const api = setup();
    renderAt("/invoices/inv-1");
    await userEvent.click(await screen.findByRole("button", { name: "Call Customer" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Demo record");
    expect(screen.getByRole("button", { name: "Place Phone Call" })).toBeDisabled();
    expect(api.calls.some((c) => c.method !== "GET")).toBe(false);
    expect(api.calls.filter((c) => c.path.startsWith("/api/outbound")).map((c) => `${c.method} ${c.path}`)).toEqual(["GET /api/outbound/calls"]);
  });
  it("is unavailable for a paid invoice while voice rules stay the same", async () => {
    setup(makeInvoice({ payment_status: "PAID", balance_due_paise: 0 }));
    renderAt("/invoices/inv-1");
    expect(await screen.findByRole("button", { name: "Call Customer" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Start AI Voice Session" })).toBeDisabled();
  });
  void apiError;

  const CALL = { outbound_call_id: "oc-1", invoice_id: "inv-1", voice_session_id: "vs-1", state: "ACCEPTED", destination_masked: "+91******3210", answered_confirmed: false, language_code: "kn-IN", failure_code: null, failure_message: null, dispatched_at: "2026-12-05T08:30:00Z", callback_received_at: null, completed_at: null, created_at: "2026-12-05T08:30:00Z", updated_at: "2026-12-05T08:30:01Z" };
  it("lists this invoice's persisted calls, filtered by invoice_id, masked, with IST time and honest status", async () => {
    const api = setup(makeInvoice(), { items: [CALL], total: 1, limit: 20, offset: 0 });
    renderAt("/invoices/inv-1");
    expect(await screen.findByText("Provider accepted")).toBeInTheDocument();
    expect(screen.getByText("+91******3210")).toBeInTheDocument();
    expect(screen.getAllByText(/05 Dec 2026, 02:00 pm/i).length).toBeGreaterThanOrEqual(1); // created + dispatched
    expect(screen.getByText("kn-IN")).toBeInTheDocument();
    expect(screen.queryByText(/answered|connected successfully/i)).toBeNull();
    expect(api.last("GET /api/outbound/calls")!.url.searchParams.get("invoice_id")).toBe("inv-1");
  });
  it("shows an empty state, then an unresolved OUTCOME_UNKNOWN warning on refresh", async () => {
    let n = 0;
    setup(makeInvoice(), none, { "GET /api/outbound/calls": () => json(n++ === 0 ? none : { items: [{ ...CALL, state: "OUTCOME_UNKNOWN" }], total: 1, limit: 20, offset: 0 }) });
    renderAt("/invoices/inv-1");
    expect(await screen.findByText("No outbound calls yet.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Refresh" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Do not place another call");
  });
  it("shows a retryable error when the list can't be loaded", async () => {
    let fail = true;
    setup(makeInvoice(), none, { "GET /api/outbound/calls": () => (fail ? apiError(500, "INTERNAL", "boom") : json(none)) });
    renderAt("/invoices/inv-1");
    const retry = await screen.findByRole("button", { name: "Retry" });
    fail = false;
    await userEvent.click(retry);
    expect(await screen.findByText("No outbound calls yet.")).toBeInTheDocument();
  });
});

describe("security: no dispatch token or provider secret in client source", () => {
  const sources = import.meta.glob("../src/**/*.{ts,tsx}", { query: "?raw", import: "default", eager: true }) as Record<string, string>;
  it("never references the dispatch header, token env names or provider keys", () => {
    const entries = Object.entries(sources);
    expect(entries.length).toBeGreaterThan(50);
    for (const [file, text] of entries) {
      expect(text, file).not.toMatch(/X-RecoverAI-Call-Token|DISPATCH_TOKEN|SARVAM|HEYKOALA_API/i);
      expect(text, file).not.toMatch(/VITE_[A-Z_]*(TOKEN|SECRET|KEY)/);
    }
  });
});

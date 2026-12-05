import { StrictMode } from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { routes } from "../src/app/router";
import { voiceRegistry } from "../src/features/voice/sessionController";
import { apiError, makeInvoice, mockApi, renderAt } from "./helpers";

// --- Fake of the real SDK surface (see node_modules/@heykoalaai/client/dist/index.d.ts) ---
const sdk = vi.hoisted(() => {
  type L = (...a: any[]) => void;
  const state = { instances: [] as any[], startImpl: null as null | (() => Promise<void>) };
  class HeyKoalaError extends Error {
    code: string;
    cause?: unknown;
    constructor(code: string, message: string, options?: { cause?: unknown }) {
      super(message);
      this.code = code;
      this.cause = options?.cause;
    }
  }
  class HeyKoalaCall {
    listeners = new Map<string, Set<L>>();
    status = "idle";
    isMuted = false;
    start = vi.fn(async (_o: unknown) => { if (state.startImpl) await state.startImpl(); });
    end = vi.fn(async () => {});
    toggleMute = vi.fn(async () => { this.isMuted = !this.isMuted; this.emit("muted", this.isMuted); });
    constructor() { state.instances.push(this); }
    on(ev: string, fn: L) {
      if (!this.listeners.has(ev)) this.listeners.set(ev, new Set());
      this.listeners.get(ev)!.add(fn);
      return () => { this.listeners.get(ev)?.delete(fn); };
    }
    off(ev: string, fn: L) { this.listeners.get(ev)?.delete(fn); }
    emit(ev: string, ...a: unknown[]) { [...(this.listeners.get(ev) ?? [])].forEach((f) => f(...a)); }
    listenerCount() { return [...this.listeners.values()].reduce((n, s) => n + s.size, 0); }
  }
  return { state, HeyKoalaCall, HeyKoalaError };
});
vi.mock("@heykoalaai/client", () => ({ HeyKoalaCall: sdk.HeyKoalaCall, HeyKoalaError: sdk.HeyKoalaError }));

const TOKEN = "tok-SECRET-123";
const SESSION = { session_id: "11111111-2222-3333-4444-555555555555", invoice_id: "inv-1", provider: "HEYKOALA", room_name: "webcall-x", agent_name: "A", participant_identity: "p1", participant_name: "RecoverAI Demo Participant", status: "READY", created_at: "2026-12-05T08:30:00Z" };
const SID = SESSION.session_id;

const call = () => sdk.state.instances[0] as InstanceType<typeof sdk.HeyKoalaCall>;
const emit = (ev: string, ...a: unknown[]) => act(() => call().emit(ev, ...a));

function backend(extra: Parameters<typeof mockApi>[0] = {}, invoice = makeInvoice()) {
  return mockApi({
    "GET /api/invoices/inv-1": () => invoice,
    "GET /api/invoices/inv-1/timeline": () => ({ items: [], total: 0, limit: 50, offset: 0 }),
    "POST /api/voice/sessions": () => ({ ...SESSION, token: TOKEN }),
    [`GET /api/voice/sessions/${SID}`]: () => SESSION,
    [`GET /api/voice/sessions/${SID}/transcript`]: () => ({ items: [], total: 0, limit: 100, offset: 0 }),
    [`POST /api/voice/sessions/${SID}/transcript`]: () => ({ client_entry_id: "x", speaker: "user", text: "x" }),
    ...extra,
  });
}

function mic(result: "ok" | string) {
  const stop = vi.fn();
  const getUserMedia = vi.fn(async () => {
    if (result !== "ok") throw Object.assign(new Error(result), { name: result });
    return { getTracks: () => [{ stop }] };
  });
  Object.defineProperty(navigator, "mediaDevices", { value: { getUserMedia }, configurable: true });
  return { getUserMedia, stop };
}

async function openDialog() {
  await userEvent.click(await screen.findByRole("button", { name: "Start AI Voice Session" }));
  return screen.getByRole("dialog");
}
async function startSession() {
  const dialog = await openDialog();
  await userEvent.click(within(dialog).getByRole("button", { name: "Start session" }));
  return screen.findByRole("button", { name: "Join voice session" });
}
async function join() {
  await userEvent.click(await startSession());
  await waitFor(() => expect(sdk.state.instances).toHaveLength(1));
}

beforeEach(() => {
  sdk.state.instances.length = 0;
  sdk.state.startImpl = null;
  voiceRegistry.clear();
  localStorage.clear();
  sessionStorage.clear();
  mic("ok");
});

describe("starting a session from an invoice", () => {
  it("shows a readiness panel, then creates the session for the real invoice UUID with an idempotency key", async () => {
    const api = backend();
    const m = mic("ok");
    renderAt("/invoices/inv-1");
    const dialog = await openDialog();
    expect(within(dialog).getByText(/does not place a phone call/i)).toBeInTheDocument();
    expect(within(dialog).getByText("INV-1042")).toBeInTheDocument();
    expect(within(dialog).getByText("₹1,00,000")).toBeInTheDocument(); // outstanding, from backend balance
    expect(m.getUserMedia).not.toHaveBeenCalled(); // no mic request before the user confirms
    await userEvent.click(within(dialog).getByRole("button", { name: "Start session" }));
    await screen.findByRole("button", { name: "Join voice session" });
    const post = api.last("POST /api/voice/sessions")!;
    expect(JSON.parse(String(post.init!.body))).toEqual({ invoice_id: "inv-1", participant_name: "RecoverAI Demo Participant" });
    expect(new Headers(post.init!.headers).get("Idempotency-Key")).toMatch(/^[0-9a-f-]{36}$/);
    expect(m.stop).toHaveBeenCalled(); // preflight stream released
    expect(sdk.state.instances).toHaveLength(0); // no SDK instance until the user joins
  });

  it("prevents duplicate session creation on rapid clicks", async () => {
    const api = backend();
    renderAt("/invoices/inv-1");
    const dialog = await openDialog();
    await userEvent.dblClick(within(dialog).getByRole("button", { name: "Start session" }));
    await screen.findByRole("button", { name: "Join voice session" });
    expect(api.count("POST /api/voice/sessions")).toBe(1);
  });

  it.each([["PAID"], ["CANCELLED"]])("disables the action for %s invoices", async (status) => {
    backend({}, makeInvoice({ payment_status: status as never, balance_due_paise: status === "PAID" ? 0 : 100 }));
    renderAt("/invoices/inv-1");
    expect(await screen.findByRole("button", { name: "Start AI Voice Session" })).toBeDisabled();
  });

  it("disables the action when the backend balance is zero", async () => {
    backend({}, makeInvoice({ balance_due_paise: 0 }));
    renderAt("/invoices/inv-1");
    expect(await screen.findByRole("button", { name: "Start AI Voice Session" })).toBeDisabled();
  });

  it("shows the backend's refusal when it rejects eligibility", async () => {
    const api = backend({ "POST /api/voice/sessions": () => apiError(422, "VALIDATION_ERROR", "Invoice has no outstanding balance") });
    renderAt("/invoices/inv-1");
    const dialog = await openDialog();
    await userEvent.click(within(dialog).getByRole("button", { name: "Start session" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("Invoice has no outstanding balance");
    expect(sdk.state.instances).toHaveLength(0);
    expect(api.count("POST /api/voice/sessions")).toBe(1);
  });

  it("explains a missing backend endpoint without faking a session", async () => {
    backend({ "POST /api/voice/sessions": () => apiError(404, "NOT_FOUND", "Not Found") });
    renderAt("/invoices/inv-1");
    const dialog = await openDialog();
    await userEvent.click(within(dialog).getByRole("button", { name: "Start session" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent(/voice backend may not be available/i);
  });

  it("handles denied permission, missing microphone and a busy microphone without calling the backend", async () => {
    const api = backend();
    renderAt("/invoices/inv-1");
    for (const [name, text] of [["NotAllowedError", "Microphone access is blocked"], ["NotFoundError", "No microphone detected"], ["NotReadableError", "Microphone unavailable"]] as const) {
      mic(name);
      const dialog = screen.queryByRole("dialog") ?? (await openDialog());
      await userEvent.click(within(dialog).getByRole("button", { name: /Start session|Try again/ }));
      expect(await within(dialog).findByRole("alert")).toHaveTextContent(text);
    }
    expect(api.count("POST /api/voice/sessions")).toBe(0);
  });

  it("handles a network failure with a safe retry", async () => {
    let n = 0;
    const api = backend({ "POST /api/voice/sessions": () => { if (++n === 1) throw new TypeError("net"); return { ...SESSION, token: TOKEN }; } });
    renderAt("/invoices/inv-1");
    const dialog = await openDialog();
    await userEvent.click(within(dialog).getByRole("button", { name: "Start session" }));
    const alert = await within(dialog).findByRole("alert");
    expect(alert).toHaveTextContent("We couldn't confirm the session was created");
    expect(alert).toHaveTextContent(/duplicate session isn't created/);
    await userEvent.click(within(dialog).getByRole("button", { name: "Check and try again" }));
    await screen.findByRole("button", { name: "Join voice session" });
    const keys = api.calls.filter((c) => c.path === "/api/voice/sessions").map((c) => new Headers(c.init!.headers).get("Idempotency-Key"));
    expect(keys[0]).toBe(keys[1]); // retry replays the same idempotency key
  });
});

describe("browser SDK lifecycle", () => {
  it("joins with the provider token, keeping it out of storage, the URL and the page", async () => {
    backend();
    const { router } = renderAt("/invoices/inv-1");
    await join();
    expect(call().start).toHaveBeenCalledTimes(1);
    expect(call().start).toHaveBeenCalledWith({ token: TOKEN });
    expect(router.state.location.pathname).toBe(`/calls/${SID}`);
    expect(router.state.location.search + router.state.location.hash).not.toContain("tok-");
    expect(JSON.stringify(router.state.location.state)).not.toContain(TOKEN);
    expect(JSON.stringify({ ...localStorage })).not.toContain(TOKEN);
    expect(JSON.stringify({ ...sessionStorage })).not.toContain(TOKEN);
    expect(document.body.innerHTML).not.toContain(TOKEN);
  });

  it("creates one SDK instance even when join is clicked twice", async () => {
    backend();
    sdk.state.startImpl = () => new Promise(() => {});
    renderAt("/invoices/inv-1");
    await userEvent.dblClick(await startSession());
    expect(sdk.state.instances).toHaveLength(1);
    expect(call().start).toHaveBeenCalledTimes(1);
  });

  it("does not create duplicate sessions or SDK instances under React StrictMode", async () => {
    const api = backend();
    const router = createMemoryRouter(routes, { initialEntries: ["/invoices/inv-1"] });
    render(<StrictMode><RouterProvider router={router} /></StrictMode>);
    await join();
    expect(api.count("POST /api/voice/sessions")).toBe(1);
    expect(sdk.state.instances).toHaveLength(1);
    expect(call().start).toHaveBeenCalledTimes(1);
    expect(call().end).not.toHaveBeenCalled(); // remount must not hang up
  });

  it.each([
    ["listening", "Listening..."],
    ["thinking", "Processing..."],
    ["speaking", "RecoverAI is speaking..."],
    ["ended", "Session ended."],
  ])("displays the %s status", async (status, label) => {
    backend();
    renderAt("/invoices/inv-1");
    await join();
    await emit("status", status);
    expect(await screen.findByRole("img", { name: `Voice status: ${label}` })).toBeInTheDocument();
  });

  it("falls back neutrally for an unknown SDK status", async () => {
    backend();
    renderAt("/invoices/inv-1");
    await join();
    await emit("status", "teleporting");
    expect(screen.getByRole("img", { name: /Voice status: Connecting/ })).toBeInTheDocument();
  });

  it("only animates for real listening/speaking states", async () => {
    backend();
    const { container } = renderAt("/invoices/inv-1");
    await join();
    await emit("status", "thinking");
    expect(container.querySelector(".voice-ring")).toBeNull();
    await emit("status", "listening");
    expect(container.querySelector(".voice-ring")).not.toBeNull();
    await emit("muted", true);
    expect(container.querySelector(".voice-ring")).toBeNull();
  });

  it("mutes and unmutes through the SDK", async () => {
    backend();
    renderAt("/invoices/inv-1");
    await join();
    await emit("status", "listening");
    await userEvent.click(screen.getByRole("button", { name: "Mute" }));
    expect(call().toggleMute).toHaveBeenCalledTimes(1);
    expect(await screen.findByRole("button", { name: "Unmute" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText("Microphone muted")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Unmute" }));
    expect(await screen.findByRole("button", { name: "Mute" })).toBeInTheDocument();
  });

  it("reports a mute failure", async () => {
    backend();
    renderAt("/invoices/inv-1");
    await join();
    call().toggleMute.mockRejectedValueOnce(new Error("x"));
    await userEvent.click(await screen.findByRole("button", { name: "Mute" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/couldn't change the microphone/i);
  });

  it("ends the session after confirmation, releases listeners, and reloads the persisted state", async () => {
    const api = backend();
    renderAt("/invoices/inv-1");
    await join();
    expect(call().listenerCount()).toBeGreaterThan(0);
    await userEvent.click(await screen.findByRole("button", { name: "End session" }));
    expect(call().end).not.toHaveBeenCalled(); // confirmation first
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "End session" }));
    expect(await screen.findByText("Session summary")).toBeInTheDocument();
    expect(call().end).toHaveBeenCalledTimes(1);
    expect(call().listenerCount()).toBe(0);
    await waitFor(() => expect(api.count(`GET /api/voice/sessions/${SID}`)).toBeGreaterThanOrEqual(2)); // refreshed after end
    expect(screen.getAllByRole("link", { name: "Back to invoice" })[0]).toHaveAttribute("href", "/invoices/inv-1");
  });

  it("shows join failures with the right message and never the token", async () => {
    backend();
    sdk.state.startImpl = async () => { throw new sdk.HeyKoalaError("connect_failed", `failed with ${TOKEN}`); };
    renderAt("/invoices/inv-1");
    await join();
    expect(await screen.findByText("Connection failed")).toBeInTheDocument();
    expect(document.body.textContent).not.toContain(TOKEN);
    expect(screen.queryByRole("button", { name: "Join voice session" })).not.toBeInTheDocument(); // token is single-use
    expect(screen.getByRole("link", { name: /start a new session/i })).toBeInTheDocument();
  });

  it("treats a provider close before the call became active as a failed join, not a normal end", async () => {
    backend();
    sdk.state.startImpl = () => new Promise(() => {}); // never became active
    renderAt("/invoices/inv-1");
    await join();
    await emit("status", "ended");
    expect(await screen.findByText("Session failed")).toBeInTheDocument();
    expect(screen.queryByText("Session summary")).not.toBeInTheDocument();
  });

  it("maps an SDK microphone failure by its underlying cause", async () => {
    backend();
    sdk.state.startImpl = async () => { throw new sdk.HeyKoalaError("microphone_failed", "x", { cause: Object.assign(new Error("d"), { name: "NotAllowedError" }) }); };
    renderAt("/invoices/inv-1");
    await join();
    expect(await screen.findByText("Microphone access is blocked")).toBeInTheDocument();
  });

  it("surfaces an unexpected disconnect error while the session is live", async () => {
    backend();
    renderAt("/invoices/inv-1");
    await join();
    await emit("status", "listening");
    await emit("error", new sdk.HeyKoalaError("connect_failed", "dropped"));
    expect(await screen.findByRole("alert")).toHaveTextContent("Connection failed");
  });

  it("asks before navigating away from a live session, and ends it if the user leaves", async () => {
    backend();
    renderAt("/invoices/inv-1");
    await join();
    await emit("status", "listening");
    const nav = screen.getByRole("navigation", { name: "Primary" });
    await userEvent.click(within(nav).getByRole("link", { name: "Resolution Tasks" }));
    const dialog = await screen.findByRole("dialog", { name: "Voice session in progress" });
    await userEvent.click(within(dialog).getByRole("button", { name: "Stay" }));
    expect(call().end).not.toHaveBeenCalled();
    expect(screen.getByRole("heading", { level: 1, name: "Voice Operations" })).toBeInTheDocument();
    await userEvent.click(within(nav).getByRole("link", { name: "Resolution Tasks" }));
    await userEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "End session and leave" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Resolution Tasks" })).toBeInTheDocument();
    expect(call().end).toHaveBeenCalled();
  });
});

describe("transcript", () => {
  const seg = (id: string, text: string, final: boolean, speaker: "user" | "agent" = "user") => ({ id, text, final, speaker });
  const transcriptPosts = (api: ReturnType<typeof backend>) => api.calls.filter((c) => c.method === "POST" && c.path === `/api/voice/sessions/${SID}/transcript`);

  async function live(extra: Parameters<typeof mockApi>[0] = {}) {
    const api = backend(extra);
    renderAt("/invoices/inv-1");
    await join();
    await emit("status", "listening");
    return api;
  }

  it("shows partial text as live and does not persist it", async () => {
    const api = await live();
    await emit("transcript", seg("s1", "We have not rec", false));
    expect(await screen.findByText("We have not rec")).toBeInTheDocument();
    expect(screen.getByText("Live…")).toBeInTheDocument();
    expect(transcriptPosts(api)).toHaveLength(0);
  });

  it("persists a final entry once with a stable id and marks it saved", async () => {
    const api = await live();
    await emit("transcript", seg("s1", "We have not", false));
    await emit("transcript", seg("s1", "We have not received the goods receipt note.", true));
    await screen.findByText("Saved");
    const posts = transcriptPosts(api);
    expect(posts).toHaveLength(1);
    const body = JSON.parse(String(posts[0]!.init!.body));
    expect(body).toMatchObject({ speaker: "user", text: "We have not received the goods receipt note.", is_final: true });
    expect(body.client_entry_id).toMatch(/^[0-9a-f-]{36}$/);
    expect(screen.getByText("You")).toBeInTheDocument();
    expect(screen.queryByText("Live…")).not.toBeInTheDocument();
  });

  it("does not duplicate entries when the SDK repeats a final segment, but keeps genuinely repeated sentences", async () => {
    const api = await live();
    await emit("transcript", seg("s1", "Yes.", true));
    await emit("transcript", seg("s1", "Yes.", true));
    await emit("transcript", seg("s2", "Yes.", true)); // user said it again
    await waitFor(() => expect(screen.getAllByTestId("transcript-entry")).toHaveLength(2));
    expect(transcriptPosts(api)).toHaveLength(2);
  });

  it("labels the AI speaker and preserves arrival order", async () => {
    await live();
    await emit("transcript", seg("a1", "Hello, this is RecoverAI.", true, "agent"));
    await emit("transcript", seg("u1", "Hi.", true, "user"));
    await emit("transcript", seg("a2", "Can you share the PO?", true, "agent"));
    const entries = await screen.findAllByTestId("transcript-entry");
    expect(entries.map((e) => e.textContent)).toEqual([expect.stringContaining("Hello, this is RecoverAI."), expect.stringContaining("Hi."), expect.stringContaining("Can you share the PO?")]);
    expect(within(entries[0]!).getByText("RecoverAI")).toBeInTheDocument();
  });

  it("shows a failed save with Retry, and retries with the same client_entry_id", async () => {
    let n = 0;
    const api = await live({ [`POST /api/voice/sessions/${SID}/transcript`]: () => (++n === 1 ? apiError(503, "DATABASE_ERROR", "db") : { client_entry_id: "x", speaker: "user", text: "x" }) });
    await emit("transcript", seg("s1", "Payment is approved.", true));
    expect(await screen.findByText("Not saved")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    await screen.findByText("Saved");
    const ids = transcriptPosts(api).map((c) => JSON.parse(String(c.init!.body)).client_entry_id);
    expect(ids).toHaveLength(2);
    expect(ids[0]).toBe(ids[1]);
  });

  it("uses the SDK segment id as client_entry_id when it is already a UUID", async () => {
    const api = await live();
    const id = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee";
    await emit("transcript", seg(id, "Hello", true));
    await screen.findByText("Saved");
    expect(JSON.parse(String(transcriptPosts(api)[0]!.init!.body)).client_entry_id).toBe(id);
  });

  it("handles an empty transcript", async () => {
    await live();
    expect(screen.getByText("Waiting for the conversation to begin.")).toBeInTheDocument();
  });
});

describe("session recovery after reload", () => {
  it("reads the session, invoice and stored transcript from the backend and does not create or rejoin a session", async () => {
    const api = backend({
      [`GET /api/voice/sessions/${SID}`]: () => ({ ...SESSION, status: "ACTIVE" }),
      [`GET /api/voice/sessions/${SID}/transcript`]: () => ({ items: [{ client_entry_id: "c1", speaker: "agent", text: "Welcome back.", created_at: "2026-12-05T08:31:00Z" }], total: 1, limit: 100, offset: 0 }),
    });
    renderAt(`/calls/${SID}`);
    expect(await screen.findByText("This browser isn't connected to the session")).toBeInTheDocument();
    expect(screen.getByText("Welcome back.")).toBeInTheDocument();
    expect(await screen.findByText("INV-1042")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /join voice session/i })).not.toBeInTheDocument();
    expect(api.count("POST /api/voice/sessions")).toBe(0);
    expect(sdk.state.instances).toHaveLength(0);
  });

  it("shows an ended session as ended", async () => {
    backend({ [`GET /api/voice/sessions/${SID}`]: () => ({ ...SESSION, status: "ENDED" }) });
    renderAt(`/calls/${SID}`);
    expect(await screen.findByText("This voice session has finished. The saved transcript is shown here.")).toBeInTheDocument();
  });

  it("shows an error for an unknown session", async () => {
    backend({ "GET /api/voice/sessions/nope": () => apiError(404, "NOT_FOUND", "x") });
    renderAt("/calls/nope");
    expect(await screen.findByText("Voice session not found")).toBeInTheDocument();
  });
});

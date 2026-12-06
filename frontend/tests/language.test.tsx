import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { voiceRegistry } from "../src/features/voice/sessionController";
import { DEFAULT_LANGUAGE, languageLabel, selectableLanguages } from "../src/features/voice/languages";
import type { LanguagesResponse } from "../src/types/language";
import { apiError, makeInvoice, mockApi, renderAt } from "./helpers";

// Minimal fake of the real SDK surface (same shape the F3 tests use).
const sdk = vi.hoisted(() => {
  class HeyKoalaError extends Error { code = "x"; }
  class HeyKoalaCall {
    status = "idle"; isMuted = false;
    start = vi.fn(async () => {}); end = vi.fn(async () => {}); toggleMute = vi.fn(async () => {});
    on() { return () => {}; } off() {}
  }
  return { HeyKoalaCall, HeyKoalaError };
});
vi.mock("@heykoalaai/client", () => ({ HeyKoalaCall: sdk.HeyKoalaCall, HeyKoalaError: sdk.HeyKoalaError }));

const TOKEN = "tok-SECRET-123";
const SID = "11111111-2222-3333-4444-555555555555";
const KN_TEXT = "ನಮ್ಮ ಅಕೌಂಟ್ಸ್ ವಿಭಾಗಕ್ಕೆ ಇನ್ನೂ ಜಿಆರ್ಎನ್ ಸಿಕ್ಕಿಲ್ಲ. ಇನ್‌ವಾಯ್ಸ್ INV-1042";
const HI_TEXT = "हमारे अकाउंट्स विभाग को अभी तक जीआरएन नहीं मिला है।";

const info = (code: string, display: string, native: string, selectable = true) => ({
  language_code: code, display_name: display, native_name: native, enabled: selectable, selectable,
  validation_status: selectable ? "CONFIGURED" : "DISABLED", stt_model: "saaras:v3", tts_model: "bulbul:v3",
});
const LANGS = (hindi = false): LanguagesResponse => ({
  default_language: "en-IN",
  languages: [info("en-IN", "English", "English"), info("kn-IN", "Kannada", "ಕನ್ನಡ"), info("hi-IN", "Hindi", "हिन्दी", hindi)],
});
const session = (over: Record<string, unknown> = {}) => ({
  session_id: SID, invoice_id: "inv-1", provider: "HEYKOALA", room_name: "webcall-x", agent_name: "A",
  participant_identity: "p1", participant_name: "RecoverAI Demo Participant", status: "READY",
  created_at: "2026-12-05T08:30:00Z", language_code: "en-IN", ...over,
});

function backend(extra: Parameters<typeof mockApi>[0] = {}, created = session()) {
  return mockApi({
    "GET /api/invoices/inv-1": () => makeInvoice(),
    "GET /api/invoices/inv-1/timeline": () => ({ items: [], total: 0, limit: 50, offset: 0 }),
    "GET /api/voice/languages": () => LANGS(),
    "POST /api/voice/sessions": () => ({ ...created, token: TOKEN }),
    [`GET /api/voice/sessions/${SID}`]: () => created,
    [`GET /api/voice/sessions/${SID}/transcript`]: () => ({ items: [], total: 0, limit: 100, offset: 0 }),
    ...extra,
  });
}

function mic() {
  const getUserMedia = vi.fn(async () => ({ getTracks: () => [{ stop: vi.fn() }] }));
  Object.defineProperty(navigator, "mediaDevices", { value: { getUserMedia }, configurable: true });
}
const openDialog = async () => {
  await userEvent.click(await screen.findByRole("button", { name: "Start AI Voice Session" }));
  return screen.getByRole("dialog");
};
const selectorOf = (dialog: HTMLElement) => within(dialog).getByRole("combobox", { name: /conversation language/i }) as HTMLSelectElement;
const optionsOf = (sel: HTMLSelectElement) => [...sel.options].map((o) => o.textContent);

beforeEach(() => {
  voiceRegistry.clear();
  localStorage.clear();
  sessionStorage.clear();
  mic();
});

describe("language selector in the voice readiness dialog", () => {
  it("offers exactly the languages the backend reports as selectable", async () => {
    backend();
    renderAt("/invoices/inv-1");
    const sel = selectorOf(await openDialog());
    await waitFor(() => expect(optionsOf(sel)).toEqual(["English", "ಕನ್ನಡ (Kannada)"]));
    expect(sel.value).toBe("en-IN"); // English stays the default
  });

  it("shows Hindi only once the backend enables it", async () => {
    backend({ "GET /api/voice/languages": () => LANGS(true) });
    renderAt("/invoices/inv-1");
    const sel = selectorOf(await openDialog());
    await waitFor(() => expect(optionsOf(sel)).toEqual(["English", "ಕನ್ನಡ (Kannada)", "हिन्दी (Hindi)"]));
  });

  it("does not hardcode availability: a language the backend marks unready is not offered", async () => {
    const langs = LANGS();
    langs.languages[1] = { ...langs.languages[1]!, selectable: false, validation_status: "PROVIDER_MISMATCH" };
    backend({ "GET /api/voice/languages": () => langs });
    renderAt("/invoices/inv-1");
    const sel = selectorOf(await openDialog());
    await waitFor(() => expect(sel.options.length).toBe(1));
    expect(optionsOf(sel)).toEqual(["English"]);
  });

  it("keeps the request backward compatible when English is chosen (no language_code sent)", async () => {
    const api = backend();
    renderAt("/invoices/inv-1");
    const dialog = await openDialog();
    await userEvent.click(within(dialog).getByRole("button", { name: "Start session" }));
    await screen.findByRole("button", { name: "Join voice session" });
    expect(JSON.parse(String(api.last("POST /api/voice/sessions")!.init!.body))).toEqual({ invoice_id: "inv-1", participant_name: "RecoverAI Demo Participant" });
  });

  it("submits Kannada to the backend, and the session page shows the saved language", async () => {
    const api = backend({}, session({ language_code: "kn-IN" }));
    renderAt("/invoices/inv-1");
    const dialog = await openDialog();
    const sel = selectorOf(dialog);
    await waitFor(() => expect(sel.options.length).toBe(2));
    await userEvent.selectOptions(sel, "kn-IN");
    await userEvent.click(within(dialog).getByRole("button", { name: "Start session" }));
    await screen.findByRole("button", { name: "Join voice session" });
    expect(JSON.parse(String(api.last("POST /api/voice/sessions")!.init!.body))).toEqual({
      invoice_id: "inv-1", participant_name: "RecoverAI Demo Participant", language_code: "kn-IN" });
    expect(await screen.findByText(/Language: ಕನ್ನಡ \(Kannada\)/)).toBeInTheDocument(); // persists on the active session page
    expect(document.body.textContent).not.toContain(TOKEN);
  });

  it("submits Hindi when it is enabled and chosen", async () => {
    const api = backend({ "GET /api/voice/languages": () => LANGS(true) }, session({ language_code: "hi-IN" }));
    renderAt("/invoices/inv-1");
    const dialog = await openDialog();
    const sel = selectorOf(dialog);
    await waitFor(() => expect(sel.options.length).toBe(3));
    await userEvent.selectOptions(sel, "hi-IN");
    await userEvent.click(within(dialog).getByRole("button", { name: "Start session" }));
    await screen.findByRole("button", { name: "Join voice session" });
    expect(JSON.parse(String(api.last("POST /api/voice/sessions")!.init!.body)).language_code).toBe("hi-IN");
    expect(await screen.findByText(/Language: हिन्दी \(Hindi\)/)).toBeInTheDocument();
  });

  it("falls back to English only, with a clear note, when the language list cannot be loaded", async () => {
    const api = backend({ "GET /api/voice/languages": () => apiError(500, "INTERNAL_ERROR", "boom") });
    renderAt("/invoices/inv-1");
    const dialog = await openDialog();
    expect(await within(dialog).findByText(/couldn't be loaded, so English will be used/i)).toBeInTheDocument();
    expect(optionsOf(selectorOf(dialog))).toEqual(["English"]);
    await userEvent.click(within(dialog).getByRole("button", { name: "Start session" }));
    await screen.findByRole("button", { name: "Join voice session" });
    expect(api.count("POST /api/voice/sessions")).toBe(1);
  });

  it("does not wait for the language list: starting with the default works immediately", async () => {
    backend({ "GET /api/voice/languages": () => new Promise(() => {}) }); // never resolves
    renderAt("/invoices/inv-1");
    const dialog = await openDialog();
    await userEvent.click(within(dialog).getByRole("button", { name: "Start session" }));
    expect(await screen.findByRole("button", { name: "Join voice session" })).toBeInTheDocument();
  });

  it("explains a language the server refuses, and allows choosing another", async () => {
    backend({ "POST /api/voice/sessions": () => apiError(422, "LANGUAGE_NOT_ENABLED", "Language hi-IN is not enabled on this server") });
    renderAt("/invoices/inv-1");
    const dialog = await openDialog();
    await userEvent.click(within(dialog).getByRole("button", { name: "Start session" }));
    const alert = await within(dialog).findByRole("alert");
    expect(alert).toHaveTextContent("That language isn't available");
    expect(alert).toHaveTextContent(/Choose another language/);
    expect(within(dialog).getByRole("button", { name: /Try again|Start session/ })).toBeEnabled();
  });

  it("locks the selector while a session is being created", async () => {
    let release: (v: unknown) => void = () => {};
    backend({ "POST /api/voice/sessions": () => new Promise((r) => { release = r; }) });
    renderAt("/invoices/inv-1");
    const dialog = await openDialog();
    await userEvent.click(within(dialog).getByRole("button", { name: "Start session" }));
    await waitFor(() => expect(selectorOf(dialog)).toBeDisabled());
    release({ ...session(), token: TOKEN });
  });
});

describe("saved session details", () => {
  const open = async (code: string | null | undefined, text = "") => {
    const created = session();
    if (code === undefined) delete (created as Record<string, unknown>).language_code;
    else (created as Record<string, unknown>).language_code = code;
    backend({
      [`GET /api/voice/sessions/${SID}`]: () => ({ ...created, status: "ENDED" }),
      [`GET /api/voice/sessions/${SID}/transcript`]: () => ({
        items: text ? [{ id: "e1", client_entry_id: "c1", speaker: "user", text, is_final: true, created_at: "2026-12-05T08:31:00Z" }] : [],
        total: text ? 1 : 0, limit: 100, offset: 0 }),
    });
    renderAt(`/calls/${SID}`);
  };

  it.each([["kn-IN", /Language: ಕನ್ನಡ \(Kannada\)/], ["hi-IN", /Language: हिन्दी \(Hindi\)/], ["en-IN", /Language: English/], [null, /Language: English/]])(
    "shows the persisted language %s", async (code, expected) => {
      await open(code as string | null);
      expect(await screen.findByText(expected)).toBeInTheDocument();
    });

  it("shows no language badge when an older backend does not return the field", async () => {
    await open(undefined);
    await screen.findByRole("heading", { name: /Voice Operations/ });
    expect(screen.queryByText(/Language:/)).not.toBeInTheDocument();
  });

  it.each([[KN_TEXT], [HI_TEXT]])("renders the original-language transcript exactly as saved", async (text) => {
    await open("kn-IN", text);
    const node = await screen.findByText((_, el) => el?.textContent === text && el.children.length === 0);
    expect(node.textContent).toBe(text); // no transliteration, translation or escaping
  });
});

describe("language helpers", () => {
  it("offers only English until the backend has answered", () => {
    expect(selectableLanguages(null)).toEqual([{ code: DEFAULT_LANGUAGE, label: "English" }]);
  });
  it("labels languages in their own script", () => {
    expect(languageLabel("kn-IN")).toBe("ಕನ್ನಡ (Kannada)");
    expect(languageLabel("hi-IN")).toBe("हिन्दी (Hindi)");
    expect(languageLabel(null)).toBe("English");
    expect(languageLabel("ta-IN")).toBe("ta-IN"); // unknown codes are shown as-is, never mislabelled
  });
  it("lists only selectable languages, using the backend's names", () => {
    expect(selectableLanguages(LANGS(true)).map((o) => o.code)).toEqual(["en-IN", "kn-IN", "hi-IN"]);
    expect(selectableLanguages(LANGS(false)).map((o) => o.code)).toEqual(["en-IN", "kn-IN"]);
  });
});

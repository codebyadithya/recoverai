import { HeyKoalaCall } from "@heykoalaai/client";
import type { CallStatus, TranscriptSegment } from "@heykoalaai/client";
import { submitTranscriptEntry } from "../../lib/api";
import type { VoiceSession } from "../../types/voice";
import { describeVoiceError } from "./voiceErrors";
import type { VoiceUiError } from "./voiceErrors";

export type PersistState = "live" | "pending" | "saved" | "failed";
export type VoicePhase = "ready" | "starting" | "active" | "ended" | "failed";

export interface TranscriptItem {
  /** SDK segment id: repeated emits with the same id update this item. */
  segmentId: string;
  speaker: "user" | "agent";
  text: string;
  final: boolean;
  /** Assigned once when the entry becomes final; reused for every retry. */
  clientEntryId: string | null;
  persist: PersistState;
}

export interface VoiceSnapshot {
  phase: VoicePhase;
  sdkStatus: CallStatus;
  muted: boolean;
  error: VoiceUiError | null;
  muteError: string | null;
  items: TranscriptItem[];
  /** Raw, unmapped SDK status (shown in development diagnostics only). */
  rawStatus: string;
}

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/**
 * Owns one HeyKoalaCall and the in-memory provider token for one voice session.
 * It lives outside React so StrictMode re-mounts can never create a second SDK
 * instance or a second join. The token is never written to storage, URLs or router state.
 */
export class VoiceSessionController {
  readonly meta: VoiceSession;
  private token: string | null;
  private call: HeyKoalaCall | null = null;
  private offs: Array<() => void> = [];
  private listeners = new Set<() => void>();
  private inflight = new Set<Promise<void>>();
  private viewers = 0;
  private snap: VoiceSnapshot = {
    phase: "ready", sdkStatus: "idle", muted: false, error: null, muteError: null, items: [], rawStatus: "idle",
  };

  constructor(meta: VoiceSession, token: string) {
    this.meta = meta;
    this.token = token;
  }

  // --- external-store API for React ---
  subscribe = (fn: () => void) => {
    this.listeners.add(fn);
    return () => { this.listeners.delete(fn); };
  };
  getSnapshot = () => this.snap;

  private set(patch: Partial<VoiceSnapshot>) {
    this.snap = { ...this.snap, ...patch };
    this.listeners.forEach((l) => l());
  }

  private get phase(): VoicePhase {
    return this.snap.phase;
  }

  get isLive() {
    return this.snap.phase === "starting" || this.snap.phase === "active";
  }

  // --- viewer tracking: end an orphaned live session, but survive StrictMode remounts ---
  attach() { this.viewers += 1; }
  detach() {
    this.viewers -= 1;
    setTimeout(() => {
      if (this.viewers > 0) return;
      if (this.isLive) void this.end();
      else voiceRegistry.remove(this.meta.session_id);
    }, 0);
  }

  /** Idempotent: a second call while starting/active (or after a failure) does nothing. */
  async start(): Promise<void> {
    if (this.snap.phase !== "ready" || !this.token) return;
    const token = this.token;
    this.token = null; // single use; cleared before the network call
    this.set({ phase: "starting", error: null, sdkStatus: "connecting", rawStatus: "connecting" });

    const call = new HeyKoalaCall();
    this.call = call;
    this.offs = [
      call.on("status", (s) => this.onStatus(s)),
      call.on("muted", (m) => this.set({ muted: m, muteError: null })),
      call.on("transcript", (t) => this.onTranscript(t)),
      call.on("error", (e) => {
        if (this.snap.phase === "ended") return;
        this.set({ error: describeVoiceError(e) });
      }),
      call.on("ended", () => this.finish()),
    ];
    try {
      await call.start({ token });
      if (this.phase === "starting") this.set({ phase: "active" });
    } catch (e) {
      if (this.phase === "ended") return;
      this.set({ phase: "failed", error: describeVoiceError(e) });
      await this.teardown();
    }
  }

  private onStatus(s: CallStatus) {
    const known: CallStatus[] = ["idle", "connecting", "listening", "thinking", "speaking", "ended"];
    this.set({ sdkStatus: known.includes(s) ? s : "idle", rawStatus: String(s) });
    if (s === "ended") this.finish();
  }

  private onTranscript(seg: TranscriptSegment) {
    const items = this.snap.items.slice();
    const idx = items.findIndex((i) => i.segmentId === seg.id);
    const existing = idx >= 0 ? items[idx]! : null;
    if (existing?.final) return; // already accepted as final: ignore repeated emits (dedupe by SDK id, never by text)

    if (seg.final && !seg.text.trim()) {
      if (idx >= 0) items.splice(idx, 1);
      this.set({ items });
      return;
    }
    const item: TranscriptItem = {
      segmentId: seg.id,
      speaker: seg.speaker,
      text: seg.text,
      final: seg.final,
      clientEntryId: null,
      persist: "live",
    };
    if (seg.final) {
      // One stable id for this entry's whole lifecycle. Reuse the SDK id when it is already a UUID.
      item.clientEntryId = UUID_RE.test(seg.id) ? seg.id : crypto.randomUUID();
      item.persist = "pending";
    }
    if (idx >= 0) items[idx] = item; else items.push(item);
    this.set({ items });
    if (seg.final) this.persist(item.segmentId);
  }

  private persist(segmentId: string) {
    const item = this.snap.items.find((i) => i.segmentId === segmentId);
    if (!item || !item.clientEntryId) return;
    const payload = { client_entry_id: item.clientEntryId, speaker: item.speaker, text: item.text, is_final: true };
    this.updateItem(segmentId, { persist: "pending" });
    const p: Promise<void> = submitTranscriptEntry(this.meta.session_id, payload)
      .then(() => this.updateItem(segmentId, { persist: "saved" }))
      .catch(() => this.updateItem(segmentId, { persist: "failed" }))
      .finally(() => { this.inflight.delete(p); });
    this.inflight.add(p);
  }

  /** Retry a failed save. Reuses the entry's original client_entry_id. */
  retry(segmentId: string) {
    const item = this.snap.items.find((i) => i.segmentId === segmentId);
    if (item?.persist === "failed") this.persist(segmentId);
  }

  private updateItem(segmentId: string, patch: Partial<TranscriptItem>) {
    this.set({ items: this.snap.items.map((i) => (i.segmentId === segmentId ? { ...i, ...patch } : i)) });
  }

  async toggleMute() {
    if (!this.call || !this.isLive) return;
    try {
      await this.call.toggleMute();
    } catch {
      this.set({ muteError: "Couldn't change the microphone state. Please try again." });
    }
  }

  /** Hang up, release the microphone, drop the token, and wait for in-flight transcript saves. */
  async end(): Promise<void> {
    if (this.snap.phase === "ended") return;
    this.token = null;
    if (this.snap.phase === "ready") { this.finish(); return; }
    await this.teardown();
    this.finish();
    await Promise.allSettled([...this.inflight]);
  }

  private async teardown() {
    this.offs.forEach((off) => off());
    this.offs = [];
    const call = this.call;
    this.call = null;
    try { await call?.end(); } catch { /* end() is documented as safe; ignore */ }
  }

  private finish() {
    if (this.phase === "ended" || this.phase === "failed") return;
    this.token = null;
    this.offs.forEach((off) => off());
    this.offs = [];
    if (this.phase === "starting") {
      // The provider closed the call before it ever became active: that is a failed join, not a normal end.
      this.set({ phase: "failed", error: this.snap.error ?? describeVoiceError(null) });
      return;
    }
    this.set({ phase: "ended", sdkStatus: "ended" });
  }

  get pendingSaves() { return this.inflight.size; }
}

class Registry {
  private map = new Map<string, VoiceSessionController>();
  register(c: VoiceSessionController) { this.map.set(c.meta.session_id, c); }
  get(id: string) { return this.map.get(id) ?? null; }
  remove(id: string) { this.map.delete(id); }
  clear() { this.map.clear(); }
}

/** In-memory hand-off between the invoice page and the session page. Cleared on reload by design. */
export const voiceRegistry = new Registry();

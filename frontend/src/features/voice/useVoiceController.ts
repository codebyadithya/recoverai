import { useEffect, useSyncExternalStore } from "react";
import { VoiceSessionController, voiceRegistry } from "./sessionController";
import type { VoiceSnapshot } from "./sessionController";

const NOOP = () => () => {};
const EMPTY: VoiceSnapshot = { phase: "ended", sdkStatus: "ended", muted: false, error: null, muteError: null, items: [], rawStatus: "none" };

/** Subscribes to the in-memory controller for a session, if this browser tab owns one. */
export function useVoiceController(sessionId: string): { controller: VoiceSessionController | null; snapshot: VoiceSnapshot } {
  const controller = voiceRegistry.get(sessionId);
  const snapshot = useSyncExternalStore(controller ? controller.subscribe : NOOP, controller ? controller.getSnapshot : () => EMPTY);
  useEffect(() => {
    controller?.attach();
    return () => controller?.detach();
  }, [controller]);
  return { controller, snapshot };
}

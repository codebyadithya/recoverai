import type { VoiceSnapshot } from "./sessionController";

export type VoiceViewState = "ready" | "connecting" | "listening" | "thinking" | "speaking" | "muted" | "ended" | "error";

export interface VoiceViewInfo { state: VoiceViewState; label: string; detail: string }

/** Single mapping from SDK status + app state to what the UI shows. Unknown SDK values fall back to neutral. */
export function describeVoiceState(s: Pick<VoiceSnapshot, "phase" | "sdkStatus" | "muted" | "error">): VoiceViewInfo {
  if (s.phase === "failed") return { state: "error", label: "Session failed", detail: "The voice session could not be started. Details are shown below." };
  if (s.phase === "ended") return { state: "ended", label: "Session ended.", detail: "The voice session has finished." };
  if (s.phase === "ready") return { state: "ready", label: "Ready to join", detail: "Select Join voice session when you are ready." };
  if (s.error && s.phase === "active") return { state: "error", label: "Connection problem", detail: "See the message below." };
  switch (s.sdkStatus) {
    case "connecting":
    case "idle":
      return { state: "connecting", label: "Connecting...", detail: "Joining the voice room." };
    case "listening":
      return s.muted
        ? { state: "muted", label: "Microphone muted", detail: "RecoverAI can't hear you until you unmute." }
        : { state: "listening", label: "Listening...", detail: "Speak naturally; RecoverAI is listening." };
    case "thinking":
      return { state: "thinking", label: "Processing...", detail: "RecoverAI is preparing a response." };
    case "speaking":
      return { state: "speaking", label: "RecoverAI is speaking...", detail: s.muted ? "Your microphone is muted." : "You can listen or interrupt." };
    case "ended":
      return { state: "ended", label: "Session ended.", detail: "The voice session has finished." };
    default:
      return { state: "connecting", label: "Working...", detail: "Waiting for the voice service." };
  }
}

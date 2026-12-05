import { Bot, Loader2, MicOff, TriangleAlert } from "lucide-react";
import { cn } from "../../lib/utils";
import type { VoiceViewState } from "./voiceStatus";

const ring: Record<VoiceViewState, string> = {
  ready: "border-line bg-card text-muted",
  connecting: "border-line bg-card text-muted",
  listening: "border-brand/40 bg-brand-soft text-brand",
  thinking: "border-info/40 bg-info-soft text-info",
  speaking: "border-brand bg-brand text-white",
  muted: "border-warning/40 bg-warning-soft text-warning",
  ended: "border-line bg-page text-muted",
  error: "border-danger/30 bg-danger-soft text-danger",
};

/** Animation is driven only by the real state: pulses while listening/speaking, never while muted, ended or errored. */
export function VoiceStatusIndicator({ state, label }: { state: VoiceViewState; label: string }) {
  const Icon = state === "muted" ? MicOff : state === "error" ? TriangleAlert : state === "connecting" ? Loader2 : Bot;
  return (
    <div className="relative flex size-44 items-center justify-center" role="img" aria-label={`Voice status: ${label}`} data-voice-state={state}>
      {(state === "listening" || state === "speaking") && (
        <>
          <span className={cn("voice-ring absolute inset-0 rounded-full", state === "speaking" ? "bg-brand/15" : "bg-brand/10")} aria-hidden="true" />
          <span className={cn("voice-ring voice-ring-delay absolute inset-3 rounded-full", state === "speaking" ? "bg-brand/15" : "bg-brand/10")} aria-hidden="true" />
        </>
      )}
      <div className={cn("relative flex size-28 items-center justify-center rounded-full border-2 shadow-card", ring[state])}>
        {state === "thinking" && <span className="absolute inset-[-6px] animate-spin rounded-full border-2 border-transparent border-t-info" aria-hidden="true" />}
        <Icon className={cn("size-10", state === "connecting" && "animate-spin")} aria-hidden="true" />
      </div>
      {state === "speaking" && (
        <div className="absolute -bottom-1 flex h-6 items-end gap-1" aria-hidden="true">
          {[0, 1, 2, 3, 4].map((i) => <span key={i} className="voice-bar w-1 rounded-full bg-brand" style={{ animationDelay: `${i * 120}ms` }} />)}
        </div>
      )}
    </div>
  );
}

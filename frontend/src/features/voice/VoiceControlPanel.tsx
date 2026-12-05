import { Mic, MicOff, PhoneOff, Play } from "lucide-react";
import { Button } from "../../components/ui/Button";
import type { VoiceSnapshot } from "./sessionController";

interface Props {
  snapshot: VoiceSnapshot;
  onJoin: () => void;
  onToggleMute: () => void;
  onEnd: () => void;
}

/** Only controls that are actually usable in the current phase are rendered. */
export function VoiceControlPanel({ snapshot, onJoin, onToggleMute, onEnd }: Props) {
  const { phase, muted, muteError } = snapshot;
  return (
    <div className="flex flex-col items-center gap-3">
      <div className="flex flex-wrap items-center justify-center gap-3">
        {phase === "ready" && <Button size="lg" icon={<Play className="size-4" aria-hidden="true" />} onClick={onJoin}>Join voice session</Button>}
        {phase === "starting" && <Button size="lg" loading disabled>Connecting…</Button>}
        {phase === "active" && (
          <>
            <Button size="lg" variant="outline" aria-pressed={muted} icon={muted ? <MicOff className="size-4" aria-hidden="true" /> : <Mic className="size-4" aria-hidden="true" />} onClick={onToggleMute}>
              {muted ? "Unmute" : "Mute"}
            </Button>
            <Button size="lg" variant="danger" icon={<PhoneOff className="size-4" aria-hidden="true" />} onClick={onEnd}>End session</Button>
          </>
        )}
        {phase === "starting" && <Button size="lg" variant="outline" onClick={onEnd}>Cancel</Button>}
      </div>
      <p className="text-xs text-muted" aria-live="polite">
        Microphone: {phase === "active" ? (muted ? "muted" : "on") : "off"}
      </p>
      {muteError && <p role="alert" className="text-sm text-danger">{muteError}</p>}
    </div>
  );
}

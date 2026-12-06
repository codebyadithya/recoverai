import { HeyKoalaError } from "@heykoalaai/client";
import { ApiError } from "../../lib/api-error";

export type VoiceErrorKind =
  | "mic_denied"
  | "mic_missing"
  | "mic_busy"
  | "mic_unsupported"
  | "mic_other"
  | "network"
  | "session"
  | "provider"
  | "unknown";

export interface VoiceUiError {
  kind: VoiceErrorKind;
  title: string;
  message: string;
  /** Whether trying the same action again is likely to help. */
  retryable: boolean;
  /** True when we can't tell whether the backend created the session (timeout, dropped connection, unreadable reply). */
  outcomeUnknown?: boolean;
}

const MIC: Record<string, VoiceUiError> = {
  mic_denied: {
    kind: "mic_denied",
    title: "Microphone access is blocked",
    message: "RecoverAI needs your microphone to hold a voice session. Allow microphone access for this site from the lock icon in your browser's address bar (or the site settings), then try again.",
    retryable: true,
  },
  mic_missing: {
    kind: "mic_missing",
    title: "No microphone detected",
    message: "We couldn't find a microphone. Connect one, check that it is enabled in your system settings, and try again.",
    retryable: true,
  },
  mic_busy: {
    kind: "mic_busy",
    title: "Microphone unavailable",
    message: "Your microphone could not be opened. It may be in use by another application. Close other apps that use it and try again.",
    retryable: true,
  },
  mic_unsupported: {
    kind: "mic_unsupported",
    title: "Microphone not supported",
    message: "This browser or connection doesn't allow microphone access. Use a current browser over HTTPS (or localhost).",
    retryable: false,
  },
  mic_other: {
    kind: "mic_other",
    title: "Microphone error",
    message: "The microphone could not be started. Check your device settings and try again.",
    retryable: true,
  },
};

/** Maps a getUserMedia / SDK microphone failure to a user-facing message by DOMException name only. */
export function micErrorFrom(cause: unknown): VoiceUiError {
  const name = cause && typeof cause === "object" && "name" in cause ? String((cause as { name: unknown }).name) : "";
  if (name === "NotAllowedError" || name === "PermissionDeniedError" || name === "SecurityError") return MIC.mic_denied!;
  if (name === "NotFoundError" || name === "DevicesNotFoundError" || name === "OverconstrainedError") return MIC.mic_missing!;
  if (name === "NotReadableError" || name === "TrackStartError" || name === "AbortError") return MIC.mic_busy!;
  return MIC.mic_other!;
}

/** Never includes tokens, provider payloads or stack traces: messages are fixed strings. */
export function describeVoiceError(err: unknown): VoiceUiError {
  if (err instanceof HeyKoalaError) {
    switch (err.code) {
      case "microphone_failed":
        return micErrorFrom(err.cause);
      case "token_failed":
        return { kind: "session", title: "Couldn't join the session", message: "The voice session token was rejected or has expired. Start a new session from the invoice.", retryable: false };
      case "connect_failed":
        return { kind: "network", title: "Connection failed", message: "We couldn't connect to the voice service. Check your network connection and start a new session.", retryable: true };
      case "not_connected":
        return { kind: "provider", title: "Not connected", message: "The voice session is not connected.", retryable: false };
      case "already_started":
        return { kind: "provider", title: "Session already started", message: "This voice session has already been started.", retryable: false };
    }
  }
  if (err instanceof ApiError) return describeApiVoiceError(err);
  return { kind: "unknown", title: "Couldn't join the voice session", message: "The voice service closed the session before it started. Start a new session from the invoice.", retryable: true };
}

/** Backend-authored messages are shown for 4xx (safe by contract); 5xx/network use fixed text. */
export function describeApiVoiceError(err: ApiError): VoiceUiError {
  const ambiguous = err.kind === "network" || err.kind === "timeout" || err.kind === "parse" || err.status === 502 || err.status === 504;
  if (ambiguous) {
    return {
      kind: "network",
      title: "We couldn't confirm the session was created",
      message: "The request may or may not have reached RecoverAI. Trying again is safe: it reuses the same request key, so a duplicate session isn't created if the first one went through.",
      retryable: true,
      outcomeUnknown: true,
    };
  }
  if (err.status === 404) {
    return { kind: "session", title: "Not found", message: err.code === "INVOICE_NOT_FOUND" ? "This invoice no longer exists." : "The voice session or its endpoint was not found. The voice backend may not be available yet.", retryable: false };
  }
  if (err.code === "LANGUAGE_NOT_ENABLED" || err.code === "LANGUAGE_NOT_SUPPORTED") {
    return { kind: "session", title: "That language isn't available", message: "The selected conversation language isn't enabled on the server right now. Choose another language and try again.", retryable: true };
  }
  if (err.status !== null && err.status >= 400 && err.status < 500) {
    return { kind: "session", title: "Voice session not allowed", message: err.detail ?? err.userMessage, retryable: false };
  }
  return { kind: "provider", title: "Couldn't create the voice session", message: "The backend or voice provider returned an error. Please try again shortly.", retryable: true };
}

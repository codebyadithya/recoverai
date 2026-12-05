/**
 * B3 voice-session contract. ASSUMED from the F3 spec: docs/API_CONTRACT.md on
 * origin/feature/backend-foundation has no voice endpoints yet. Reconcile before integration.
 */
export type VoiceSessionStatus = "READY" | "ACTIVE" | "ENDED" | "FAILED" | (string & {});

export interface VoiceSession {
  session_id: string;
  /** Assumed to be returned so a refreshed page can find its invoice. */
  invoice_id?: string | null;
  provider: string;
  room_name: string;
  agent_name?: string | null;
  participant_identity?: string | null;
  participant_name?: string | null;
  status: VoiceSessionStatus;
  created_at: string;
  updated_at?: string | null;
}

/** Only the create response carries the ephemeral provider token. Never persist it. */
export interface VoiceSessionCreated extends VoiceSession {
  token: string;
}

export interface CreateVoiceSessionPayload {
  /** The invoice UUID, never the display number. */
  invoice_id: string;
  participant_name: string;
}

export type TranscriptSpeaker = "user" | "agent";

export interface SubmitTranscriptPayload {
  client_entry_id: string;
  speaker: TranscriptSpeaker;
  text: string;
  is_final: boolean;
}

export interface StoredTranscriptEntry {
  id?: string;
  session_id?: string;
  client_entry_id: string;
  speaker: TranscriptSpeaker | (string & {});
  text: string;
  is_final?: boolean;
  created_at?: string;
}

import type { PaginatedResponse } from "../../types/common";
import type { OutboundCallStatus } from "./outboundStatus";

/**
 * GET /api/outbound/calls and /{id} (B6/B7, docs/API_CONTRACT.md on integration/full-stack).
 * Read-only: the destination is always masked by the server. Only documented fields are modelled.
 * Browser dispatch goes through POST /api/outbound/operator/calls with a per-call OPERATOR token typed by the
 * operator (never the server-side dispatch token, which the browser must never hold).
 */
export interface OutboundCall {
  outbound_call_id: string;
  invoice_id: string;
  voice_session_id: string;
  /** Documented values are in OutboundCallStatus; kept open so an unknown value is shown verbatim, not guessed. */
  state: OutboundCallStatus | (string & {});
  /** e.g. "+91******1234". Never the full number. */
  destination_masked: string;
  /** Always false in B6; never infer "answered" from any state. */
  answered_confirmed: boolean;
  /** null on calls created before B7 (English). */
  language_code?: string | null;
  failure_code: string | null;
  failure_message: string | null;
  dispatched_at: string | null;
  callback_received_at: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
}

export type OutboundCallList = PaginatedResponse<OutboundCall>;

/** GET /api/outbound/readiness: safe facts only (no secrets, no allowlist). */
export interface OutboundReadinessInfo {
  outbound_enabled: boolean;
  provider_settings_complete: boolean;
  caller_id_configured: boolean;
  caller_id: string | null;
  recording_disclosure_enabled: boolean;
  operator_token_configured: boolean;
  ready: boolean;
}

/** POST /api/outbound/operator/calls: the persisted call plus whether this was a replay of the same key. */
export interface OutboundDispatchResult extends OutboundCall {
  room_name?: string | null;
  reused: boolean;
}

export interface OperatorCallPayload {
  invoice_id: string;
  destination_number: string;
  confirm: true;
  language_code: string;
}

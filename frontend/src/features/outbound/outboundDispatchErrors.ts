import { ApiError } from "../../lib/api-error";

export interface DispatchFailure {
  message: string;
  /** A call record may exist and the provider may have been contacted: lock the form, never re-dial from here. */
  recordMayExist: boolean;
  /** Safe to retry with the SAME idempotency key (replays; never dials twice). */
  reconcile: boolean;
  /** The operator token was wrong: keep the form open so it can be re-typed. */
  badToken: boolean;
}

const CODE_TEXT: Record<string, string> = {
  OPERATOR_TOKEN_REQUIRED: "Enter the operator authentication.",
  OPERATOR_TOKEN_INVALID: "The operator authentication was not accepted. No call was placed.",
  OPERATOR_AUTH_NOT_CONFIGURED: "Operator calling isn't configured on the server. No call was placed.",
  OUTBOUND_DISABLED: "Outbound calling is switched off on the server. No call was placed.",
  DESTINATION_NOT_ALLOWED: "This number is not on the server's approved list. No call was placed.",
  OUTBOUND_CONFIG_MISSING: "Outbound calling isn't fully configured on the server. No call was placed.",
  INVOICE_NOT_ELIGIBLE_FOR_VOICE: "This invoice is not eligible for a call. No call was placed.",
  OUTBOUND_CALL_IN_PROGRESS: "A call to this number is already in progress. No new call was placed.",
  OUTBOUND_IDEMPOTENCY_CONFLICT: "This request conflicts with an earlier one. Close the dialog and start again.",
  LANGUAGE_NOT_ENABLED: "That language isn't available. No call was placed.",
};
const UNKNOWN_OUTCOME = new Set(["HEYKOALA_TIMEOUT", "HEYKOALA_UNAVAILABLE", "HEYKOALA_INVALID_RESPONSE"]);

export function classifyDispatchError(err: unknown): DispatchFailure {
  if (!(err instanceof ApiError)) return { message: "Something went wrong. The outcome is unknown.", recordMayExist: false, reconcile: true, badToken: false };
  if (err.kind === "network" || err.kind === "timeout" || err.kind === "parse" || err.kind === "aborted") {
    return { message: "No confirmed answer from the server. The call may or may not have been placed. Check the call history before trying again; pressing Place Phone Call again will not dial twice.", recordMayExist: false, reconcile: true, badToken: false };
  }
  const code = err.code ?? "";
  if (code.startsWith("HEYKOALA_") || code === "OUTBOUND_CALL_FAILED") {
    const unknown = UNKNOWN_OUTCOME.has(code);
    return {
      message: unknown ? "The telephone provider did not give a clear answer. The call may still ring. Do not place another call; check the call history." : "The telephone provider did not accept the call. A failed record was saved.",
      recordMayExist: true, reconcile: false, badToken: false,
    };
  }
  const status = err.status ?? 0;
  return { message: CODE_TEXT[code] ?? (status >= 500 ? "The server hit an error. The outcome is unknown; check the call history." : "The call could not be placed."), recordMayExist: false, reconcile: status >= 500, badToken: code.startsWith("OPERATOR_TOKEN") };
}

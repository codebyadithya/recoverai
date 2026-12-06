import type { BadgeVariant } from "../../components/ui/Badge";

/** Call states documented for the outbound workflow. Do not add states the backend does not report. */
export const OUTBOUND_CALL_STATUSES = ["CREATED", "DISPATCHING", "ACCEPTED", "ROOM_ACTIVE", "COMPLETED", "FAILED", "OUTCOME_UNKNOWN", "EXPIRED"] as const;
export type OutboundCallStatus = (typeof OUTBOUND_CALL_STATUSES)[number];

interface StatusMeta { label: string; variant: BadgeVariant; note: string }

/**
 * Wording is deliberately conservative: ACCEPTED and ROOM_ACTIVE never imply that the customer answered.
 * Answer confirmation would need an explicit backend fact, which this UI does not assume.
 */
export const OUTBOUND_STATUS_META: Record<OutboundCallStatus, StatusMeta> = {
  CREATED: { label: "Request recorded", variant: "default", note: "The call request is saved. It has not been sent to the telephone provider yet." },
  DISPATCHING: { label: "Sending to provider", variant: "info", note: "The request is being sent to the telephone provider." },
  ACCEPTED: { label: "Provider accepted", variant: "info", note: "The provider accepted the request. This does not confirm that the customer answered." },
  ROOM_ACTIVE: { label: "Call activity detected", variant: "info", note: "Activity was detected on the call. This does not confirm that the customer answered." },
  COMPLETED: { label: "Call completed", variant: "success", note: "The backend marked this call as finished." },
  FAILED: { label: "Call failed", variant: "danger", note: "The call did not go through. Review the call record before trying again." },
  OUTCOME_UNKNOWN: { label: "Outcome unknown", variant: "warning", note: "The outcome could not be confirmed. Do not place another call until this attempt has been resolved." },
  EXPIRED: { label: "Record expired", variant: "default", note: "This call record expired before a result was reported." },
};

export function isOutboundStatus(value: string): value is OutboundCallStatus {
  return (OUTBOUND_CALL_STATUSES as readonly string[]).includes(value);
}

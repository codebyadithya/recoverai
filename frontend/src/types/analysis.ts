import type { BlockerType } from "./common";
import type { PaymentStatus } from "./invoice";

/**
 * B4 analysis contract. ASSUMED from the F4 spec: docs/API_CONTRACT.md on
 * origin/feature/backend-foundation has no analysis endpoints yet. Reconcile before integration.
 * Enum-like fields accept unknown strings so a backend addition never crashes the UI.
 */
export type AnalysisStatus = "PENDING" | "PROCESSING" | "COMPLETED" | "FAILED" | (string & {});
export type DetectedBlocker = BlockerType | "UNDETERMINED" | (string & {});
export type ConversationOutcome =
  | "PROMISE_TO_PAY" | "CLAIMED_ALREADY_PAID" | "MISSING_DOCUMENT" | "INVOICE_DISPUTE" | "APPROVAL_PENDING"
  | "WRONG_CONTACT" | "DISCOUNT_REQUEST" | "REQUESTED_HUMAN" | "NO_COMMITMENT" | "OTHER" | "UNCLEAR" | (string & {});
export type CustomerReportedPaymentStatus = "CUSTOMER_CLAIMS_PAID" | "PROMISE_TO_PAY" | "NOT_PAID" | "NOT_STATED" | "UNCLEAR" | (string & {});
export type RecommendedActionType =
  | "VERIFY_AND_SEND_DOCUMENT" | "REVIEW_INVOICE_DISCREPANCY" | "VERIFY_DELIVERY_RECORD" | "CHECK_PAYMENT_LEDGER"
  | "CHECK_APPROVAL_STATUS" | "SCHEDULE_FOLLOW_UP" | "CONTACT_CORRECT_PERSON" | "ESCALATE_TO_FINANCE"
  | "MANUAL_REVIEW" | "NO_ACTION_RECOMMENDED" | (string & {});

export interface AnalysisEvidenceItem {
  transcript_entry_id: string;
  speaker: string;
  exact_quote: string;
}

export interface VoiceAnalysisResult {
  detected_blocker: DetectedBlocker;
  conversation_outcome?: ConversationOutcome | null;
  recorded_invoice_payment_status?: PaymentStatus | (string & {}) | null;
  customer_reported_payment_status?: CustomerReportedPaymentStatus | null;
  customer_explanation_summary?: string | null;
  evidence?: AnalysisEvidenceItem[] | null;
  recommended_action_type?: RecommendedActionType | null;
  recommended_action?: string | null;
  promised_payment_date?: string | null;
  /** Model self-assessed confidence, 0..1. Not a calibrated probability. */
  confidence_score?: number | null;
  model_human_review_required?: boolean | null;
  human_review_required?: boolean | null;
  human_review_reason?: string | null;
  missing_information?: string[] | null;
}

export interface VoiceAnalysis {
  analysis_id: string;
  voice_session_id: string;
  invoice_id: string;
  status: AnalysisStatus;
  provider_gateway?: string | null;
  model?: string | null;
  prompt_version?: string | null;
  /** Present when status is COMPLETED. */
  result?: VoiceAnalysisResult | null;
  usage?: { input_tokens?: number; output_tokens?: number; total_tokens?: number } | null;
  created_at?: string | null;
  completed_at?: string | null;
}

/**
 * B5 review workflow: NO backend contract exists yet. These types describe only what the
 * review panel needs to render a decision supplied by a future, documented endpoint.
 */
export type ReviewDecision = "APPROVE" | "REJECT" | "REQUEST_MANUAL_REVIEW";
export type HumanReviewStatus = "AWAITING_REVIEW" | "APPROVED" | "REJECTED" | "MANUAL_REVIEW_REQUIRED" | (string & {});

export interface ReviewOutcome {
  status: HumanReviewStatus;
  message?: string | null;
  task_id?: string | null;
}

/** Structural check on a backend response; anything else is treated as an unreadable response. */
export function isVoiceAnalysis(v: unknown): v is VoiceAnalysis {
  if (!v || typeof v !== "object") return false;
  const a = v as Record<string, unknown>;
  if (typeof a.analysis_id !== "string" || typeof a.voice_session_id !== "string" || typeof a.invoice_id !== "string" || typeof a.status !== "string") return false;
  if (a.status === "COMPLETED") {
    const r = a.result;
    if (!r || typeof r !== "object" || typeof (r as Record<string, unknown>).detected_blocker !== "string") return false;
  }
  return true;
}

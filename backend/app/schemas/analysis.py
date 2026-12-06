"""Structured invoice-analysis schemas.

`ModelAnalysisResult` is exactly what the LLM must return (extra fields forbidden).
`AnalysisResult` is what RecoverAI stores/returns: the model output plus backend-computed
review fields. `confidence_score` is the model's self-assessment, NOT a calibrated probability.
"""
import copy
from datetime import date, datetime
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import PaymentStatus

MAX_SUMMARY = 600
MAX_ACTION = 600
MAX_REASON = 400
MAX_QUOTE = 500
MAX_EVIDENCE = 5
MAX_MISSING = 8
MAX_MISSING_ITEM = 300


class DetectedBlocker(str, Enum):
    MISSING_PO = "MISSING_PO"
    MISSING_GRN = "MISSING_GRN"
    INVOICE_MISMATCH = "INVOICE_MISMATCH"
    QUANTITY_DISPUTE = "QUANTITY_DISPUTE"
    APPROVAL_PENDING = "APPROVAL_PENDING"
    PROMISE_TO_PAY = "PROMISE_TO_PAY"
    CLAIMED_ALREADY_PAID = "CLAIMED_ALREADY_PAID"
    WRONG_CONTACT = "WRONG_CONTACT"
    NO_COMMITMENT = "NO_COMMITMENT"
    OTHER = "OTHER"
    UNDETERMINED = "UNDETERMINED"  # analysis-only; never written to invoices.blocker_type


class ConversationOutcome(str, Enum):
    PROMISE_TO_PAY = "PROMISE_TO_PAY"
    CLAIMED_ALREADY_PAID = "CLAIMED_ALREADY_PAID"
    MISSING_DOCUMENT = "MISSING_DOCUMENT"
    INVOICE_DISPUTE = "INVOICE_DISPUTE"
    APPROVAL_PENDING = "APPROVAL_PENDING"
    WRONG_CONTACT = "WRONG_CONTACT"
    DISCOUNT_REQUEST = "DISCOUNT_REQUEST"
    REQUESTED_HUMAN = "REQUESTED_HUMAN"
    NO_COMMITMENT = "NO_COMMITMENT"
    OTHER = "OTHER"
    UNCLEAR = "UNCLEAR"


class CustomerReportedPaymentStatus(str, Enum):
    """What the CUSTOMER said. Not the authoritative invoice payment status."""

    CUSTOMER_CLAIMS_PAID = "CUSTOMER_CLAIMS_PAID"
    PROMISE_TO_PAY = "PROMISE_TO_PAY"
    NOT_PAID = "NOT_PAID"
    NOT_STATED = "NOT_STATED"
    UNCLEAR = "UNCLEAR"


class RecommendedActionType(str, Enum):
    """Explanatory only. Never executed automatically."""

    VERIFY_AND_SEND_DOCUMENT = "VERIFY_AND_SEND_DOCUMENT"
    REVIEW_INVOICE_DISCREPANCY = "REVIEW_INVOICE_DISCREPANCY"
    VERIFY_DELIVERY_RECORD = "VERIFY_DELIVERY_RECORD"
    CHECK_PAYMENT_LEDGER = "CHECK_PAYMENT_LEDGER"
    CHECK_APPROVAL_STATUS = "CHECK_APPROVAL_STATUS"
    SCHEDULE_FOLLOW_UP = "SCHEDULE_FOLLOW_UP"
    CONTACT_CORRECT_PERSON = "CONTACT_CORRECT_PERSON"
    ESCALATE_TO_FINANCE = "ESCALATE_TO_FINANCE"
    MANUAL_REVIEW = "MANUAL_REVIEW"
    NO_ACTION_RECOMMENDED = "NO_ACTION_RECOMMENDED"


class EvidenceItem(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    transcript_entry_id: str = Field(min_length=1, max_length=64)
    speaker: str = Field(min_length=1, max_length=50)
    exact_quote: str = Field(min_length=1, max_length=MAX_QUOTE)


class ModelAnalysisResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    detected_blocker: DetectedBlocker
    conversation_outcome: ConversationOutcome
    customer_reported_payment_status: CustomerReportedPaymentStatus
    customer_explanation_summary: str = Field(min_length=1, max_length=MAX_SUMMARY)
    evidence: list[EvidenceItem] = Field(max_length=MAX_EVIDENCE)
    recommended_action_type: RecommendedActionType
    recommended_action: str = Field(min_length=1, max_length=MAX_ACTION)
    promised_payment_date: date | None
    confidence_score: float = Field(ge=0, le=1, allow_inf_nan=False)
    human_review_required: bool
    human_review_reason: str | None = Field(max_length=MAX_REASON)
    missing_information: list[str] = Field(max_length=MAX_MISSING)


class AnalysisResult(BaseModel):
    """Stored + returned result. Model fields plus backend-computed review fields."""

    model_config = ConfigDict(extra="forbid")

    detected_blocker: DetectedBlocker
    conversation_outcome: ConversationOutcome
    customer_reported_payment_status: CustomerReportedPaymentStatus
    customer_explanation_summary: str
    evidence: list[EvidenceItem]
    recommended_action_type: RecommendedActionType
    recommended_action: str
    promised_payment_date: date | None
    confidence_score: float
    model_human_review_required: bool
    human_review_required: bool  # FINAL value, computed by backend rules
    human_review_reason: str | None
    human_review_triggers: list[str]
    missing_information: list[str]
    validation_notes: list[str]


class AnalysisResultView(AnalysisResult):
    """API view: adds the CURRENT recorded invoice payment status, read live from the database."""

    recorded_invoice_payment_status: PaymentStatus


class AnalysisUsage(BaseModel):
    input_tokens: int | None
    output_tokens: int | None
    total_tokens: int | None
    latency_ms: int | None


class AnalysisError(BaseModel):
    code: str
    message: str


class AnalysisResponse(BaseModel):
    analysis_id: str
    voice_session_id: str
    invoice_id: str
    status: Literal["PROCESSING", "COMPLETED", "FAILED"]
    reused: bool
    provider_gateway: str
    requested_model: str
    model: str | None  # model reported by the provider, if any
    provider_response_id: str | None
    prompt_version: str
    schema_version: str
    result: AnalysisResultView | None
    usage: AnalysisUsage
    error: AnalysisError | None
    created_at: datetime
    completed_at: datetime | None


# ---------------------------------------------------------------------------
# JSON Schema for the provider's structured-output mode (strict-compatible subset)
# ---------------------------------------------------------------------------
_DROP = {"title", "default", "minLength", "maxLength", "minimum", "maximum", "minItems", "maxItems",
         "pattern", "format", "examples", "description"}


def _simplify(node: Any, defs: dict) -> Any:
    if isinstance(node, list):
        return [_simplify(n, defs) for n in node]
    if not isinstance(node, dict):
        return node
    if "$ref" in node:
        return _simplify(copy.deepcopy(defs[node["$ref"].split("/")[-1]]), defs)
    out = {k: _simplify(v, defs) for k, v in node.items() if k not in _DROP and k != "$defs"}
    if out.get("type") == "object" and "properties" in out:
        out["additionalProperties"] = False
        out["required"] = list(out["properties"])  # strict mode: every property required
    return out


def analysis_json_schema() -> dict:
    """Strict JSON Schema derived from ModelAnalysisResult (single source of truth).

    Length/range limits are dropped here (many providers reject them in strict mode) and are
    enforced locally by Pydantic instead.
    """
    raw = ModelAnalysisResult.model_json_schema()
    return _simplify(raw, raw.get("$defs", {}))

"""Builds the model messages for invoice analysis (prompt file + trusted enum lists)."""
import json
import re
from pathlib import Path

from app.schemas.analysis import (
    ConversationOutcome,
    CustomerReportedPaymentStatus,
    DetectedBlocker,
    RecommendedActionType,
)

PROMPT_PATH = Path(__file__).resolve().parents[1] / "prompts" / "invoice_analysis.md"
_PLACEHOLDER = re.compile(r"\{\{(\w+)\}\}")


def _values(enum_cls) -> str:
    return ", ".join(e.value for e in enum_cls)


def system_prompt() -> str:
    """System instructions only. Contains NO transcript or customer data."""
    values = {
        "DETECTED_BLOCKER": _values(DetectedBlocker),
        "CONVERSATION_OUTCOME": _values(ConversationOutcome),
        "CUSTOMER_REPORTED_PAYMENT_STATUS": _values(CustomerReportedPaymentStatus),
        "RECOMMENDED_ACTION_TYPE": _values(RecommendedActionType),
    }
    text = PROMPT_PATH.read_text(encoding="utf-8")
    return _PLACEHOLDER.sub(lambda m: values.get(m.group(1), m.group(0)), text)


def user_message(invoice_context: dict, conversation: dict) -> str:
    """Untrusted data is JSON-encoded (so quotes/newlines are escaped) inside delimiters."""
    body = json.dumps({"invoice": invoice_context, "conversation": conversation}, ensure_ascii=False)
    return f"<analysis_input>\n{body}\n</analysis_input>"

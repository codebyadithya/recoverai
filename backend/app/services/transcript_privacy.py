"""Conservative PII minimisation for the inference copy of a transcript.

Rules are deliberately targeted (not "replace every number"): invoice numbers, amounts,
dates, quantities and PO/GRN references must survive. This reduces, but does NOT eliminate,
personal-data exposure and is not a regulatory-compliance guarantee. The persisted transcript
is never modified; only a sanitised copy is sent to the model.
"""
import hashlib
import json
import re
import unicodedata

# Each rule: (name, compiled regex, replacement). Order matters: most specific first.
_RULES: list[tuple[str, re.Pattern, object]] = []


def _rule(name: str, pattern: str, repl, flags: int = re.IGNORECASE):
    _RULES.append((name, re.compile(pattern, flags), repl))


def _luhn_ok(digits: str) -> bool:
    total, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d = d * 2 - 9 if d * 2 > 9 else d * 2
        total += d
        alt = not alt
    return total % 10 == 0


def _card_repl(m: re.Match) -> str:
    digits = re.sub(r"\D", "", m.group(0))
    return "[REDACTED_CARD]" if 13 <= len(digits) <= 19 and _luhn_ok(digits) else m.group(0)


# credentials / OTP: redact only the value, keep the surrounding sentence
_rule("otp", r"(\b(?:otp|one[- ]time (?:password|code|pin)|verification code)\b[^0-9\n]{0,25})(\d{4,8})\b",
      lambda m: m.group(1) + "[REDACTED_OTP]")
_rule("credential", r"(\b(?:password|passcode|passwd|pin|cvv|cvc)\b\s*(?:is|was|:|=)?\s*)(?!\[REDACTED)([^\s,.;]{3,})",
      lambda m: m.group(1) + "[REDACTED_CREDENTIAL]")
_rule("email", r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}", "[REDACTED_EMAIL]")
_rule("card", r"(?<![\w.])(?:\d[ -]?){12,18}\d(?![\w])", _card_repl)
_rule("bank_account",
      r"(\b(?:account|a/c|acct|ac)\b\s*(?:number|no\.?|num|#)?\s*(?:is|:|=)?\s*)(\d[\d -]{6,22}\d)",
      lambda m: m.group(1) + "[REDACTED_ACCOUNT]")
_rule("pan", r"(?<![A-Za-z0-9])[A-Z]{5}\d{4}[A-Z](?![A-Za-z0-9])", "[REDACTED_PAN]")
_rule("aadhaar", r"(?<![\w.])\d{4}[ -]\d{4}[ -]\d{4}(?![\w])|(?<![\w.])\d{12}(?![\w])", "[REDACTED_AADHAAR]")
_rule("phone", r"(?<![\w.,])(?:\+\d{1,3}[ -]?)?(?:\(?0?\)?[ -]?)?[6-9]\d{4}[ -]?\d{5}(?![\w])|"
               r"(?<![\w.,])\+\d{1,3}[ -]?\d[\d -]{7,12}\d(?![\w])", "[REDACTED_PHONE]")


def _indic_phone_repl(m: re.Match) -> str:
    """Ten digits written in a non-ASCII script (e.g. Devanagari/Kannada digits) that form a mobile number."""
    raw = m.group(0)
    digits = [unicodedata.digit(ch) for ch in raw if ch.isdigit()]
    if len(digits) == 10 and digits[0] in (6, 7, 8, 9) and any(not ch.isascii() for ch in raw if ch.isdigit()):
        return "[REDACTED_PHONE]"
    return raw


_rule("phone_indic_digits", r"(?<![\w.,])(?:\d[ -]?){9}\d(?![\w])", _indic_phone_repl)


def sanitise_text(text: str) -> tuple[str, dict[str, int]]:
    counts: dict[str, int] = {}
    for name, pattern, repl in _RULES:
        def wrapped(m, repl=repl):
            out = repl(m) if callable(repl) else repl
            return out
        new, n = pattern.subn(wrapped, text)
        if new != text:
            counts[name] = counts.get(name, 0) + sum(1 for _ in pattern.finditer(text))
        text = new
    return text, counts


def sanitise_entries(entries: list[dict]) -> tuple[list[dict], dict[str, int]]:
    """entries: [{'transcript_entry_id','speaker','text'}] -> sanitised copies + redaction counts."""
    out, totals = [], {}
    for e in entries:
        clean, counts = sanitise_text(e["text"])
        out.append({**e, "text": clean})
        for k, v in counts.items():
            totals[k] = totals.get(k, 0) + v
    return out, totals


def transcript_fingerprint(entries: list[dict]) -> str:
    """Deterministic SHA-256 of the exact sanitised transcript sent for inference."""
    canonical = json.dumps(
        [[e["transcript_entry_id"], e["speaker"], e["text"]] for e in entries],
        ensure_ascii=False, separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# Transcript text that tries to steer the model. Used only to FLAG for human review.
_INJECTION = re.compile(
    r"ignore (?:all |any |your |the |previous |prior |above )+(?:instructions|rules|prompt)|"
    r"disregard (?:all |your |the |previous )+(?:instructions|rules)|"
    r"system prompt|you are now|new instructions|act as (?:a|an|the)\b|"
    r"reveal (?:your|the) (?:prompt|instructions)|override (?:your|the) (?:rules|instructions)",
    re.IGNORECASE,
)


def looks_like_prompt_injection(entries: list[dict]) -> bool:
    return any(_INJECTION.search(e["text"]) for e in entries)

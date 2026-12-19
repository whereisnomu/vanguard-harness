"""Pure review decisions for handwriting candidates. No files are modified."""

from .layout import LOWER, UPPER, DIGITS, MATH_LETTERS, SYMBOLS, EXTENDED_MATH

_ALLOWED = set(LOWER + UPPER + DIGITS + MATH_LETTERS + "".join(SYMBOLS) + "".join(EXTENDED_MATH))
_REASONS = ("unreadable", "clipped", "wrong_label", "duplicate", "other")


def valid_label(value):
    return (
        isinstance(value, str)
        and 1 <= len(value) <= 16
        and all(c in _ALLOWED for c in value)
        and (len(value) == 1 or all(c.isalpha() for c in value))
    )


def apply_review(candidates, decisions):
    """Apply explicit decisions by ID. Unreviewed samples never enter the bank.

    Candidate records need id/text and may include other evidence fields. Decision
    values contain action and optionally a corrected text or a rejection reason.
    """
    if not isinstance(candidates, list) or not isinstance(decisions, dict):
        raise ValueError("Expected candidate list and decision mapping")
    by_id = {}
    for candidate in candidates:
        if not isinstance(candidate, dict) or not isinstance(candidate.get("id"), str):
            raise ValueError("Candidate needs an ID")
        key = candidate["id"]
        if not key or len(key) > 80 or not all(c.isascii() and (c.isalnum() or c in "-_") for c in key):
            raise ValueError("Invalid candidate ID")
        if key in by_id or not valid_label(candidate.get("text")):
            raise ValueError("Duplicate ID or invalid candidate label")
        by_id[key] = candidate
    if decisions.keys() - by_id.keys():
        raise ValueError("Decision refers to an unknown candidate")
    accepted, rejected, pending = [], [], []
    for key, candidate in by_id.items():
        decision = decisions.get(key)
        if decision is None:
            pending.append(key)
            continue
        if not isinstance(decision, dict) or decision.keys() - {"action", "text", "reason"}:
            raise ValueError("Invalid review decision")
        action = decision.get("action")
        if action == "accept":
            if "unlabeled" in candidate.get("flags", []) and "text" not in decision:
                raise ValueError("Unlabeled samples require an explicit label")
            text = decision.get("text", candidate["text"])
            if not valid_label(text) or "reason" in decision:
                raise ValueError("Invalid accepted label")
            accepted.append({**candidate, "text": text, "original_text": candidate["text"]})
        elif action == "reject":
            if "text" in decision or decision.get("reason", "other") not in _REASONS:
                raise ValueError("Invalid rejection")
            rejected.append({"id": key, "reason": decision.get("reason", "other")})
        else:
            raise ValueError("Decision action must be accept or reject")
    return {"accepted": accepted, "rejected": rejected, "pending": pending}

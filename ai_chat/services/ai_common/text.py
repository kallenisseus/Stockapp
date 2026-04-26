"""Shared text helpers for AI services."""

MAX_HISTORY_MESSAGES = 10
MAX_MESSAGE_CHARS = 1200


def clean_text(value, *, max_chars=None, fallback=""):
    """Return a stripped string with optional truncation."""
    text = str(value or "").strip() or fallback
    if max_chars and len(text) > max_chars:
        return text[: max_chars - 3].rstrip() + "..."
    return text


def list_value(value):
    """Return value if it is a list, otherwise an empty list."""
    return value if isinstance(value, list) else []


def sanitize_chat_history(history):
    """Keep only recent user/assistant messages safe to resend to the LLM."""
    rows = history if isinstance(history, list) else []
    cleaned = []
    for row in rows[-MAX_HISTORY_MESSAGES:]:
        if not isinstance(row, dict):
            continue
        role = str(row.get("role") or "").strip().lower()
        if role not in {"user", "assistant"}:
            continue
        content = clean_text(row.get("content"), max_chars=MAX_MESSAGE_CHARS)
        if content:
            cleaned.append({"role": role, "content": content})
    return cleaned


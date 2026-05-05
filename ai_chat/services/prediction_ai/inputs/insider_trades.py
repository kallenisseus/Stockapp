"""Prediction input: insider trading signals."""

MAX_INSIDER_TRADES = 3


def _as_text(value, *, max_chars=None):
    text = str(value or "").strip()
    if max_chars and len(text) > max_chars:
        return text[: max_chars - 3].rstrip() + "..."
    return text


def _infer_insider_type(title):
    text = str(title or "").lower()
    if any(token in text for token in ["buy", "purchase", "acquisition", "acquires"]):
        return "buy"
    if any(token in text for token in ["sell", "sale", "disposal", "sells"]):
        return "sell"
    return "unknown"


def shape_insider_trades(stock):
    """Return compact insider-trade rows for the prediction LLM."""
    intelligence = stock.get("recent_intelligence", {}) if isinstance(stock, dict) else {}
    rows = intelligence.get("insider", []) if isinstance(intelligence, dict) else []
    out = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        out.append(
            {
                "date": row.get("date"),
                "type": _infer_insider_type(row.get("title")),
                "role": _as_text(row.get("title"), max_chars=180),
                "summary": _as_text(row.get("summary"), max_chars=220),
                "why_it_matters": _as_text(row.get("why_it_matters"), max_chars=240),
                "value": "",
                "price_on_date": row.get("price_on_date"),
            }
        )
        if len(out) >= MAX_INSIDER_TRADES:
            break
    return out


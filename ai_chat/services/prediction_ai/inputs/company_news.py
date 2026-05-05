"""Prediction input: company news and material company events."""

MAX_COMPANY_EVENTS = 4


def _as_list(value):
    return value if isinstance(value, list) else []


def _as_text(value, *, max_chars=None):
    text = str(value or "").strip()
    if max_chars and len(text) > max_chars:
        return text[: max_chars - 3].rstrip() + "..."
    return text


def _date_key(value):
    return str(value or "")


def _event_relevance_rank(row):
    relevance = str(row.get("horizon_relevance_5_20d") or "").lower()
    return {"high": 3, "medium": 2, "low": 1}.get(relevance, 0)


def shape_event(row, *, include_price=True):
    """Shape one event for the prediction LLM."""
    if not isinstance(row, dict):
        return None
    shaped = {
        "date": row.get("date"),
        "title": _as_text(row.get("title"), max_chars=180),
        "summary": _as_text(row.get("summary"), max_chars=240),
        "why_it_matters": _as_text(row.get("why_it_matters"), max_chars=260),
        "direction": row.get("direction") or "uncertain",
    }
    if include_price:
        shaped["price_on_date"] = row.get("price_on_date")
        shaped["price_reaction_1d"] = row.get("price_reaction_1d")
    return shaped if shaped["title"] or shaped["why_it_matters"] else None


def top_company_events(rows, *, limit=MAX_COMPANY_EVENTS):
    """Return newest/relevant company events for the stock packet."""
    events = [row for row in _as_list(rows) if isinstance(row, dict)]
    events.sort(key=lambda row: (_date_key(row.get("date")), _event_relevance_rank(row)), reverse=True)
    out = []
    for row in events:
        shaped = shape_event(row)
        if shaped:
            out.append(shaped)
        if len(out) >= limit:
            break
    return out


def latest_intelligence_row(stock, category):
    """Return the newest stored intelligence row from the watchlist snapshot."""
    intelligence = stock.get("recent_intelligence", {}) if isinstance(stock, dict) else {}
    rows = intelligence.get(category, []) if isinstance(intelligence, dict) else []
    rows = [row for row in rows if isinstance(row, dict)]
    if not rows:
        return None
    rows.sort(key=lambda row: _date_key(row.get("date")), reverse=True)
    return rows[0]


def shape_latest_news(stock):
    """Return the latest raw company-news marker used for freshness visibility."""
    row = latest_intelligence_row(stock, "news")
    if not row:
        return {"date": None, "summary": "", "key_numbers": ""}
    return {
        "date": row.get("date"),
        "summary": _as_text(row.get("summary") or row.get("title"), max_chars=260),
        "key_numbers": "",
    }


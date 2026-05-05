"""Render compact prediction payloads for the frontend."""

from decimal import ROUND_DOWN, Decimal

SIMULATION_DISCLAIMER = "This is ai generated, do your own research."
PREDICTION_FAILED_MESSAGE = "Failed to generate prediction. Please try again after the data refresh completes."


def _safe_text(value, fallback="", max_chars=None):
    text = str(value or "").strip() or fallback
    if max_chars is not None and max_chars > 0 and len(text) > max_chars:
        return text[: max_chars - 3].rstrip() + "..."
    return text


def _as_list(value):
    return value if isinstance(value, list) else []


def _normalize_text_list(items, *, max_items=6, max_chars=180):
    rows = []
    seen = set()
    for item in _as_list(items):
        text = _safe_text(item, max_chars=max_chars)
        if not text:
            continue
        key = text.lower()
        if key in seen:
            continue
        seen.add(key)
        rows.append(text)
        if len(rows) >= max_items:
            break
    return rows


def _normalize_key_factors(items, fallback=None):
    """Backward-compatible alias for older tests/imports."""
    factors = _normalize_text_list(items, max_items=6, max_chars=180)
    if factors:
        return factors
    return _normalize_text_list(fallback, max_items=6, max_chars=180)


def _normalize_actions(actions):
    rows = actions if isinstance(actions, list) else []
    normalized = []
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        ticker = _safe_text(row.get("ticker"), fallback="", max_chars=24).upper()
        action = _safe_text(row.get("action"), fallback="hold", max_chars=24).lower().replace(" ", "_")
        try:
            quantity = str(int(Decimal(str(row.get("quantity") or "0")).to_integral_value(rounding=ROUND_DOWN)))
        except Exception:
            quantity = "0"
        if not ticker:
            continue
        key = (ticker, action, quantity)
        if key in seen:
            continue
        seen.add(key)
        normalized.append({"ticker": ticker, "action": action, "quantity": quantity})
    return normalized


def _build_action_summary(actions):
    if not actions:
        return "No portfolio trade action."
    return "; ".join(_format_action_text(row) for row in actions)


def _format_action_text(row):
    action = str(row.get("action") or "hold").replace("_", " ").lower()
    ticker = row.get("ticker") or "CASH"
    quantity = row.get("quantity") or "0"
    if action == "trim":
        return f"Trim {ticker}: sell {quantity} share(s)"
    if action == "sell":
        return f"Sell {ticker}: sell {quantity} share(s)"
    if action == "buy":
        return f"Buy {ticker}: buy {quantity} share(s)"
    if action == "hold":
        return f"Hold {ticker}: keep {quantity} share(s)"
    return f"{action.title()} {ticker}: {quantity} share(s)"


def _normalize_stock_updates(rows):
    updates = []
    for row in _as_list(rows):
        if not isinstance(row, dict):
            continue
        ticker = _safe_text(row.get("ticker"), fallback="", max_chars=24).upper()
        if not ticker:
            continue
        updates.append(
            {
                "ticker": ticker,
                "state": _safe_text(row.get("state"), fallback="uncertain", max_chars=40),
                "summary": _safe_text(row.get("summary"), fallback="", max_chars=360),
                "watch_triggers": _normalize_text_list(row.get("watch_triggers"), max_items=5, max_chars=140),
            }
        )
    return updates


def _normalize_cross_stock_comparison(value):
    row = value if isinstance(value, dict) else {}
    ranking = []
    for item in _as_list(row.get("ranking")):
        if not isinstance(item, dict):
            continue
        ticker = _safe_text(item.get("ticker"), fallback="", max_chars=24).upper()
        if not ticker:
            continue
        ranking.append(
            {
                "ticker": ticker,
                "rank": item.get("rank"),
                "reason": _safe_text(item.get("reason"), fallback="", max_chars=220),
            }
        )
    return {
        "best_risk_reward": _safe_text(row.get("best_risk_reward"), fallback="", max_chars=260),
        "strongest_fundamentals": _safe_text(row.get("strongest_fundamentals"), fallback="", max_chars=260),
        "most_speculative": _safe_text(row.get("most_speculative"), fallback="", max_chars=260),
        "most_overvalued": _safe_text(row.get("most_overvalued"), fallback="", max_chars=260),
        "most_near_term_catalyst": _safe_text(row.get("most_near_term_catalyst"), fallback="", max_chars=260),
        "ranking": ranking[:12],
    }


def build_prediction_payload(*, enforced_plan, llm_payload):
    """Merge LLM reasoning with backend-enforced executable actions."""
    if not isinstance(llm_payload, dict):
        raise ValueError("Prediction LLM payload is missing.")

    recommendation = llm_payload.get("recommendation", {})
    if not isinstance(recommendation, dict):
        raise ValueError("Prediction LLM payload is missing recommendation.")

    thesis = llm_payload.get("new_prediction_thesis", {})
    if not isinstance(thesis, dict):
        thesis = {}

    actions = _normalize_actions(enforced_plan.get("actions", []) if isinstance(enforced_plan, dict) else [])
    action_type = _safe_text(enforced_plan.get("action_type"), fallback=recommendation.get("action_type") or "hold")

    return {
        "recommendation": {
            "action_type": action_type,
            "actions": actions,
            "action_summary": enforced_plan.get("action_summary") or _build_action_summary(actions),
            "summary": _safe_text(recommendation.get("summary"), fallback="Prediction completed."),
            "why_this_action": _safe_text(recommendation.get("why_this_action"), fallback=""),
            "why_not_the_alternatives": _safe_text(recommendation.get("why_not_the_alternatives"), fallback=""),
            "key_evidence": _normalize_text_list(recommendation.get("key_evidence"), max_items=6),
            "main_risk": _safe_text(recommendation.get("main_risk"), fallback=""),
            "what_would_change_my_view": _normalize_text_list(
                recommendation.get("what_would_change_my_view"),
                max_items=6,
            ),
        },
        "new_prediction_thesis": {
            "state": _safe_text(thesis.get("state"), fallback=action_type, max_chars=40),
            "summary": _safe_text(thesis.get("summary"), fallback=""),
            "portfolio_watch_triggers": _normalize_text_list(thesis.get("portfolio_watch_triggers"), max_items=6),
        },
        "cross_stock_comparison": _normalize_cross_stock_comparison(llm_payload.get("cross_stock_comparison")),
        "per_stock_thesis_updates": _normalize_stock_updates(llm_payload.get("per_stock_thesis_updates")),
        "cash": enforced_plan.get("cash", {}) if isinstance(enforced_plan, dict) else {},
        "disclaimer": SIMULATION_DISCLAIMER,
    }


def prediction_payload_to_text(prediction_payload):
    """Render a compact plain-text version for chat history."""
    if not isinstance(prediction_payload, dict):
        return "Prediction unavailable."
    recommendation = prediction_payload.get("recommendation", {})
    if not isinstance(recommendation, dict):
        return "Prediction unavailable."

    lines = [
        _safe_text(recommendation.get("summary")),
        "Recommendation",
        _safe_text(recommendation.get("action_summary")),
        _safe_text(recommendation.get("why_this_action")),
        _safe_text(recommendation.get("why_not_the_alternatives")),
    ]
    key_evidence = _normalize_text_list(recommendation.get("key_evidence"), max_items=3)
    if key_evidence:
        lines.append("Key evidence: " + "; ".join(key_evidence))
    return "\n".join(line for line in lines if line)


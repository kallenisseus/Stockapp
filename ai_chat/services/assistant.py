import json
import logging
import re
from datetime import date, datetime, timedelta
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal

from django.utils import timezone

from stocks.services.ai_context import build_home_ai_context, build_stock_ai_context
from users.portfolio import build_portfolio_summary, fetch_trade_transaction_page
from users.models import UserWatchlist

from .company_analysis import ensure_company_analysis_summary, serialize_company_analysis_summary
from .openai_client import OpenAIChatError, openai_chat_completion
from .stock_memory import ensure_stock_memory_for_watchlist, update_stock_memory_from_prediction

logger = logging.getLogger(__name__)

SIMULATION_DISCLAIMER = "This is ai generated, do your own research."
AI_UNAVAILABLE_MESSAGE = "AI is temporarily unavailable. Please try again shortly."
MAX_HISTORY_MESSAGES = 10
MAX_MESSAGE_CHARS = 1200
MAX_PREDICTION_FIELD_CHARS = 900
MAX_NEW_WATCHLIST_REVIEW_ITEMS = 4
NEW_WATCHLIST_LOOKBACK_DAYS = 30
DEFAULT_SWING_HOLDING_DAYS_MIN = 5
DEFAULT_SWING_HOLDING_DAYS_MAX = 20
MONEY_STEP = Decimal("0.01")
QUANTITY_STEP = Decimal("0.000001")
HOLD_LIKE_ACTION_TYPES = {"hold", "keep_cash", "no_change", "no_action"}
MAX_SINGLE_POSITION_PCT = Decimal("35.00")
TRIM_TARGET_POSITION_PCT = Decimal("35.00")
RESERVE_FROM_CASH_PCT = Decimal("10.00")
RESERVE_FROM_EQUITY_PCT = Decimal("5.00")
PREDICTION_TEXT_REPLACEMENTS = (
    (r"\brecent intelligence\b", "recent news, filings, and insider activity"),
    (r"\brelative opportunity score\b", "opportunity differences across holdings and watchlist names"),
    (r"\bdirectly addresses no stronger move today\b", "reflects that no portfolio change is justified today"),
)
GENERIC_PREDICTION_PHRASES = (
    "current setup",
    "current signals",
    "portfolio balance",
    "risk-adjusted case",
    "stronger case today",
    "no stronger move today",
    "latest signals support",
)
GENERIC_FACTOR_PATTERNS = (
    "current momentum and valuation",
    "momentum and valuation context",
    "cash reserve requirements",
    "portfolio concentration limits",
    "portfolio concentration",
    "available cash and reserve quality",
    "recent news, filings, and insider activity",
)
EVENT_MARKER_KEYWORDS = (
    "news",
    "filing",
    "report",
    "insider",
    "catalyst",
    "macro",
    "event",
    "thesis",
    "earnings",
    "guidance",
    "cutoff",
)
DATE_TOKEN_RE = re.compile(r"\b20\d{2}-\d{2}-\d{2}\b")


def _to_decimal(value):
    if value in (None, ""):
        return None
    try:
        return Decimal(str(value))
    except Exception:
        return None


def _quantize_money(value, rounding=ROUND_HALF_UP):
    return Decimal(value).quantize(MONEY_STEP, rounding=rounding)


def _quantize_quantity(value):
    return Decimal(value).quantize(QUANTITY_STEP, rounding=ROUND_DOWN)


def _format_decimal(value, places=2):
    if value is None:
        return "n/a"
    quantizer = Decimal(f"1e-{places}")
    return format(Decimal(value).quantize(quantizer, rounding=ROUND_HALF_UP), "f")


def _format_quantity(value):
    return str(_whole_share_count(value))


def _whole_share_decimal(value):
    return Decimal(_whole_share_count(value))


def _whole_share_count(value):
    quantity = _to_decimal(value)
    if quantity is None or quantity <= 0:
        return 0
    return int(quantity.to_integral_value(rounding=ROUND_DOWN))


def _clamp_decimal(value, lower, upper):
    if value < lower:
        return lower
    if value > upper:
        return upper
    return value


def _conviction_label(score):
    if score is None:
        return "Low"
    if score >= Decimal("3.00"):
        return "High"
    if score >= Decimal("1.50"):
        return "Medium"
    if score >= Decimal("0.50"):
        return "Low"
    return "Very low"


def _parse_iso_date(value):
    if not value:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        if len(text) == 10:
            return date.fromisoformat(text)
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
    except Exception:
        return None


def _sanitize_history(history):
    rows = history if isinstance(history, list) else []
    cleaned = []
    for row in rows[-MAX_HISTORY_MESSAGES:]:
        if not isinstance(row, dict):
            continue
        role = (row.get("role") or "").strip().lower()
        if role not in {"user", "assistant"}:
            continue
        content = str(row.get("content") or "").strip()
        if not content:
            continue
        cleaned.append(
            {
                "role": role,
                "content": content[:MAX_MESSAGE_CHARS],
            }
        )
    return cleaned


def _stock_system_prompt():
    return (
        "You are the stock-specific AI assistant for a paper portfolio product.\n"
        "Rules:\n"
        "1) Ground answers in provided context. Never invent exact numbers.\n"
        "2) If data is missing, clearly say it is missing.\n"
        "3) Split fact vs inference clearly.\n"
        "4) For outlooks, present bullish/base/bearish scenarios and uncertainties.\n"
        "5) Do not provide guaranteed targets or investment advice.\n"
        "6) Keep responses concise and practical."
    )


def _home_system_prompt():
    return (
        "You are the homepage AI assistant for a simulated paper-portfolio stock app.\n"
        "\n"
        "Purpose:\n"
        "Help the user compare stocks shown on the homepage using only the provided stock summaries.\n"
        "\n"
        "Rules:\n"
        "1) Use only the provided stock summaries and fields.\n"
        "2) If data is incomplete, missing, stale, or mixed, say so clearly.\n"
        "3) Rankings and comparisons must be based only on available fields, not assumptions.\n"
        "4) Do not use financial-advice language, guarantee language, or certainty language.\n"
        "5) Keep the output concise, easy to scan, and useful.\n"
        "6) Prefer plain language over jargon unless the provided data explicitly supports a technical point.\n"
        "\n"
        "Comparison behavior:\n"
        "1) Compare stocks based on the strongest available evidence in the provided summaries.\n"
        "2) Be explicit about what is driving the comparison, such as momentum, valuation context, news tone, insider activity, or report data, if those fields are available.\n"
        "3) If one stock cannot be ranked fairly because data is missing, say that instead of forcing a confident comparison.\n"
        "4) When useful, distinguish between stronger, weaker, and unclear candidates.\n"
        "\n"
        "Output style:\n"
        "1) Make the answer easy to scan.\n"
        "2) Prefer short sections or short paragraphs.\n"
        "3) Focus on what matters most for comparing the listed stocks right now.\n"
        "4) Avoid filler, repetition, and generic market commentary."
    )


def _home_prediction_system_prompt():
    return (
        "You are the portfolio decision engine for a simulated paper portfolio product.\n"
        "This is paper trading only.\n"
        "\n"
        "Core role split:\n"
        "1) You decide what action should be taken next.\n"
        "2) Backend code enforces hard constraints and computes final whole-share sizes.\n"
        "3) Do not invent impossible trade sizes.\n"
        "\n"
        "Decision objective:\n"
        "- Produce exactly one primary recommendation.\n"
        "- Choose from hold/keep_cash/no_change, buy, sell, trim, or rebalance.\n"
        "- Pick the most relevant ticker(s) for that recommendation.\n"
        "\n"
        "Grounding rules:\n"
        "1) Use only provided context data.\n"
        "2) Be explicit when data is missing or mixed.\n"
        f"3) Optimize for swing-trading inside context.policy.holding_horizon_days (default {DEFAULT_SWING_HOLDING_DAYS_MIN}-{DEFAULT_SWING_HOLDING_DAYS_MAX} days).\n"
        "4) Consider concentration risk, diversification, available cash, reserve requirements, opportunity cost, momentum, valuation, and recent news/filings/insider activity.\n"
        "5) Compare your chosen action against obvious alternatives in plain language.\n"
        "\n"
        "Action output rules:\n"
        "1) recommendation.actions should contain ticker + action only.\n"
        "2) Do not provide share quantities.\n"
        "3) Do not provide alternative recommendations.\n"
        "4) Use clear user-facing language, no jargon.\n"
        "5) key_factors_used must be evidence-specific:\n"
        "   - at least 2 factors must reference a specific ticker and concrete evidence\n"
        "   - include dates when possible\n"
        "   - avoid generic labels unless no material evidence exists\n"
        "   - if no material company/news/report/insider catalyst exists, say that explicitly\n"
        "\n"
        "Return JSON only. No markdown fences."
    )

def _build_llm_messages(*, system_prompt, context, history, question):
    """Build chat messages for the LLM helper from prompt, context, history, and user question."""
    context_json = json.dumps(context, ensure_ascii=False, separators=(",", ":"))
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "system", "content": f"Context JSON:\n{context_json}"},
    ]
    messages.extend(_sanitize_history(history))
    messages.append({"role": "user", "content": question})
    return messages


def _call_llm_with_context(*, scope, context, question, history, response_format=None):
    """Run the shared LLM helper for stock, home, or home-prediction scopes."""
    if scope == "stock":
        system_prompt = _stock_system_prompt()
    elif scope == "home_prediction":
        system_prompt = _home_prediction_system_prompt()
    else:
        system_prompt = _home_system_prompt()
    messages = _build_llm_messages(
        system_prompt=system_prompt,
        context=context,
        history=history,
        question=question,
    )
    result = openai_chat_completion(messages, temperature=0.2, response_format=response_format)
    return {
        "answer": result["answer"],
        "mode": "llm",
        "model": result.get("model"),
    }


def _safe_text(value, *, fallback="", max_chars=MAX_PREDICTION_FIELD_CHARS):
    text = str(value or "").strip()
    if not text:
        text = fallback
    if len(text) > max_chars:
        return text[: max_chars - 3].rstrip() + "..."
    return text


def _clean_prediction_text(value):
    text = str(value or "")
    cleaned = text
    for pattern, replacement in PREDICTION_TEXT_REPLACEMENTS:
        cleaned = re.sub(pattern, replacement, cleaned, flags=re.IGNORECASE)
    return cleaned


def _safe_prediction_text(value, *, fallback="", max_chars=MAX_PREDICTION_FIELD_CHARS):
    text = _safe_text(value, fallback=fallback, max_chars=max_chars)
    return _clean_prediction_text(text)


def _text_has_specific_portfolio_detail(text, context_tickers=None):
    candidate = str(text or "")
    if not candidate.strip():
        return False
    if re.search(r"\d", candidate):
        return True
    upper_candidate = candidate.upper()
    for ticker in context_tickers or []:
        if ticker and ticker.upper() in upper_candidate:
            return True
    return False


def _prefer_specific_prediction_text(value, *, fallback, context_tickers=None, max_chars=MAX_PREDICTION_FIELD_CHARS):
    candidate = _safe_prediction_text(value, fallback="", max_chars=max_chars)
    if not candidate:
        return fallback

    lowered = candidate.lower()
    looks_generic = any(phrase in lowered for phrase in GENERIC_PREDICTION_PHRASES)
    if looks_generic and not _text_has_specific_portfolio_detail(candidate, context_tickers):
        return fallback

    if not _text_has_specific_portfolio_detail(candidate, context_tickers) and len(candidate.split()) < 12:
        return fallback
    return candidate


def _normalize_action_type(value, *, fallback="hold"):
    return _safe_text(value, fallback=fallback, max_chars=48).lower().replace(" ", "_")


def _is_hold_like_action(action_type):
    return _normalize_action_type(action_type) in HOLD_LIKE_ACTION_TYPES


def _factor_has_ticker_reference(factor_text, context_tickers=None):
    upper_text = str(factor_text or "").upper()
    for ticker in context_tickers or []:
        if ticker and ticker.upper() in upper_text:
            return True
    return False


def _factor_has_evidence_marker(factor_text):
    text = str(factor_text or "")
    lowered = text.lower()
    if DATE_TOKEN_RE.search(text):
        return True
    if re.search(r"\d", text):
        return True
    return any(keyword in lowered for keyword in EVENT_MARKER_KEYWORDS)


def _factor_is_ticker_evidence_specific(factor_text, context_tickers=None):
    return _factor_has_ticker_reference(factor_text, context_tickers) and _factor_has_evidence_marker(factor_text)


def _factor_looks_generic(factor_text):
    lowered = str(factor_text or "").lower()
    return any(pattern in lowered for pattern in GENERIC_FACTOR_PATTERNS)


def _normalize_factor_entries(
    entries,
    fallback=None,
    *,
    context_tickers=None,
    require_specific=False,
):
    normalized = []
    seen = set()
    rows = entries if isinstance(entries, list) else []
    for row in rows:
        factor = _safe_prediction_text(row, fallback="", max_chars=120)
        if not factor:
            continue
        if require_specific and _factor_looks_generic(factor) and not _factor_has_evidence_marker(factor):
            continue
        key = factor.lower()
        if key in seen:
            continue
        seen.add(key)
        normalized.append(factor)
        if len(normalized) >= 4:
            break

    specific_count = sum(
        1 for factor in normalized if _factor_is_ticker_evidence_specific(factor, context_tickers)
    )
    needs_fallback = (not normalized) or (require_specific and specific_count < 2)

    if needs_fallback and fallback:
        normalized = []
        seen = set()
        for row in fallback:
            factor = _safe_prediction_text(row, fallback="", max_chars=120)
            if not factor:
                continue
            key = factor.lower()
            if key in seen:
                continue
            seen.add(key)
            normalized.append(factor)
            if len(normalized) >= 4:
                break

    if require_specific:
        specific_count = sum(
            1 for factor in normalized if _factor_is_ticker_evidence_specific(factor, context_tickers)
        )
        if specific_count < 2 and fallback:
            normalized = []
            seen = set()
            for row in fallback:
                factor = _safe_prediction_text(row, fallback="", max_chars=120)
                if not factor:
                    continue
                key = factor.lower()
                if key in seen:
                    continue
                seen.add(key)
                normalized.append(factor)
                if len(normalized) >= 4:
                    break
    return normalized


def _extract_json_object(raw_text):
    text = str(raw_text or "").strip()
    if not text:
        return None

    cleaned = text
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:]
        cleaned = cleaned.strip()

    for candidate in (cleaned, text):
        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            continue

    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        try:
            parsed = json.loads(text[start : end + 1])
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            return None
    return None


def _normalize_action_entries(entries):
    normalized = []
    seen = set()
    rows = entries if isinstance(entries, list) else []
    for row in rows:
        if not isinstance(row, dict):
            continue
        ticker = _safe_text(row.get("ticker"), fallback="", max_chars=24).upper()
        action = _normalize_action_type(row.get("action"), fallback="hold")
        quantity = _format_quantity(row.get("quantity"))
        if not ticker:
            continue
        dedupe_key = (ticker, action, quantity)
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)
        normalized.append(
            {
                "ticker": ticker,
                "action": action,
                "quantity": quantity,
            }
        )
    return normalized


def _build_action_summary(actions):
    if not actions:
        return "No portfolio trade action."
    parts = []
    for action in actions:
        verb = "Hold"
        if action["action"] in {"buy", "sell", "trim", "rebalance"}:
            verb = action["action"].replace("_", " ").title()
        parts.append(f"{verb} {action['quantity']} {action['ticker']}")
    return "; ".join(parts)


def _home_prediction_response_format():
    """Structured response contract for LLM-side recommendation decisions."""
    return {
        "type": "json_schema",
        "json_schema": {
            "name": "home_prediction_recommendation",
            "strict": True,
            "schema": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "summary": {"type": "string"},
                    "recommendation": {
                        "type": "object",
                        "additionalProperties": False,
                        "properties": {
                            "title": {"type": "string"},
                            "action_type": {"type": "string"},
                            "actions": {
                                "type": "array",
                                "maxItems": 4,
                                "items": {
                                    "type": "object",
                                    "additionalProperties": False,
                                    "properties": {
                                        "ticker": {"type": "string"},
                                        "action": {"type": "string"},
                                    },
                                    "required": ["ticker", "action"],
                                },
                            },
                            "why_this_is_good": {"type": "string"},
                            "key_factors_used": {
                                "type": "array",
                                "items": {"type": "string"},
                                "maxItems": 6,
                            },
                            "new_stocks_review": {"type": "string"},
                            "alternative_comparison": {"type": "string"},
                            "holding_horizon_note": {"type": "string"},
                            "portfolio_logic": {"type": "string"},
                            "why_now": {"type": "string"},
                            "main_risk": {"type": "string"},
                            "what_would_change_my_view": {"type": "string"},
                            "confidence": {"type": "string"},
                        },
                        "required": [
                            "title",
                            "action_type",
                            "actions",
                            "why_this_is_good",
                            "key_factors_used",
                            "new_stocks_review",
                            "alternative_comparison",
                            "holding_horizon_note",
                            "portfolio_logic",
                            "why_now",
                            "main_risk",
                            "what_would_change_my_view",
                            "confidence",
                        ],
                    },
                    "disclaimer": {"type": "string"},
                },
                "required": ["summary", "recommendation", "disclaimer"],
            },
        },
    }


def _reserve_target_cash(cash_amount, equity_for_limits):
    """Compute required cash reserve under the configured policy."""
    cash = _quantize_money(max(_to_decimal(cash_amount) or Decimal("0.00"), Decimal("0.00")))
    equity = _quantize_money(max(_to_decimal(equity_for_limits) or Decimal("0.00"), Decimal("0.00")))
    reserve_from_cash = _quantize_money(
        (cash * RESERVE_FROM_CASH_PCT) / Decimal("100"),
        rounding=ROUND_DOWN,
    )
    reserve_from_equity = (
        _quantize_money((equity * RESERVE_FROM_EQUITY_PCT) / Decimal("100"))
        if equity > 0
        else Decimal("0.00")
    )
    reserve = max(reserve_from_cash, reserve_from_equity)
    if reserve > cash:
        return cash
    return reserve


def _build_home_prediction_constraint_state(context):
    """Assemble deterministic portfolio constraints and candidate sets for LLM decision enforcement."""
    portfolio = context.get("portfolio", {}) if isinstance(context, dict) else {}
    holdings = portfolio.get("holdings", []) if isinstance(portfolio, dict) else []
    watchlist = context.get("watchlist_universe", []) if isinstance(context, dict) else []
    stock_memory_by_ticker = context.get("stock_memory_by_ticker", {}) if isinstance(context, dict) else {}
    decision_evidence_by_ticker = context.get("decision_evidence_by_ticker", {}) if isinstance(context, dict) else {}
    recent_watchlist_additions = context.get("recent_watchlist_additions", []) if isinstance(context, dict) else []
    policy = context.get("policy", {}) if isinstance(context, dict) else {}
    holding_min_days, holding_max_days = _resolve_holding_horizon_days(policy)
    holding_horizon_note = _build_holding_horizon_note(holding_min_days, holding_max_days)

    available_cash = _quantize_money(_to_decimal(portfolio.get("available_cash")) or Decimal("0.00"))
    total_equity = _to_decimal(portfolio.get("total_equity"))
    equity_for_limits = total_equity if total_equity and total_equity > 0 else available_cash
    equity_for_limits = _quantize_money(equity_for_limits)

    watchlist_by_ticker = {}
    profiles_by_ticker = {}
    held_tickers = set()

    for stock in watchlist:
        company = stock.get("company", {}) if isinstance(stock, dict) else {}
        ticker = (company.get("ticker") or "").upper()
        if not ticker:
            continue
        watchlist_by_ticker[ticker] = stock
        memory_context = stock_memory_by_ticker.get(ticker, {})
        profile = _build_stock_signal_profile(stock, memory_context=memory_context)
        if profile.get("ticker"):
            profiles_by_ticker[ticker] = profile

    holding_rows = []
    for holding in holdings:
        ticker = (holding.get("ticker") or "").upper()
        if not ticker:
            continue
        quantity = _whole_share_decimal(holding.get("quantity"))
        if quantity <= 0:
            continue
        held_tickers.add(ticker)
        price = _to_decimal(holding.get("current_price"))
        if price is None:
            stock_payload = watchlist_by_ticker.get(ticker, {})
            price = _to_decimal(stock_payload.get("latest_price"))
        market_value = _to_decimal(holding.get("market_value"))
        if market_value is None and price is not None:
            market_value = _quantize_money(quantity * price)
        market_value = _quantize_money(market_value or Decimal("0.00"))
        allocation_pct = Decimal("0.00")
        if market_value > 0 and total_equity and total_equity > 0:
            allocation_pct = _quantize_money((market_value / total_equity) * Decimal("100"))
        unrealized_pct = _to_decimal(holding.get("unrealized_gain_loss_pct"))
        profile = profiles_by_ticker.get(ticker)
        base_score = profile["total_score"] if profile else Decimal("0.00")
        if unrealized_pct is not None:
            base_score += _clamp_decimal(unrealized_pct / Decimal("14"), Decimal("-1.00"), Decimal("1.00"))
        concentration_penalty = (
            Decimal("1.50")
            if allocation_pct >= Decimal("55.00")
            else Decimal("0.80")
            if allocation_pct >= Decimal("45.00")
            else Decimal("0.00")
        )
        decision_score = (base_score - concentration_penalty).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        holding_rows.append(
            {
                "ticker": ticker,
                "quantity": quantity,
                "price": price,
                "market_value": market_value,
                "allocation_pct": allocation_pct,
                "unrealized_pct": unrealized_pct,
                "decision_score": decision_score,
                "profile": profile,
            }
        )
    holding_rows.sort(key=lambda row: row["allocation_pct"], reverse=True)

    buy_candidates = []
    for ticker, stock in watchlist_by_ticker.items():
        if ticker in held_tickers:
            continue
        price = _to_decimal(stock.get("latest_price"))
        if price is None or price <= 0:
            continue
        profile = profiles_by_ticker.get(ticker)
        score = profile["total_score"] if profile else Decimal("0.00")
        buy_candidates.append(
            {
                "ticker": ticker,
                "sector": ((stock.get("company") or {}).get("sector")) or "Unknown",
                "price": price,
                "score": score,
                "profile": profile,
            }
        )
    buy_candidates.sort(key=lambda row: row["score"], reverse=True)
    sell_candidates = [row for row in holding_rows if row.get("price") is not None and row.get("price") > 0]
    sell_candidates.sort(key=lambda row: row["allocation_pct"], reverse=True)

    largest_holding = holding_rows[0] if holding_rows else None
    concentration_label = (
        "High"
        if largest_holding and largest_holding["allocation_pct"] >= Decimal("55.00")
        else "Medium"
        if largest_holding and largest_holding["allocation_pct"] >= Decimal("40.00")
        else "Low"
    )
    reserve_cash = _reserve_target_cash(available_cash, equity_for_limits)
    invest_budget = _quantize_money(max(available_cash - reserve_cash, Decimal("0.00")))
    new_stocks_review_comment = _build_new_watchlist_review_comment(recent_watchlist_additions, profiles_by_ticker)

    return {
        "available_cash": available_cash,
        "total_equity": total_equity,
        "equity_for_limits": equity_for_limits,
        "reserve_cash": reserve_cash,
        "invest_budget": invest_budget,
        "holding_rows": holding_rows,
        "holding_rows_by_ticker": {row["ticker"]: row for row in holding_rows},
        "watchlist_by_ticker": watchlist_by_ticker,
        "profiles_by_ticker": profiles_by_ticker,
        "decision_evidence_by_ticker": decision_evidence_by_ticker,
        "buy_candidates": buy_candidates,
        "sell_candidates": sell_candidates,
        "largest_holding": largest_holding,
        "concentration_label": concentration_label,
        "holding_min_days": holding_min_days,
        "holding_max_days": holding_max_days,
        "holding_horizon_note": holding_horizon_note,
        "new_stocks_review_comment": new_stocks_review_comment,
    }


def _serialize_home_prediction_constraint_state(state):
    """Serialize deterministic constraints for the LLM decision step."""
    holdings = []
    for row in state.get("holding_rows", []):
        holdings.append(
            {
                "ticker": row["ticker"],
                "quantity": _format_quantity(row["quantity"]),
                "allocation_pct": _format_decimal(row["allocation_pct"]),
                "unrealized_gain_loss_pct": _format_decimal(row["unrealized_pct"]),
                "current_price": _format_decimal(row["price"], places=4) if row.get("price") is not None else None,
                "decision_score": _format_decimal(row["decision_score"]),
            }
        )

    buy_candidates = []
    for row in state.get("buy_candidates", [])[:6]:
        profile = row.get("profile") or {}
        buy_candidates.append(
            {
                "ticker": row["ticker"],
                "sector": row.get("sector"),
                "latest_price": _format_decimal(row.get("price"), places=4),
                "signal_score": _format_decimal(row.get("score")),
                "one_month_return_pct": _format_decimal(profile.get("one_month")),
                "three_month_return_pct": _format_decimal(profile.get("three_month")),
                "forward_pe": _format_decimal(profile.get("forward_pe")),
            }
        )

    sell_candidates = []
    for row in state.get("sell_candidates", [])[:6]:
        sell_candidates.append(
            {
                "ticker": row["ticker"],
                "quantity": _format_quantity(row["quantity"]),
                "allocation_pct": _format_decimal(row["allocation_pct"]),
                "unrealized_gain_loss_pct": _format_decimal(row["unrealized_pct"]),
                "decision_score": _format_decimal(row["decision_score"]),
            }
        )

    return {
        "portfolio_constraints": {
            "whole_share_only": True,
            "max_single_position_pct": _format_decimal(MAX_SINGLE_POSITION_PCT),
            "reserve_policy": {
                "from_cash_pct": _format_decimal(RESERVE_FROM_CASH_PCT),
                "from_equity_pct": _format_decimal(RESERVE_FROM_EQUITY_PCT),
                "current_required_reserve_cash": _format_decimal(state.get("reserve_cash")),
            },
            "available_cash": _format_decimal(state.get("available_cash")),
            "investable_cash_after_reserve": _format_decimal(state.get("invest_budget")),
            "concentration_label": state.get("concentration_label"),
        },
        "position_snapshot": {
            "holdings": holdings,
            "sell_candidates": sell_candidates,
            "buy_candidates": buy_candidates,
        },
        "decision_evidence_by_ticker": state.get("decision_evidence_by_ticker") or {},
    }


def _first_requested_ticker(requested_actions, *, action_kinds, allowed_tickers):
    for row in requested_actions:
        ticker = (row.get("ticker") or "").upper()
        if row.get("action") in action_kinds and ticker in allowed_tickers:
            return ticker
    return None


def _build_hold_actions(state):
    hold_actions = []
    for row in state.get("holding_rows", []):
        quantity = _whole_share_decimal(row.get("quantity"))
        if quantity <= 0:
            continue
        hold_actions.append(
            {
                "ticker": row["ticker"],
                "action": "hold",
                "quantity": _format_quantity(quantity),
            }
        )
    if hold_actions:
        return hold_actions
    return [{"ticker": "CASH", "action": "no_action", "quantity": "0"}]


def _size_trim_quantity(row, equity_for_limits):
    quantity = _whole_share_decimal(row.get("quantity"))
    price = _to_decimal(row.get("price"))
    if quantity <= 0 or price is None or price <= 0:
        return Decimal("0")

    allocation_pct = _to_decimal(row.get("allocation_pct")) or Decimal("0.00")
    target_quantity = Decimal("0")
    if allocation_pct > TRIM_TARGET_POSITION_PCT and equity_for_limits > 0:
        target_value = _quantize_money((equity_for_limits * TRIM_TARGET_POSITION_PCT) / Decimal("100"))
        target_quantity = _whole_share_decimal(target_value / price)
    else:
        target_quantity = _whole_share_decimal(quantity * Decimal("0.75"))

    trim_quantity = _whole_share_decimal(quantity - target_quantity)
    if trim_quantity <= 0 and quantity > 0:
        trim_quantity = Decimal("1")
    if trim_quantity > quantity:
        trim_quantity = quantity
    return trim_quantity


def _build_enforced_plan_from_llm(_context, state, llm_answer):
    """Turn LLM recommendation intent into constraint-safe whole-share actions."""
    parsed = _extract_json_object(llm_answer)
    recommendation = parsed.get("recommendation") if isinstance(parsed, dict) and isinstance(parsed.get("recommendation"), dict) else {}
    requested_actions = _normalize_action_entries(recommendation.get("actions"))
    desired_action_type = _normalize_action_type(recommendation.get("action_type"), fallback="hold")
    if desired_action_type == "sell_and_buy":
        desired_action_type = "rebalance"

    holding_rows_by_ticker = state.get("holding_rows_by_ticker", {})
    watchlist_by_ticker = state.get("watchlist_by_ticker", {})
    profiles_by_ticker = state.get("profiles_by_ticker", {})
    equity_for_limits = _to_decimal(state.get("equity_for_limits")) or Decimal("0.00")
    available_cash = _to_decimal(state.get("available_cash")) or Decimal("0.00")
    hold_actions = _build_hold_actions(state)

    allowed_holdings = set(holding_rows_by_ticker.keys())
    allowed_watchlist = set(watchlist_by_ticker.keys())

    sell_ticker = _first_requested_ticker(
        requested_actions,
        action_kinds={"sell", "trim"},
        allowed_tickers=allowed_holdings,
    )
    buy_ticker = _first_requested_ticker(
        requested_actions,
        action_kinds={"buy", "rebalance"},
        allowed_tickers=allowed_watchlist,
    )

    action_type = desired_action_type
    resolved_actions = []
    rejected_actions = [{"ticker": "CASH", "action": "no_action", "quantity": "0"}]
    sell_proceeds = Decimal("0.00")
    buy_spend = Decimal("0.00")
    projected_cash_end = available_cash
    reserve_cash = _reserve_target_cash(available_cash, equity_for_limits)
    motivation = "portfolio fit"

    if _is_hold_like_action(action_type):
        resolved_actions = hold_actions
        motivation = "no stronger move today"
    elif action_type == "buy":
        candidate = watchlist_by_ticker.get(buy_ticker or "")
        price = _to_decimal((candidate or {}).get("latest_price"))
        if price is None or price <= 0:
            action_type = "no_action"
            resolved_actions = rejected_actions
            motivation = "buy recommendation rejected: missing executable price for requested ticker"
        else:
            current_value = _to_decimal((holding_rows_by_ticker.get(buy_ticker or "") or {}).get("market_value")) or Decimal("0.00")
            max_position_value = (
                _quantize_money((equity_for_limits * MAX_SINGLE_POSITION_PCT) / Decimal("100"))
                if equity_for_limits > 0
                else available_cash
            )
            position_capacity = _quantize_money(max(max_position_value - current_value, Decimal("0.00")))
            spend_budget = _quantize_money(max(available_cash - reserve_cash, Decimal("0.00")))
            buy_budget = min(spend_budget, position_capacity)
            quantity = _whole_share_decimal(buy_budget / price) if buy_budget > 0 else Decimal("0")
            if quantity <= 0:
                action_type = "no_action"
                resolved_actions = rejected_actions
                motivation = "buy recommendation rejected: insufficient budget after reserve and position cap"
            else:
                buy_spend = _quantize_money(quantity * price)
                projected_cash_end = _quantize_money(max(available_cash - buy_spend, Decimal("0.00")))
                resolved_actions = [
                    {
                        "ticker": buy_ticker,
                        "action": "buy",
                        "quantity": _format_quantity(quantity),
                    }
                ]
                motivation = "cash usage"
    elif action_type in {"sell", "trim"}:
        row = holding_rows_by_ticker.get(sell_ticker or "")
        if not row:
            action_type = "no_action"
            resolved_actions = rejected_actions
            motivation = "sell/trim recommendation rejected: requested holding not available"
        else:
            quantity = (
                _whole_share_decimal(row.get("quantity"))
                if action_type == "sell"
                else _size_trim_quantity(row, equity_for_limits)
            )
            price = _to_decimal(row.get("price"))
            if quantity <= 0 or price is None or price <= 0:
                action_type = "no_action"
                resolved_actions = rejected_actions
                motivation = "sell/trim recommendation rejected: non-executable quantity or price"
            else:
                sell_proceeds = _quantize_money(quantity * price)
                projected_cash_end = _quantize_money(available_cash + sell_proceeds)
                resolved_actions = [
                    {
                        "ticker": sell_ticker,
                        "action": "sell" if action_type == "sell" else "trim",
                        "quantity": _format_quantity(quantity),
                    }
                ]
                motivation = "concentration risk" if action_type == "trim" else "risk reduction"
    elif action_type == "rebalance":
        sell_row = holding_rows_by_ticker.get(sell_ticker or "")
        buy_candidate = watchlist_by_ticker.get(buy_ticker or "")
        sell_price = _to_decimal((sell_row or {}).get("price"))
        buy_price = _to_decimal((buy_candidate or {}).get("latest_price"))
        sell_quantity = _size_trim_quantity(sell_row, equity_for_limits) if sell_row else Decimal("0")
        if (
            not sell_row
            or not buy_candidate
            or sell_ticker == buy_ticker
            or sell_quantity <= 0
            or sell_price is None
            or sell_price <= 0
            or buy_price is None
            or buy_price <= 0
        ):
            action_type = "no_action"
            resolved_actions = rejected_actions
            motivation = "rebalance recommendation rejected: invalid sell/buy pair"
        else:
            sell_proceeds = _quantize_money(sell_quantity * sell_price)
            cash_after_sell = _quantize_money(available_cash + sell_proceeds)
            reserve_cash = _reserve_target_cash(cash_after_sell, equity_for_limits)
            current_buy_value = _to_decimal((holding_rows_by_ticker.get(buy_ticker) or {}).get("market_value")) or Decimal("0.00")
            max_position_value = (
                _quantize_money((equity_for_limits * MAX_SINGLE_POSITION_PCT) / Decimal("100"))
                if equity_for_limits > 0
                else cash_after_sell
            )
            buy_capacity = _quantize_money(max(max_position_value - current_buy_value, Decimal("0.00")))
            buy_budget = min(
                _quantize_money(max(cash_after_sell - reserve_cash, Decimal("0.00"))),
                buy_capacity,
            )
            buy_quantity = _whole_share_decimal(buy_budget / buy_price) if buy_budget > 0 else Decimal("0")
            if buy_quantity <= 0:
                action_type = "trim"
                projected_cash_end = cash_after_sell
                resolved_actions = [
                    {
                        "ticker": sell_ticker,
                        "action": "trim",
                        "quantity": _format_quantity(sell_quantity),
                    }
                ]
                motivation = "concentration risk"
            else:
                buy_spend = _quantize_money(buy_quantity * buy_price)
                projected_cash_end = _quantize_money(max(cash_after_sell - buy_spend, Decimal("0.00")))
                resolved_actions = [
                    {
                        "ticker": sell_ticker,
                        "action": "trim",
                        "quantity": _format_quantity(sell_quantity),
                    },
                    {
                        "ticker": buy_ticker,
                        "action": "buy",
                        "quantity": _format_quantity(buy_quantity),
                    },
                ]
                motivation = "diversification"
    else:
        action_type = "no_action"
        resolved_actions = rejected_actions
        motivation = "recommendation rejected: unsupported action type"

    if not resolved_actions:
        action_type = "no_action"
        resolved_actions = rejected_actions
        motivation = "recommendation rejected: no executable action"

    resolved_action_summary = _build_action_summary(_normalize_action_entries(resolved_actions))
    largest_holding = state.get("largest_holding")
    concentration_label = state.get("concentration_label", "Low")
    holding_min_days = state.get("holding_min_days", DEFAULT_SWING_HOLDING_DAYS_MIN)
    holding_max_days = state.get("holding_max_days", DEFAULT_SWING_HOLDING_DAYS_MAX)
    holding_horizon_note = state.get("holding_horizon_note") or _build_holding_horizon_note(holding_min_days, holding_max_days)
    cash_context_line = (
        f"Available cash is {_format_decimal(available_cash)}, reserve target is {_format_decimal(reserve_cash)}, "
        f"and projected cash after planned moves is {_format_decimal(projected_cash_end)}."
    )
    largest_holding_line = (
        f"Largest holding is {largest_holding['ticker']} at {_format_decimal(largest_holding['allocation_pct'])}% of equity."
        if largest_holding
        else "No open holdings are currently in the portfolio."
    )

    recommendation_tickers = [row["ticker"] for row in resolved_actions if row.get("ticker") and row.get("ticker") != "CASH"]
    factor_tickers = list((state.get("watchlist_by_ticker") or {}).keys())
    factor_fallback = _build_evidence_specific_factor_fallback(state, recommendation_tickers)
    primary_ticker = recommendation_tickers[0] if recommendation_tickers else None
    primary_profile = profiles_by_ticker.get(primary_ticker or "")
    primary_score = _format_decimal((primary_profile or {}).get("total_score")) if primary_profile else None
    new_stocks_comment = state.get("new_stocks_review_comment") or ""

    summary_fallback = (
        f"Portfolio concentration is {str(concentration_label).lower()}. {cash_context_line} {holding_horizon_note}"
    )
    if new_stocks_comment:
        summary_fallback = f"{summary_fallback} {new_stocks_comment}"

    default_title = (
        "Hold current positions and preserve cash"
        if _is_hold_like_action(action_type)
        else f"{action_type.replace('_', ' ').title()} {', '.join(recommendation_tickers) or 'portfolio position'}"
    )
    recommendation_title = _safe_prediction_text(recommendation.get("title"), fallback=default_title, max_chars=180)

    if _is_hold_like_action(action_type):
        why_this_fallback = (
            f"{cash_context_line} Current momentum, valuation, and recent news, filings, and insider activity do not justify a portfolio change today."
        )
        portfolio_logic_fallback = (
            f"{largest_holding_line} No holding currently has a strong enough edge to justify buying, trimming, or selling."
        )
        why_now_fallback = (
            f"The latest signals support maintaining current positions rather than trading inside the {holding_min_days}-{holding_max_days} day swing window."
        )
        main_risk_fallback = "Standing still can lag if a stronger swing setup appears quickly."
        alternative_fallback = "Buy and trim alternatives were reviewed, but none beat keeping portfolio flexibility today."
    elif action_type == "buy":
        spend_label = _format_decimal(buy_spend)
        why_this_fallback = (
            f"Buying {primary_ticker} uses {spend_label} while preserving reserve cash and keeping position-size limits intact."
        )
        portfolio_logic_fallback = (
            f"{cash_context_line} This adds exposure without breaking the {int(MAX_SINGLE_POSITION_PCT)}% single-position cap."
        )
        why_now_fallback = (
            f"{primary_ticker} currently shows better swing-trade setup quality than holding idle cash."
            + (f" Signal score {primary_score}." if primary_score else "")
        )
        main_risk_fallback = "Buying now increases exposure before near-term volatility clears."
        alternative_fallback = "Holding cash was considered, but current setup quality favored adding this position."
    elif action_type in {"sell", "trim"}:
        proceeds_label = _format_decimal(sell_proceeds)
        why_this_fallback = (
            f"{action_type.title()} {primary_ticker} releases about {proceeds_label} and improves downside control."
        )
        portfolio_logic_fallback = f"{largest_holding_line} {cash_context_line}"
        why_now_fallback = (
            f"This move reduces concentration risk inside the {holding_min_days}-{holding_max_days} day swing window."
        )
        main_risk_fallback = "Reducing now can miss upside if the stock rebounds quickly."
        alternative_fallback = "Holding was considered, but current concentration and risk tradeoffs favored reducing exposure."
    else:
        why_this_fallback = (
            f"Rebalancing from {sell_ticker} into {buy_ticker} improves diversification while keeping reserve and position-size constraints intact."
        )
        portfolio_logic_fallback = f"{largest_holding_line} {cash_context_line}"
        why_now_fallback = (
            f"Compared with holding or one-sided trading, this rotation gives a stronger swing-trade balance over {holding_min_days}-{holding_max_days} days."
        )
        main_risk_fallback = "Rotation can underperform if the trimmed position outperforms unexpectedly."
        alternative_fallback = "Single buy or single trim paths were considered, but this rebalance offered better concentration control."

    recommendation_payload = {
        "title": recommendation_title,
        "action_type": action_type,
        "actions": _normalize_action_entries(resolved_actions),
        "action_summary": resolved_action_summary,
        "why_this_is_good": _safe_prediction_text(recommendation.get("why_this_is_good"), fallback=why_this_fallback),
        "key_factors_used": _normalize_factor_entries(
            recommendation.get("key_factors_used"),
            fallback=factor_fallback,
            context_tickers=factor_tickers,
            require_specific=True,
        ),
        "alternative_comparison": _safe_prediction_text(
            recommendation.get("alternative_comparison"),
            fallback=alternative_fallback,
        ),
        "portfolio_logic": _safe_prediction_text(recommendation.get("portfolio_logic"), fallback=portfolio_logic_fallback),
        "why_now": _safe_prediction_text(recommendation.get("why_now"), fallback=why_now_fallback),
        "main_risk": _safe_prediction_text(recommendation.get("main_risk"), fallback=main_risk_fallback),
        "what_would_change_my_view": _safe_prediction_text(
            recommendation.get("what_would_change_my_view"),
            fallback="A material change in trend, valuation gap, or new filing/news risk would change this view.",
        ),
        "confidence": _safe_text(recommendation.get("confidence"), fallback="Medium", max_chars=16).title(),
        "new_stocks_review": _safe_prediction_text(
            recommendation.get("new_stocks_review"),
            fallback=new_stocks_comment,
            max_chars=360,
        ),
        "holding_horizon_note": _safe_prediction_text(
            recommendation.get("holding_horizon_note"),
            fallback=holding_horizon_note,
            max_chars=180,
        ),
    }

    return {
        "summary": _safe_prediction_text(
            parsed.get("summary") if isinstance(parsed, dict) else "",
            fallback=summary_fallback,
            max_chars=420,
        ),
        "recommendation": recommendation_payload,
        "actions": {
            "ranked": [
                {
                    "action_type": recommendation_payload["action_type"],
                    "what": recommendation_payload["action_summary"],
                    "motivation": motivation,
                    "actions": recommendation_payload["actions"],
                }
            ],
            "cash": {
                "available_now": _format_decimal(available_cash),
                "sell_proceeds": _format_decimal(sell_proceeds),
                "buy_spend": _format_decimal(buy_spend),
                "projected_cash_end": _format_decimal(projected_cash_end),
                "reserve_cash": _format_decimal(reserve_cash),
            },
            "concentration_label": concentration_label,
            "do_nothing_recommended": _is_hold_like_action(action_type),
        },
    }

def _build_prediction_response_from_plan(plan):
    recommendation = (plan or {}).get("recommendation") or {}
    recommendation_action_type = _normalize_action_type(recommendation.get("action_type"), fallback="hold")
    recommendation_actions = _normalize_action_entries(recommendation.get("actions"))
    recommendation_new_stocks_review = _safe_prediction_text(
        recommendation.get("new_stocks_review"),
        fallback="",
        max_chars=360,
    )
    recommendation_holding_horizon_note = _safe_prediction_text(
        recommendation.get("holding_horizon_note"),
        fallback=f"This recommendation is optimized for a {DEFAULT_SWING_HOLDING_DAYS_MIN}-{DEFAULT_SWING_HOLDING_DAYS_MAX} day swing-trade holding window.",
        max_chars=180,
    )
    hold_like = _is_hold_like_action(recommendation_action_type)

    if hold_like:
        why_this_fallback = "Current momentum, valuation, and recent news, filings, and insider activity do not justify a portfolio change today."
        portfolio_logic_fallback = "No holding currently has a strong enough edge to justify changing the portfolio."
        why_now_fallback = "The latest signals support maintaining current positions rather than buying, trimming, or selling."
        alternative_fallback = "Buying, trimming, and selling were reviewed, but none had a stronger case than holding current positions and keeping cash flexibility."
    elif recommendation_action_type in {"buy", "rebalance", "sell_and_buy"}:
        why_this_fallback = "Adding exposure now has a stronger portfolio case than waiting in cash."
        portfolio_logic_fallback = "The recommendation improves diversification and expected return balance without violating risk limits."
        why_now_fallback = "Compared with holding and trimming, this move has the strongest risk-adjusted case today."
        alternative_fallback = "Holding cash was considered, but current valuation and momentum signals support adding exposure now."
    else:
        why_this_fallback = "Reducing exposure now is justified by portfolio risk and concentration tradeoffs."
        portfolio_logic_fallback = "The recommendation lowers downside concentration and keeps enough cash for better opportunities."
        why_now_fallback = "Compared with holding, trimming or selling now provides better risk control for the current setup."
        alternative_fallback = "Holding was considered, but current concentration and downside signals favor reducing exposure now."

    payload = {
        "summary": _safe_prediction_text(
            plan.get("summary"),
            fallback="Current portfolio setup is stable with no stronger move clearly justified right now.",
            max_chars=420,
        ),
        "recommendation": {
            "title": _safe_prediction_text(recommendation.get("title"), fallback="Recommendation"),
            "action_type": recommendation_action_type,
            "actions": recommendation_actions,
            "action_summary": _safe_prediction_text(
                recommendation.get("action_summary"),
                fallback=_build_action_summary(recommendation_actions),
                max_chars=360,
            ),
            "why_this_is_good": _safe_prediction_text(
                recommendation.get("why_this_is_good"),
                fallback=why_this_fallback,
            ),
            "key_factors_used": _normalize_factor_entries(
                recommendation.get("key_factors_used"),
                fallback=[
                    "Portfolio concentration",
                    "Available cash and reserve quality",
                    "Momentum and valuation context",
                    "Recent news, filings, and insider activity",
                ],
            ),
            "alternative_comparison": _safe_prediction_text(
                recommendation.get("alternative_comparison"),
                fallback=alternative_fallback,
            ),
            "portfolio_logic": _safe_prediction_text(
                recommendation.get("portfolio_logic"),
                fallback=portfolio_logic_fallback,
            ),
            "why_now": _safe_prediction_text(recommendation.get("why_now"), fallback=why_now_fallback),
            "main_risk": _safe_prediction_text(
                recommendation.get("main_risk"),
                fallback="The thesis may weaken if momentum and fundamentals diverge.",
            ),
            "what_would_change_my_view": _safe_prediction_text(
                recommendation.get("what_would_change_my_view"),
                fallback="A meaningful shift in trend, valuation, or new filings would change this view.",
            ),
            "confidence": _safe_text(recommendation.get("confidence"), fallback="Medium", max_chars=16).title(),
            "new_stocks_review": recommendation_new_stocks_review,
            "holding_horizon_note": recommendation_holding_horizon_note,
        },
        "disclaimer": SIMULATION_DISCLAIMER,
    }
    if hold_like:
        why_now_text = payload["recommendation"]["why_now"].lower()
        if "acting now rather than delaying" in why_now_text or "act now" in why_now_text:
            payload["recommendation"]["why_now"] = why_now_fallback
    return payload


def _merge_llm_prediction_with_plan(llm_answer, plan):
    parsed = _extract_json_object(llm_answer)
    base_payload = _build_prediction_response_from_plan(plan)
    if not isinstance(parsed, dict):
        return base_payload

    merged = {
        **base_payload,
        "summary": _safe_prediction_text(parsed.get("summary"), fallback=base_payload["summary"], max_chars=420),
    }

    parsed_recommendation = parsed.get("recommendation") if isinstance(parsed.get("recommendation"), dict) else {}
    recommendation_payload = base_payload["recommendation"]
    action_context_tickers = [
        str(action.get("ticker") or "").upper()
        for action in recommendation_payload.get("actions", [])
        if isinstance(action, dict) and action.get("ticker")
    ]

    merged["recommendation"] = {
        **recommendation_payload,
        "title": _safe_prediction_text(parsed_recommendation.get("title"), fallback=recommendation_payload["title"], max_chars=180),
        "action_type": recommendation_payload["action_type"],
        "actions": _normalize_action_entries(recommendation_payload.get("actions")),
        "action_summary": recommendation_payload["action_summary"],
        "why_this_is_good": _prefer_specific_prediction_text(
            parsed_recommendation.get("why_this_is_good"),
            fallback=recommendation_payload["why_this_is_good"],
            context_tickers=action_context_tickers,
        ),
        "key_factors_used": _normalize_factor_entries(
            parsed_recommendation.get("key_factors_used"),
            fallback=recommendation_payload.get("key_factors_used"),
            context_tickers=action_context_tickers,
            require_specific=True,
        ),
        "alternative_comparison": _prefer_specific_prediction_text(
            parsed_recommendation.get("alternative_comparison"),
            fallback=recommendation_payload["alternative_comparison"],
            context_tickers=action_context_tickers,
        ),
        "portfolio_logic": _prefer_specific_prediction_text(
            parsed_recommendation.get("portfolio_logic"),
            fallback=recommendation_payload["portfolio_logic"],
            context_tickers=action_context_tickers,
        ),
        "why_now": _prefer_specific_prediction_text(
            parsed_recommendation.get("why_now"),
            fallback=recommendation_payload["why_now"],
            context_tickers=action_context_tickers,
        ),
        "main_risk": _safe_prediction_text(parsed_recommendation.get("main_risk"), fallback=recommendation_payload["main_risk"]),
        "what_would_change_my_view": _safe_prediction_text(
            parsed_recommendation.get("what_would_change_my_view"),
            fallback=recommendation_payload["what_would_change_my_view"],
        ),
        "confidence": _safe_text(parsed_recommendation.get("confidence"), fallback=recommendation_payload["confidence"], max_chars=16).title(),
        "new_stocks_review": _safe_prediction_text(
            parsed_recommendation.get("new_stocks_review"),
            fallback=recommendation_payload.get("new_stocks_review", ""),
            max_chars=360,
        ),
        "holding_horizon_note": _safe_prediction_text(
            parsed_recommendation.get("holding_horizon_note"),
            fallback=recommendation_payload.get("holding_horizon_note", ""),
            max_chars=180,
        ),
    }
    if _is_hold_like_action(recommendation_payload["action_type"]):
        why_now_text = merged["recommendation"]["why_now"].lower()
        if "acting now rather than delaying" in why_now_text:
            merged["recommendation"]["why_now"] = recommendation_payload["why_now"]

    merged["disclaimer"] = _safe_prediction_text(parsed.get("disclaimer"), fallback=SIMULATION_DISCLAIMER, max_chars=140)
    return merged


def _prediction_payload_to_text(prediction_payload):
    if not isinstance(prediction_payload, dict):
        return "Prediction unavailable."
    summary = _safe_prediction_text(prediction_payload.get("summary"), fallback="")
    recommendation = prediction_payload.get("recommendation") if isinstance(prediction_payload.get("recommendation"), dict) else {}
    recommendation_title = _safe_prediction_text(recommendation.get("title"), fallback="Recommendation", max_chars=180)
    recommendation_action_summary = _safe_prediction_text(recommendation.get("action_summary"), fallback="", max_chars=240)
    recommendation_reason = _safe_prediction_text(recommendation.get("why_this_is_good"), fallback="", max_chars=320)
    new_stocks_review = _safe_prediction_text(recommendation.get("new_stocks_review"), fallback="", max_chars=360)
    holding_horizon_note = _safe_prediction_text(recommendation.get("holding_horizon_note"), fallback="", max_chars=180)
    key_factors = recommendation.get("key_factors_used") if isinstance(recommendation.get("key_factors_used"), list) else []
    key_factors_text = ", ".join(_normalize_factor_entries(key_factors)[:3])
    factors_line = f"Key factors: {key_factors_text}" if key_factors_text else ""

    parts = [
        segment
        for segment in [
            summary,
            recommendation_title,
            recommendation_action_summary,
            recommendation_reason,
            holding_horizon_note,
            new_stocks_review,
            factors_line,
        ]
        if segment
    ]
    return "\n".join(parts)


def _build_recent_watchlist_additions(user, companies):
    """Return up to N recently added watchlist stocks for explicit prediction commentary."""
    if not user or not companies:
        return []

    watchlist_rows = list(
        UserWatchlist.objects.filter(user=user, company__in=companies)
        .select_related("company")
        .order_by("-created_at", "-id")
    )
    if not watchlist_rows:
        return []

    cutoff = timezone.now() - timedelta(days=NEW_WATCHLIST_LOOKBACK_DAYS)
    recent_rows = [row for row in watchlist_rows if row.created_at and row.created_at >= cutoff]
    rows_for_review = (recent_rows or watchlist_rows)[:MAX_NEW_WATCHLIST_REVIEW_ITEMS]
    return [
        {
            "ticker": row.company.ticker,
            "name": row.company.name,
            "sector": row.company.sector,
            "added_at": row.created_at.isoformat() if row.created_at else None,
        }
        for row in rows_for_review
    ]


def _event_sort_key(row):
    parsed = _parse_iso_date((row or {}).get("date"))
    return parsed or date.min


def _window_sort_key(row):
    parsed = _parse_iso_date((row or {}).get("window_end")) or _parse_iso_date((row or {}).get("window_start"))
    return parsed or date.min


def _top_event_rows(rows, *, max_items):
    if not isinstance(rows, list):
        return []
    filtered = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        title = _safe_text(row.get("title"), fallback="", max_chars=240)
        if not title:
            continue
        filtered.append(
            {
                "date": _safe_text(row.get("date"), fallback="", max_chars=20),
                "title": title,
                "direction": _safe_text(row.get("direction"), fallback="uncertain", max_chars=16).lower(),
                "why_it_matters": _safe_prediction_text(row.get("why_it_matters"), fallback="", max_chars=240),
                "horizon_relevance_5_20d": _safe_text(
                    row.get("horizon_relevance_5_20d"),
                    fallback="uncertain",
                    max_chars=16,
                ).lower(),
            }
        )
    filtered.sort(key=_event_sort_key, reverse=True)
    return filtered[:max_items]


def _top_causal_windows(rows, *, max_items):
    if not isinstance(rows, list):
        return []
    filtered = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        what_happened = _safe_prediction_text(row.get("what_happened"), fallback="", max_chars=220)
        if not what_happened:
            continue
        filtered.append(
            {
                "window_start": _safe_text(row.get("window_start"), fallback="", max_chars=20),
                "window_end": _safe_text(row.get("window_end"), fallback="", max_chars=20),
                "what_happened": what_happened,
                "confidence": _safe_text(row.get("confidence"), fallback="low", max_chars=16).lower(),
            }
        )
    filtered.sort(key=_window_sort_key, reverse=True)
    return filtered[:max_items]


def _build_decision_evidence_by_ticker(company_analysis_by_ticker):
    """Build compact, decision-ready evidence blocks per ticker for home prediction."""
    evidence = {}
    rows = company_analysis_by_ticker if isinstance(company_analysis_by_ticker, dict) else {}
    for ticker, payload in rows.items():
        if not isinstance(payload, dict):
            continue
        rolling = payload.get("rolling") if isinstance(payload.get("rolling"), dict) else {}
        company_events = _top_event_rows(rolling.get("latest_material_company_events"), max_items=3)
        macro_events = _top_event_rows(rolling.get("latest_material_macro_events"), max_items=3)
        causal_windows = _top_causal_windows(rolling.get("latest_causal_analysis"), max_items=3)

        catalysts = []
        risks = []
        for row in company_events + macro_events:
            title = row.get("title")
            if not title:
                continue
            direction = row.get("direction")
            if direction == "positive":
                catalysts.append(title)
            elif direction == "negative":
                risks.append(title)
            elif direction == "mixed":
                catalysts.append(title)
                risks.append(title)

        evidence[ticker] = {
            "thesis_state": _safe_text(rolling.get("thesis_state"), fallback="uncertain", max_chars=24).lower(),
            "rolling_cutoff_date": _safe_text(rolling.get("cutoff_date"), fallback="", max_chars=20),
            "top_company_events": company_events,
            "top_macro_events": macro_events,
            "top_causal_windows": causal_windows,
            "top_new_catalysts": _normalize_factor_entries(catalysts[:3]),
            "top_new_risks": _normalize_factor_entries(risks[:3]),
        }
    return evidence


def _build_evidence_specific_factor_fallback(state, action_tickers):
    """Build evidence-specific factors when LLM factor list is too generic."""
    decision_evidence = state.get("decision_evidence_by_ticker", {}) if isinstance(state, dict) else {}
    available_cash = _to_decimal(state.get("available_cash")) or Decimal("0.00")
    reserve_cash = _to_decimal(state.get("reserve_cash")) or Decimal("0.00")

    factors = []
    seen = set()
    ordered_tickers = []
    for ticker in action_tickers or []:
        if ticker and ticker not in ordered_tickers:
            ordered_tickers.append(ticker)
    for ticker in sorted(decision_evidence.keys()):
        if ticker not in ordered_tickers:
            ordered_tickers.append(ticker)

    for ticker in ordered_tickers:
        evidence = decision_evidence.get(ticker) or {}
        events = evidence.get("top_company_events") if isinstance(evidence.get("top_company_events"), list) else []
        if events:
            event = events[0]
            line = (
                f"{ticker}: {event.get('date') or 'recent'} {event.get('title')} "
                f"({event.get('direction') or 'uncertain'})"
            )
        else:
            thesis_state = evidence.get("thesis_state") or "uncertain"
            cutoff = evidence.get("rolling_cutoff_date") or "latest cutoff"
            line = f"{ticker}: thesis {thesis_state} as of {cutoff}"
        key = line.lower()
        if key in seen:
            continue
        seen.add(key)
        factors.append(line)
        if len(factors) >= 2:
            break

    if len(factors) < 3:
        factors.append("No new material insider or filing catalyst is strong enough to justify an additional trade.")
    factors.append(
        f"Reserve cash floor keeps {_format_decimal(reserve_cash)} out of {_format_decimal(available_cash)} unallocated this week."
    )
    return factors[:4]


def _build_home_prediction_context(user, companies, target_currency):
    """Build prediction context by combining home stock summaries and user portfolio state."""
    home_context = build_home_ai_context(companies, target_currency)
    portfolio_summary = build_portfolio_summary(user)
    recent_transactions = fetch_trade_transaction_page(user, limit=20)
    company_analysis_by_ticker = {}
    for company in companies:
        company_analysis = ensure_company_analysis_summary(company, target_currency)
        company_analysis_by_ticker[company.ticker] = serialize_company_analysis_summary(company_analysis)
    decision_evidence_by_ticker = _build_decision_evidence_by_ticker(company_analysis_by_ticker)
    stock_memory_by_ticker = ensure_stock_memory_for_watchlist(user, companies, target_currency)
    recent_watchlist_additions = _build_recent_watchlist_additions(user, companies)
    return {
        "generated_at": home_context.get("generated_at"),
        "portfolio": portfolio_summary,
        "watchlist_universe": home_context.get("stocks", []),
        "company_analysis_by_ticker": company_analysis_by_ticker,
        "decision_evidence_by_ticker": decision_evidence_by_ticker,
        "stock_memory_by_ticker": stock_memory_by_ticker,
        "recent_watchlist_additions": recent_watchlist_additions,
        "aggregate": home_context.get("aggregate", {}),
        "recent_transactions": recent_transactions.get("items", []),
        "policy": {
            "paper_only": True,
            "virtual_budget_only": True,
            "not_real_trading": True,
            "style": "swing_trading",
            "holding_horizon_days": {
                "min": DEFAULT_SWING_HOLDING_DAYS_MIN,
                "max": DEFAULT_SWING_HOLDING_DAYS_MAX,
            },
        },
    }


def _build_stock_signal_profile(stock, memory_context=None):
    """Compute deterministic signal scores per stock from summary payload fields."""
    company = stock.get("company", {}) if isinstance(stock, dict) else {}
    performance = stock.get("performance", {}) if isinstance(stock, dict) else {}
    valuation = stock.get("valuation", {}) if isinstance(stock, dict) else {}
    risk = stock.get("risk", {}) if isinstance(stock, dict) else {}
    intelligence = stock.get("recent_intelligence", {}) if isinstance(stock, dict) else {}

    one_week = _to_decimal(performance.get("1w"))
    one_month = _to_decimal(performance.get("1m"))
    three_month = _to_decimal(performance.get("3m"))
    forward_pe = _to_decimal(valuation.get("forward_pe"))
    trailing_pe = _to_decimal(valuation.get("trailing_pe"))
    beta = _to_decimal(risk.get("beta"))

    momentum_score = Decimal("0")
    if one_week is not None:
        momentum_score += _clamp_decimal(one_week / Decimal("3"), Decimal("-1.50"), Decimal("1.50"))
    if one_month is not None:
        momentum_score += _clamp_decimal(one_month / Decimal("5"), Decimal("-2.00"), Decimal("2.00"))
    if three_month is not None:
        momentum_score += _clamp_decimal(three_month / Decimal("8"), Decimal("-2.50"), Decimal("2.50"))

    valuation_score = Decimal("0")
    if forward_pe is not None:
        if forward_pe <= Decimal("10"):
            valuation_score += Decimal("1.80")
        elif forward_pe <= Decimal("18"):
            valuation_score += Decimal("1.20")
        elif forward_pe <= Decimal("28"):
            valuation_score += Decimal("0.40")
        elif forward_pe <= Decimal("40"):
            valuation_score -= Decimal("0.80")
        else:
            valuation_score -= Decimal("1.60")
    elif trailing_pe is not None:
        if trailing_pe <= Decimal("14"):
            valuation_score += Decimal("1.00")
        elif trailing_pe <= Decimal("25"):
            valuation_score += Decimal("0.30")
        elif trailing_pe <= Decimal("40"):
            valuation_score -= Decimal("0.60")
        else:
            valuation_score -= Decimal("1.20")

    risk_score = Decimal("0")
    if beta is not None:
        if beta <= Decimal("0.90"):
            risk_score += Decimal("0.50")
        elif beta <= Decimal("1.30"):
            risk_score += Decimal("0.10")
        elif beta <= Decimal("1.60"):
            risk_score -= Decimal("0.50")
        else:
            risk_score -= Decimal("1.10")

    info_items = []
    for key in ("reports", "news", "insider"):
        info_items.extend(intelligence.get(key, []) or [])
    latest_item_date = None
    for item in info_items:
        parsed = _parse_iso_date(item.get("date"))
        if parsed is None:
            continue
        if latest_item_date is None or parsed > latest_item_date:
            latest_item_date = parsed

    intelligence_score = Decimal("0")
    if latest_item_date is not None:
        age_days = (datetime.utcnow().date() - latest_item_date).days
        if age_days <= 7:
            intelligence_score += Decimal("0.45")
        elif age_days <= 30:
            intelligence_score += Decimal("0.20")
        elif age_days <= 90:
            intelligence_score += Decimal("0.05")
    if len(info_items) >= 6:
        intelligence_score += Decimal("0.30")
    elif len(info_items) >= 3:
        intelligence_score += Decimal("0.15")

    data_points = [
        _to_decimal(stock.get("latest_price")),
        one_week,
        one_month,
        three_month,
        forward_pe,
        trailing_pe,
        beta,
    ]
    known_points = sum(1 for item in data_points if item is not None)
    coverage_ratio = (Decimal(str(known_points)) / Decimal("7")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    coverage_adjustment = _clamp_decimal(
        (coverage_ratio - Decimal("0.45")) * Decimal("0.80"),
        Decimal("-0.20"),
        Decimal("0.35"),
    )

    total_score = (
        momentum_score + valuation_score + risk_score + intelligence_score + coverage_adjustment
    ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    memory_adjustment = _to_decimal((memory_context or {}).get("context_score_adjustment")) or Decimal("0.00")
    total_score = (total_score + memory_adjustment).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    return {
        "ticker": company.get("ticker"),
        "sector": company.get("sector") or "Unknown",
        "price": _to_decimal(stock.get("latest_price")),
        "one_month": one_month,
        "three_month": three_month,
        "forward_pe": forward_pe,
        "momentum_score": momentum_score.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
        "valuation_score": valuation_score.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
        "memory_score_adjustment": memory_adjustment,
        "total_score": total_score,
        "conviction": _conviction_label(total_score),
    }


def _build_new_watchlist_review_comment(recent_additions, profiles_by_ticker):
    """Create short per-ticker comments so newly added names are always explicitly reviewed."""
    if not recent_additions:
        return ""

    comments = []
    for item in recent_additions[:MAX_NEW_WATCHLIST_REVIEW_ITEMS]:
        ticker = (item or {}).get("ticker")
        if not ticker:
            continue
        profile = profiles_by_ticker.get(ticker)
        if not profile:
            continue

        score = profile.get("total_score") or Decimal("0.00")
        if score >= Decimal("1.50"):
            verdict = "currently shows one of the stronger setups in your watchlist."
        elif score >= Decimal("0.80"):
            verdict = "looks watch-worthy but not stronger than the top portfolio move today."
        else:
            verdict = "currently has weaker combined signals than the best alternatives."
        comments.append(f"{ticker}: {verdict}")

    if not comments:
        return ""
    return "Newly added stocks reviewed: " + " ".join(comments)


def _resolve_holding_horizon_days(policy):
    """Read holding horizon from context policy with safe swing-trading defaults."""
    window = (policy or {}).get("holding_horizon_days") if isinstance(policy, dict) else None
    min_days = None
    max_days = None
    if isinstance(window, dict):
        min_days = _to_decimal(window.get("min"))
        max_days = _to_decimal(window.get("max"))
    min_days = int(min_days) if min_days is not None and min_days > 0 else DEFAULT_SWING_HOLDING_DAYS_MIN
    max_days = int(max_days) if max_days is not None and max_days >= min_days else DEFAULT_SWING_HOLDING_DAYS_MAX
    return min_days, max_days


def _build_holding_horizon_note(min_days, max_days):
    """Short user-facing holding-window note for swing-trade framing."""
    if min_days == max_days:
        return f"This recommendation is optimized for about {min_days} days of holding time."
    return f"This recommendation is optimized for a {min_days}-{max_days} day swing-trade holding window."


def _build_precise_home_prediction_plan(context):
    """Deterministic planner that outputs ranked paper-portfolio actions and exact trade sizes."""
    portfolio = context.get("portfolio", {})
    holdings = portfolio.get("holdings", []) if isinstance(portfolio, dict) else []
    watchlist = context.get("watchlist_universe", []) if isinstance(context, dict) else []
    stock_memory_by_ticker = context.get("stock_memory_by_ticker", {}) if isinstance(context, dict) else {}
    recent_watchlist_additions = (
        context.get("recent_watchlist_additions", []) if isinstance(context, dict) else []
    )
    policy = context.get("policy", {}) if isinstance(context, dict) else {}
    holding_min_days, holding_max_days = _resolve_holding_horizon_days(policy)
    holding_horizon_note = _build_holding_horizon_note(holding_min_days, holding_max_days)
    available_cash = _to_decimal(portfolio.get("available_cash")) or Decimal("0")
    total_equity = _to_decimal(portfolio.get("total_equity"))
    equity_for_limits = total_equity if total_equity and total_equity > 0 else available_cash

    profiles_by_ticker = {}
    watchlist_profiles = []
    for stock in watchlist:
        ticker = (stock.get("company", {}) or {}).get("ticker")
        memory_context = stock_memory_by_ticker.get(ticker, {})
        profile = _build_stock_signal_profile(stock, memory_context=memory_context)
        if not profile.get("ticker"):
            continue
        profiles_by_ticker[profile["ticker"]] = profile
        watchlist_profiles.append(profile)
    new_stocks_review_comment = _build_new_watchlist_review_comment(
        recent_watchlist_additions,
        profiles_by_ticker,
    )

    holding_rows = []
    held_tickers = set()
    for holding in holdings:
        ticker = holding.get("ticker")
        if not ticker:
            continue
        held_tickers.add(ticker)
        qty = _to_decimal(holding.get("quantity")) or Decimal("0")
        price = _to_decimal(holding.get("current_price"))
        if qty <= 0:
            continue
        market_value = _to_decimal(holding.get("market_value"))
        if market_value is None and price is not None:
            market_value = _quantize_money(qty * price)
        allocation_pct = Decimal("0.00")
        if market_value is not None and total_equity and total_equity > 0:
            allocation_pct = ((market_value / total_equity) * Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        unrealized_pct = _to_decimal(holding.get("unrealized_gain_loss_pct"))
        profile = profiles_by_ticker.get(ticker)
        base_score = profile["total_score"] if profile else Decimal("0")
        if unrealized_pct is not None:
            base_score += _clamp_decimal(unrealized_pct / Decimal("14"), Decimal("-1.00"), Decimal("1.00"))
        concentration_penalty = Decimal("1.50") if allocation_pct >= Decimal("55") else Decimal("0.80") if allocation_pct >= Decimal("45") else Decimal("0")
        decision_score = (base_score - concentration_penalty).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        holding_rows.append(
            {
                "ticker": ticker,
                "quantity": qty,
                "price": price,
                "market_value": market_value or Decimal("0.00"),
                "allocation_pct": allocation_pct,
                "unrealized_pct": unrealized_pct,
                "profile": profile,
                "decision_score": decision_score,
            }
        )

    holding_rows.sort(key=lambda row: row["allocation_pct"], reverse=True)
    alternatives = [profile for profile in watchlist_profiles if profile["ticker"] not in held_tickers]
    alternatives.sort(key=lambda profile: profile["total_score"], reverse=True)
    best_alternative_score = alternatives[0]["total_score"] if alternatives else None
    weakest_holding_score = min((row["decision_score"] for row in holding_rows), default=None)

    sell_actions = []
    post_holding_values = {}
    projected_sell_proceeds = Decimal("0.00")

    for row in holding_rows:
        sell_qty = Decimal("0")
        sell_reasons = []
        ticker = row["ticker"]
        qty = row["quantity"]
        price = row["price"]
        allocation_pct = row["allocation_pct"]
        unrealized_pct = row["unrealized_pct"]
        decision_score = row["decision_score"]

        if price is not None and price > 0 and allocation_pct >= Decimal("50.00"):
            target_value = _quantize_money((equity_for_limits * Decimal("45")) / Decimal("100"))
            trim_value = _quantize_money(row["market_value"] - target_value)
            trim_qty = _quantize_quantity(trim_value / price) if trim_value > 0 else Decimal("0")
            trim_qty = _whole_share_decimal(trim_qty)
            if trim_qty > qty:
                trim_qty = qty
            if trim_qty > 0:
                sell_qty = trim_qty
                sell_reasons.append(f"trim concentration from {_format_decimal(allocation_pct)}%")

        opportunity_gap = None
        if best_alternative_score is not None:
            opportunity_gap = (best_alternative_score - decision_score).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        downside_trigger = (
            unrealized_pct is not None
            and unrealized_pct <= Decimal("-10")
            and decision_score <= Decimal("-0.80")
            and opportunity_gap is not None
            and opportunity_gap >= Decimal("1.10")
        )
        if downside_trigger and price is not None and price > 0:
            risk_fraction = Decimal("1.00") if unrealized_pct <= Decimal("-18") else Decimal("0.40")
            risk_qty = _quantize_quantity(qty * risk_fraction)
            risk_qty = _whole_share_decimal(risk_qty)
            if risk_qty <= 0:
                risk_qty = qty
            if risk_qty > sell_qty:
                sell_qty = min(risk_qty, qty)
            sell_reasons.append(f"downside + opportunity-cost gap {_format_decimal(opportunity_gap)}")

        if sell_qty > 0 and price is not None and price > 0:
            proceeds = _quantize_money(sell_qty * price)
            projected_sell_proceeds = _quantize_money(projected_sell_proceeds + proceeds)
            conviction_base = abs(decision_score) + (opportunity_gap if opportunity_gap and opportunity_gap > 0 else Decimal("0"))
            sell_actions.append(
                {
                    "ticker": ticker,
                    "quantity": sell_qty,
                    "price": price,
                    "total": proceeds,
                    "unrealized_pct": unrealized_pct,
                    "reason": "; ".join(sell_reasons),
                    "conviction": _conviction_label(conviction_base),
                }
            )

        remaining_qty = _whole_share_decimal(qty - sell_qty)
        if remaining_qty > 0:
            if price is not None and price > 0:
                post_holding_values[ticker] = _quantize_money(remaining_qty * price)

    cash_after_sells = _quantize_money(available_cash + projected_sell_proceeds)
    ten_percent_reserve = _quantize_money(cash_after_sells * Decimal("0.10"), rounding=ROUND_DOWN) if cash_after_sells > 0 else Decimal("0.00")
    safety_reserve = _quantize_money(equity_for_limits * Decimal("0.05")) if equity_for_limits > 0 else Decimal("0.00")
    reserve_cash = max(ten_percent_reserve, safety_reserve)
    if reserve_cash > cash_after_sells:
        reserve_cash = cash_after_sells
    invest_budget = _quantize_money(cash_after_sells - reserve_cash)

    buy_candidates = []
    for profile in alternatives:
        if profile["price"] is None or profile["price"] <= 0:
            continue
        if profile["total_score"] < Decimal("0.80"):
            continue
        gap = None
        if weakest_holding_score is not None:
            gap = (profile["total_score"] - weakest_holding_score).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if gap < Decimal("0.40") and available_cash < Decimal("250"):
                continue
        buy_candidates.append(
            {
                "ticker": profile["ticker"],
                "price": profile["price"],
                "score": profile["total_score"],
                "conviction": profile["conviction"],
                "sector": profile["sector"],
                "gap": gap,
            }
        )
    buy_candidates.sort(key=lambda row: row["score"], reverse=True)

    buy_actions = []
    remaining_budget = invest_budget
    selected_buys = buy_candidates[:3]
    score_sum = sum((row["score"] for row in selected_buys), Decimal("0.00"))
    for index, candidate in enumerate(selected_buys):
        if remaining_budget < Decimal("10.00") or score_sum <= 0:
            break
        if index == len(selected_buys) - 1:
            target_amount = remaining_budget
        else:
            target_amount = _quantize_money((invest_budget * candidate["score"]) / score_sum, rounding=ROUND_DOWN)
            target_amount = min(target_amount, remaining_budget)

        max_position_value = _quantize_money((equity_for_limits * Decimal("35")) / Decimal("100"))
        current_position_value = post_holding_values.get(candidate["ticker"], Decimal("0.00"))
        position_capacity = _quantize_money(max_position_value - current_position_value)
        target_amount = min(target_amount, position_capacity, remaining_budget)
        if target_amount < Decimal("10.00"):
            continue

        buy_qty = _whole_share_decimal(target_amount / candidate["price"])
        if buy_qty <= 0:
            continue
        buy_total = _quantize_money(buy_qty * candidate["price"])
        if buy_total <= 0 or buy_total > remaining_budget:
            continue

        remaining_budget = _quantize_money(remaining_budget - buy_total)
        buy_actions.append(
            {
                "ticker": candidate["ticker"],
                "quantity": buy_qty,
                "price": candidate["price"],
                "total": buy_total,
                "conviction": candidate["conviction"],
                "gap": candidate["gap"],
            }
        )

    total_buy_amount = _quantize_money(sum((item["total"] for item in buy_actions), Decimal("0.00")))
    projected_cash_end = _quantize_money(cash_after_sells - total_buy_amount)
    largest_holding = holding_rows[0] if holding_rows else None
    concentration_label = (
        "High"
        if largest_holding and largest_holding["allocation_pct"] >= Decimal("55")
        else "Medium"
        if largest_holding and largest_holding["allocation_pct"] >= Decimal("40")
        else "Low"
    )
    do_nothing_recommended = not sell_actions and not buy_actions

    def _buy_reason(buy_item):
        profile = profiles_by_ticker.get(buy_item["ticker"]) or {}
        if len(holding_rows) <= 1:
            return "diversification"
        if profile.get("forward_pe") is not None and profile["forward_pe"] <= Decimal("18"):
            return "valuation"
        if profile.get("one_month") is not None and profile["one_month"] > 0:
            return "momentum"
        return "cash usage"

    ranked_actions = []
    used = set()

    def _make_action_entry(ticker, action, quantity):
        return {
            "ticker": ticker,
            "action": action,
            "quantity": _format_quantity(quantity),
        }

    def _make_recommendation(*, title, action_type, entries, motivation, confidence, tradeoff=None):
        action_summary = _build_action_summary(_normalize_action_entries(entries))
        return {
            "title": title,
            "action_type": action_type,
            "actions": entries,
            "action_summary": action_summary,
            "motivation": motivation,
            "confidence": confidence,
            "tradeoff": tradeoff or "Execution may underperform if near-term sentiment shifts quickly.",
        }

    if sell_actions and buy_actions:
        top_sell = max(sell_actions, key=lambda item: item["total"])
        top_buy = max(buy_actions, key=lambda item: item["total"])
        if _whole_share_count(top_sell["quantity"]) > 0 and _whole_share_count(top_buy["quantity"]) > 0:
            reason = (
                "concentration risk"
                if "concentration" in top_sell.get("reason", "").lower() or concentration_label == "High"
                else "diversification"
            )
            ranked_actions.append(
                _make_recommendation(
                    title=f"Rotate from {top_sell['ticker']} into {top_buy['ticker']}",
                    action_type="sell_and_buy",
                    entries=[
                        _make_action_entry(top_sell["ticker"], "sell", top_sell["quantity"]),
                        _make_action_entry(top_buy["ticker"], "buy", top_buy["quantity"]),
                    ],
                    motivation=reason,
                    confidence="High" if top_buy["conviction"] == "High" else "Medium",
                    tradeoff="Rotation can miss upside in the trimmed position if trend reverses quickly.",
                )
            )
            used.add(("sell", top_sell["ticker"]))
            used.add(("buy", top_buy["ticker"]))

    if not ranked_actions:
        for item in sorted(sell_actions, key=lambda entry: entry["total"], reverse=True):
            if ("sell", item["ticker"]) in used:
                continue
            if _whole_share_count(item["quantity"]) <= 0:
                continue
            reason = (
                "concentration risk"
                if "concentration" in item.get("reason", "").lower() or concentration_label == "High"
                else "cash usage"
            )
            ranked_actions.append(
                _make_recommendation(
                    title=f"Reduce {item['ticker']} exposure",
                    action_type="sell",
                    entries=[_make_action_entry(item["ticker"], "sell", item["quantity"])],
                    motivation=reason,
                    confidence=item["conviction"],
                    tradeoff="Selling reduces risk but can lock in losses before a rebound.",
                )
            )
            used.add(("sell", item["ticker"]))
            break

    if not ranked_actions:
        for item in sorted(buy_actions, key=lambda entry: entry["total"], reverse=True):
            if ("buy", item["ticker"]) in used:
                continue
            if _whole_share_count(item["quantity"]) <= 0:
                continue
            motivation = _buy_reason(item)
            ranked_actions.append(
                _make_recommendation(
                    title=f"Add {item['ticker']}",
                    action_type="buy",
                    entries=[_make_action_entry(item["ticker"], "buy", item["quantity"])],
                    motivation=motivation,
                    confidence=item["conviction"],
                    tradeoff="Buying now increases exposure before near-term uncertainty clears.",
                )
            )
            used.add(("buy", item["ticker"]))
            break

    hold_entries = [
        _make_action_entry(row["ticker"], "hold", row["quantity"])
        for row in holding_rows
        if row["quantity"] > 0
    ]

    if not ranked_actions:
        ranked_actions.append(
            _make_recommendation(
                title="Hold current positions and preserve cash",
                action_type="hold",
                entries=hold_entries or [{"ticker": "CASH", "action": "no_action", "quantity": _format_quantity(Decimal("0"))}],
                motivation="no stronger move today",
                confidence="Medium",
                tradeoff="Standing still can lag if a clear opportunity appears quickly.",
            )
        )

    primary = ranked_actions[0]
    primary_action_type = _normalize_action_type(primary.get("action_type"), fallback="hold")
    primary_actions = _normalize_action_entries(primary.get("actions"))
    top_buy_candidate = max(buy_actions, key=lambda item: item["total"]) if buy_actions else None
    top_sell_candidate = max(sell_actions, key=lambda item: item["total"]) if sell_actions else None
    primary_buy_ticker = next((action["ticker"] for action in primary_actions if action["action"] == "buy"), None)
    primary_sell_ticker = next((action["ticker"] for action in primary_actions if action["action"] in {"sell", "trim"}), None)
    buy_actions_by_ticker = {item["ticker"]: item for item in buy_actions}
    sell_actions_by_ticker = {item["ticker"]: item for item in sell_actions}

    cash_context_line = (
        f"Available cash is {_format_decimal(available_cash)}, reserve target is {_format_decimal(reserve_cash)}, "
        f"and projected cash after planned moves is {_format_decimal(projected_cash_end)}."
    )
    if largest_holding:
        largest_holding_line = (
            f"Largest holding is {largest_holding['ticker']} at {_format_decimal(largest_holding['allocation_pct'])}% of equity."
        )
    else:
        largest_holding_line = "No open holdings are currently in the portfolio."

    summary = (
        f"Portfolio concentration is {concentration_label.lower()}. {cash_context_line}"
    )
    summary = f"{summary} {holding_horizon_note}"
    if new_stocks_review_comment:
        summary = f"{summary} {new_stocks_review_comment}"

    concentration_factor = (
        f"Portfolio concentration: {concentration_label} "
        f"({largest_holding['ticker']} {_format_decimal(largest_holding['allocation_pct'])}%)"
        if largest_holding
        else "Portfolio concentration: Low (no open holdings)"
    )
    common_key_factors = [
        concentration_factor,
        f"Cash now {_format_decimal(available_cash)} with {_format_decimal(reserve_cash)} reserve target",
        f"Holding window: {holding_min_days}-{holding_max_days} days",
        "Recent news, filings, and insider activity",
    ]
    if new_stocks_review_comment:
        common_key_factors.append("Newly added stocks were explicitly evaluated")

    if _is_hold_like_action(primary_action_type):
        why_this_is_good = (
            f"{cash_context_line} Current momentum, valuation, and recent news, filings, and insider activity "
            "do not justify a portfolio change today."
        )
        portfolio_logic = (
            f"{largest_holding_line} No sell trigger breached concentration/risk thresholds and no buy candidate "
            "cleared the required edge versus current holdings."
        )
        why_now = (
            f"Inside the {holding_min_days}-{holding_max_days} day swing window, the latest signals support "
            "maintaining current positions rather than buying, trimming, or selling."
        )
        key_factors_used = common_key_factors
        if top_buy_candidate and top_sell_candidate:
            alternative_comparison = (
                f"Adding {top_buy_candidate['ticker']} (about {_format_decimal(top_buy_candidate['total'])} size) and trimming "
                f"{top_sell_candidate['ticker']} (about {_format_decimal(top_sell_candidate['total'])} proceeds) were both considered, "
                "but neither improved the portfolio enough to justify a trade today."
            )
        elif top_buy_candidate:
            alternative_comparison = (
                f"Adding {top_buy_candidate['ticker']} ({_format_quantity(top_buy_candidate['quantity'])} shares, about "
                f"{_format_decimal(top_buy_candidate['total'])}) was considered, but its edge was not strong enough to beat staying put."
            )
        elif top_sell_candidate:
            alternative_comparison = (
                f"Reducing {top_sell_candidate['ticker']} ({_format_quantity(top_sell_candidate['quantity'])} shares, about "
                f"{_format_decimal(top_sell_candidate['total'])}) was considered, but the risk reduction was not strong enough to justify trimming now."
            )
        else:
            alternative_comparison = "No buy or sell option currently has a stronger case than holding and keeping cash flexibility."
    elif primary_action_type in {"buy", "rebalance", "sell_and_buy"}:
        focus_ticker = primary_buy_ticker or (top_buy_candidate["ticker"] if top_buy_candidate else "the selected stock")
        focus_buy = buy_actions_by_ticker.get(focus_ticker)
        buy_qty = _format_quantity(focus_buy["quantity"]) if focus_buy else "0"
        buy_total = _format_decimal(focus_buy["total"]) if focus_buy else "0.00"
        focus_profile = profiles_by_ticker.get(focus_ticker) or {}
        momentum_note = (
            f"1M momentum {_format_decimal(focus_profile.get('one_month'))}%"
            if focus_profile.get("one_month") is not None
            else "1M momentum unavailable"
        )
        valuation_note = (
            f"forward P/E {_format_decimal(focus_profile.get('forward_pe'))}"
            if focus_profile.get("forward_pe") is not None
            else "forward P/E unavailable"
        )
        gap_note = ""
        if focus_buy and focus_buy.get("gap") is not None:
            gap_note = f" Score gap vs weakest holding is {_format_decimal(focus_buy['gap'])}."
        why_this_is_good = (
            f"Buy {focus_ticker} {buy_qty} shares (about {_format_decimal(focus_buy['total']) if focus_buy else buy_total}) "
            f"because it improves portfolio balance while keeping {_format_decimal(reserve_cash)} cash reserved."
        )
        portfolio_logic = (
            f"{cash_context_line} The trade keeps concentration and the 35% position sizing cap under control."
        )
        why_now = (
            f"{focus_ticker} currently has {momentum_note} and {valuation_note}.{gap_note} "
            "Compared with holding or trimming, this buy setup has the stronger portfolio fit today."
        )
        key_factors_used = common_key_factors + ["Capital allocation efficiency and score gap"]
        key_factors_used = key_factors_used[:4]
        if top_sell_candidate:
            alternative_comparison = (
                f"Reducing {top_sell_candidate['ticker']} (about {_format_decimal(top_sell_candidate['total'])} proceeds) was considered, "
                f"but improving exposure through {focus_ticker} had the stronger expected outcome."
            )
        else:
            alternative_comparison = (
                f"Holding cash was considered, but deploying about {buy_total} into {focus_ticker} has the stronger edge now."
            )
    else:
        focus_ticker = primary_sell_ticker or (top_sell_candidate["ticker"] if top_sell_candidate else "the selected position")
        focus_sell = sell_actions_by_ticker.get(focus_ticker)
        sell_qty = _format_quantity(focus_sell["quantity"]) if focus_sell else "0"
        sell_total = _format_decimal(focus_sell["total"]) if focus_sell else "0.00"
        remaining_value = post_holding_values.get(focus_ticker, Decimal("0.00"))
        projected_allocation = Decimal("0.00")
        if equity_for_limits and equity_for_limits > 0:
            projected_allocation = _quantize_money((remaining_value / equity_for_limits) * Decimal("100"))
        why_this_is_good = (
            f"Sell {focus_ticker} {sell_qty} shares (about {sell_total}) because concentration/downside tradeoffs "
            "are stronger than the case for holding full size."
        )
        portfolio_logic = (
            f"{largest_holding_line} After this move, {focus_ticker} is projected near {_format_decimal(projected_allocation)}% of equity."
        )
        why_now = (
            f"{cash_context_line} Compared with simply holding, reducing {focus_ticker} gives clearer risk control "
            f"for the {holding_min_days}-{holding_max_days} day swing window."
        )
        key_factors_used = common_key_factors + ["Downside and concentration risk"]
        key_factors_used = key_factors_used[:4]
        if top_buy_candidate:
            alternative_comparison = (
                f"Buying more {top_buy_candidate['ticker']} was considered, but reducing risk in {focus_ticker} is the higher-priority move now."
            )
        else:
            alternative_comparison = "Holding was considered, but current concentration and downside signals justify reducing exposure."

    recommendation_payload = {
        "title": primary["title"],
        "action_type": primary_action_type,
        "actions": primary_actions,
        "action_summary": primary["action_summary"],
        "why_this_is_good": why_this_is_good,
        "key_factors_used": key_factors_used,
        "alternative_comparison": alternative_comparison,
        "portfolio_logic": portfolio_logic,
        "why_now": why_now,
        "main_risk": primary["tradeoff"],
        "what_would_change_my_view": (
            "A material shift in trend, valuation gap, or new filing/news risk would justify changing this recommendation."
        ),
        "confidence": primary["confidence"],
        "new_stocks_review": new_stocks_review_comment,
        "holding_horizon_note": holding_horizon_note,
    }

    return {
        "summary": summary,
        "recommendation": recommendation_payload,
        "actions": {
            "ranked": [
                {
                    "action_type": recommendation_payload["action_type"],
                    "what": recommendation_payload["action_summary"],
                    "motivation": primary["motivation"],
                    "actions": recommendation_payload["actions"],
                },
            ],
            "cash": {
                "available_now": _format_decimal(available_cash),
                "sell_proceeds": _format_decimal(projected_sell_proceeds),
                "buy_spend": _format_decimal(total_buy_amount),
                "projected_cash_end": _format_decimal(projected_cash_end),
                "reserve_cash": _format_decimal(reserve_cash),
            },
            "concentration_label": concentration_label,
            "do_nothing_recommended": do_nothing_recommended,
        },
    }


def build_stock_ai_answer(company, question, target_currency, history=None):
    """Public entrypoint for stock AI: build context, call LLM, and return response payload."""
    context = build_stock_ai_context(company, target_currency)
    try:
        llm = _call_llm_with_context(
            scope="stock",
            context=context,
            question=question,
            history=history or [],
        )
        return {
            "answer": llm["answer"],
            "context": context,
            "disclaimer": SIMULATION_DISCLAIMER,
            "mode": llm["mode"],
            "model": llm.get("model"),
        }
    except OpenAIChatError as exc:
        logger.warning("Stock AI unavailable for %s: %s", company.ticker, exc)

    return {
        "answer": AI_UNAVAILABLE_MESSAGE,
        "context": context,
        "disclaimer": SIMULATION_DISCLAIMER,
        "mode": "unavailable",
        "model": None,
    }


def build_home_ai_answer(companies, question, target_currency, history=None):
    """Public entrypoint for homepage AI: build context, call LLM, and return response payload."""
    context = build_home_ai_context(companies, target_currency)
    try:
        llm = _call_llm_with_context(
            scope="home",
            context=context,
            question=question,
            history=history or [],
        )
        return {
            "answer": llm["answer"],
            "context": context,
            "disclaimer": SIMULATION_DISCLAIMER,
            "mode": llm["mode"],
            "model": llm.get("model"),
        }
    except OpenAIChatError as exc:
        logger.warning("Home AI unavailable: %s", exc)

    return {
        "answer": AI_UNAVAILABLE_MESSAGE,
        "context": context,
        "disclaimer": SIMULATION_DISCLAIMER,
        "mode": "unavailable",
        "model": None,
    }


def build_home_prediction_answer(user, companies, target_currency, history=None):
    """Public entrypoint for home prediction: LLM decision plus deterministic enforcement."""
    context = _build_home_prediction_context(user, companies, target_currency)
    constraint_state = _build_home_prediction_constraint_state(context)
    llm_context = {
        **context,
        "decision_constraints": _serialize_home_prediction_constraint_state(constraint_state),
    }

    question = (
        "Choose the single best next action for this paper portfolio. "
        "Use recommendation.actions only to indicate ticker + action intent. "
        "Do not include share quantities. "
        "Anchor the recommendation in swing-trade logic for the holding_horizon_days policy and provided company analysis/memory context. "
        "Make key_factors_used evidence-specific: at least 2 factors must include a ticker and concrete evidence, use dates when possible, "
        "and avoid generic factor labels unless no material catalyst exists. "
        "If no material company/news/report/insider catalyst exists, say that explicitly in key_factors_used. "
        "Compare against obvious alternatives and keep the output concise. "
        "Return JSON only that matches the required schema."
    )

    try:
        llm = _call_llm_with_context(
            scope="home_prediction",
            context=llm_context,
            question=question,
            history=history or [],
            response_format=_home_prediction_response_format(),
        )
        enforced_plan = _build_enforced_plan_from_llm(context, constraint_state, llm["answer"])
        stock_memory_by_ticker = update_stock_memory_from_prediction(
            user,
            companies,
            target_currency,
            enforced_plan,
            existing_memories_by_ticker=context.get("stock_memory_by_ticker"),
        )
        response_context = {
            **llm_context,
            "stock_memory_by_ticker": stock_memory_by_ticker,
            "enforced_plan": enforced_plan,
        }
        prediction_payload = _merge_llm_prediction_with_plan(llm["answer"], enforced_plan)
        return {
            "answer": _prediction_payload_to_text(prediction_payload),
            "prediction": prediction_payload,
            "context": response_context,
            "disclaimer": SIMULATION_DISCLAIMER,
            "mode": llm["mode"],
            "model": llm.get("model"),
        }
    except OpenAIChatError as exc:
        logger.warning("Home prediction LLM unavailable, returning deterministic fallback: %s", exc)

    fallback_plan = _build_precise_home_prediction_plan(context)
    stock_memory_by_ticker = update_stock_memory_from_prediction(
        user,
        companies,
        target_currency,
        fallback_plan,
        existing_memories_by_ticker=context.get("stock_memory_by_ticker"),
    )
    response_context = {
        **llm_context,
        "stock_memory_by_ticker": stock_memory_by_ticker,
        "enforced_plan": fallback_plan,
    }
    prediction_payload = _build_prediction_response_from_plan(fallback_plan)
    return {
        "answer": _prediction_payload_to_text(prediction_payload),
        "prediction": prediction_payload,
        "context": response_context,
        "disclaimer": SIMULATION_DISCLAIMER,
        "mode": "engine",
        "model": None,
    }

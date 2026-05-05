"""Build the compact context sent to Prediction AI.

This file is intentionally the readable assembly layer. Detailed fetching and
field shaping lives in `prediction_ai/inputs/*`.
"""

from ai_chat.services.prediction_ai.inputs.company_news import shape_latest_news, top_company_events
from ai_chat.services.prediction_ai.inputs.global_news import shape_global_news
from ai_chat.services.prediction_ai.inputs.insider_trades import shape_insider_trades
from ai_chat.services.prediction_ai.inputs.numbers import (
    fetch_portfolio_snapshot,
    fetch_recent_watchlist_additions,
    fetch_stock_memory_snapshot,
    fetch_watchlist_snapshot,
    holdings_by_ticker,
    shape_market_context,
    shape_position,
    stock_rows_by_ticker,
)
from ai_chat.services.prediction_ai.inputs.overview import (
    build_fresh_evidence_from_summary,
    build_overview_memory_from_summary,
    build_watch_triggers,
    load_company_summaries_for_prediction,
    load_scenario_memories_for_prediction,
    shape_static_overview,
)
from ai_chat.services.prediction_ai.inputs.reports import shape_fundamental_snapshot, shape_latest_report

DEFAULT_HOLDING_DAYS_MIN = 5
DEFAULT_HOLDING_DAYS_MAX = 20


def _ticker(company):
    return str(getattr(company, "ticker", "") or "").strip().upper()


def _as_text(value, *, max_chars=None):
    text = str(value or "").strip()
    if max_chars and len(text) > max_chars:
        return text[: max_chars - 3].rstrip() + "..."
    return text


def _as_list(value):
    return value if isinstance(value, list) else []


def _build_stock_packet(company, *, stock, portfolio, holding, static_memory, fresh_evidence, memory, scenario_memory):
    """Combine stock inputs in the order the LLM should evaluate them.

    The LLM sees JSON in insertion order. Keep action-critical fields first:
    owned position, current market state, then fresh evidence. Slower/static
    memory comes later as background.
    """
    return {
        "ticker": _ticker(company),
        "current_position": shape_position(holding, portfolio),
        "market_context": shape_market_context(stock or {}),
        "fresh_events": {
            "important_company_news": top_company_events(fresh_evidence.get("latest_material_company_events")),
            "latest_news": shape_latest_news(stock or {}),
            "latest_report": shape_latest_report(stock or {}),
            "insider_trades": shape_insider_trades(stock or {}),
            "relevant_global_news": shape_global_news(fresh_evidence.get("latest_material_macro_events")),
            "causal_price_windows": _as_list(fresh_evidence.get("latest_causal_analysis"))[:2],
        },
        "fundamental_snapshot": shape_fundamental_snapshot(stock or {}),
        "scenario_memory": scenario_memory if isinstance(scenario_memory, dict) else {},
        "static_overview": shape_static_overview(company, static_memory),
        "rolling_thesis": {
            "state": fresh_evidence.get("thesis_state") or "uncertain",
            "summary": _as_text(fresh_evidence.get("thesis_summary"), max_chars=520),
            "what_changed": _as_list(fresh_evidence.get("what_changed"))[:4],
            "watch_triggers": build_watch_triggers(fresh_evidence, static_memory),
        },
        "previous_stock_memory": {
            "last_action": (memory or {}).get("last_decision_type"),
            "summary": _as_text((memory or {}).get("thesis_evolution_summary"), max_chars=360),
        },
    }


def _build_previous_prediction_thesis(stock_memory_by_ticker):
    """Build a compact portfolio-level memory view from per-stock memory."""
    memories = [row for row in (stock_memory_by_ticker or {}).values() if isinstance(row, dict)]
    actions = [row.get("last_decision_type") for row in memories if row.get("last_decision_type")]
    unique_actions = sorted(set(actions))
    summaries = [
        _as_text(row.get("thesis_evolution_summary"), max_chars=220)
        for row in memories
        if row.get("thesis_evolution_summary")
    ][:3]
    triggers = []
    for row in memories:
        for item in _as_list(row.get("latest_decision_supporting_news")):
            if isinstance(item, dict):
                text = _as_text(item.get("title") or item.get("impact_summary") or item.get("summary"), max_chars=120)
            else:
                text = _as_text(item, max_chars=120)
            if text:
                triggers.append(text)
            if len(triggers) >= 5:
                break
        if len(triggers) >= 5:
            break
    return {
        "last_action": unique_actions[0] if len(unique_actions) == 1 else ("mixed" if unique_actions else None),
        "summary": " | ".join(summaries),
        "portfolio_watch_triggers": triggers,
    }


def build_prediction_context(user, companies, target_currency):
    """Build the final Prediction AI context.

    This is the backend data step before the LLM decides. It combines:
    portfolio state, latest numbers, static stock overview memory, fresh
    evidence, and previous user stock memory.
    """
    home_context = fetch_watchlist_snapshot(
        companies,
        target_currency,
        fast_mode=False,
        force_refresh=True,
    )
    portfolio_snapshot = fetch_portfolio_snapshot(user, transaction_limit=20)
    portfolio = portfolio_snapshot.get("portfolio", {})
    stock_memory_by_ticker = fetch_stock_memory_snapshot(
        user,
        companies,
        target_currency,
        fast_mode=True,
    )
    company_analysis_by_ticker = load_company_summaries_for_prediction(
        companies,
        target_currency,
        check_latest_news=True,
    )
    scenario_memory_by_ticker = load_scenario_memories_for_prediction(companies, target_currency)

    stocks_by_ticker = stock_rows_by_ticker(home_context.get("stocks", []))
    positions_by_ticker = holdings_by_ticker(portfolio)
    stocks = []

    for company in companies:
        ticker = _ticker(company)
        serialized = company_analysis_by_ticker.get(ticker) or {}
        static_memory = build_overview_memory_from_summary(serialized)
        fresh_evidence = build_fresh_evidence_from_summary(serialized)
        stocks.append(
            _build_stock_packet(
                company,
                stock=stocks_by_ticker.get(ticker) or {},
                portfolio=portfolio,
                holding=positions_by_ticker.get(ticker),
                static_memory=static_memory,
                fresh_evidence=fresh_evidence,
                memory=stock_memory_by_ticker.get(ticker) or {},
                scenario_memory=scenario_memory_by_ticker.get(ticker) or {},
            )
        )

    return {
        "portfolio": {
            "available_cash": portfolio.get("available_cash"),
            "total_value": portfolio.get("total_equity") or portfolio.get("total_value"),
            "currency": portfolio.get("currency") or target_currency,
            "current_holdings": portfolio.get("holdings", []),
        },
        "policy": {
            "paper_only": True,
            "virtual_budget_only": True,
            "not_real_trading": True,
            "style": "swing_trading",
            "holding_horizon_days": {
                "min": DEFAULT_HOLDING_DAYS_MIN,
                "max": DEFAULT_HOLDING_DAYS_MAX,
            },
        },
        "stocks": stocks,
        "previous_prediction_thesis": _build_previous_prediction_thesis(stock_memory_by_ticker),
        "recent_watchlist_additions": fetch_recent_watchlist_additions(user, companies),
        "generated_at": home_context.get("generated_at"),
    }


def add_constraints_to_context(context, serialized_constraints):
    """Return context with hard constraints nested under portfolio for LLM visibility."""
    original_portfolio = dict((context or {}).get("portfolio") or {})
    portfolio = {
        "available_cash": original_portfolio.get("available_cash"),
        "total_value": original_portfolio.get("total_value"),
        "currency": original_portfolio.get("currency"),
        "current_holdings": original_portfolio.get("current_holdings", []),
        "constraints": {
            "whole_share_only": serialized_constraints.get("whole_share_only"),
            "reserve_cash_required": serialized_constraints.get("reserve_cash_required"),
            "max_single_position_pct": serialized_constraints.get("max_single_position_pct"),
            "investable_cash_after_reserve": serialized_constraints.get("investable_cash_after_reserve"),
        },
    }
    return {**context, "portfolio": portfolio}


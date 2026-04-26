"""Compatibility facade for public AI service imports.

The real implementations live in:
- ai_chat.services.stock_ai.service
- ai_chat.services.home_ai.service
- ai_chat.services.prediction_ai.service

Keep this file small so it does not become a second hidden AI architecture.
"""

from stocks.services.ai_context import build_home_ai_context, build_stock_ai_context
from users.portfolio import build_portfolio_summary, fetch_trade_transaction_page

from ai_chat.services.stock_overview_ai import (
    get_company_analysis_summary_for_prediction,
    serialize_company_analysis_summary,
)
from ai_chat.services.home_ai.service import _call_home_llm
from ai_chat.services.ai_common.openai_client import OpenAIChatError
from ai_chat.services.prediction_ai.context import build_prediction_context
from ai_chat.services.prediction_ai.enforce import build_constraint_state, enforce_llm_recommendation
from ai_chat.services.prediction_ai.llm import run_prediction_llm_decision
from ai_chat.services.prediction_ai.render import PREDICTION_FAILED_MESSAGE, SIMULATION_DISCLAIMER
from ai_chat.services.prediction_ai.service import build_home_prediction_answer
from ai_chat.services.stock_ai.service import _call_stock_llm
from ai_chat.services.prediction_ai.store import ensure_stock_memory_for_watchlist, update_stock_memory_from_prediction

AI_UNAVAILABLE_MESSAGE = "AI is temporarily unavailable. Please try again shortly."


def _build_home_prediction_context(user, companies, target_currency):
    """Compatibility wrapper for tests/old imports."""
    return build_prediction_context(user, companies, target_currency)


def _build_precise_home_prediction_plan(context):
    """Compatibility wrapper: enforce an explicit LLM-style hold decision.

    This is not used as a runtime fallback. It only exists for old test/import
    points that ask for a deterministic enforcement result directly.
    """
    state = build_constraint_state(context)
    return enforce_llm_recommendation(
        {"recommendation": {"action_type": "hold", "actions": []}},
        state,
    )


def _call_llm_with_context(*, scope, context, question, history, response_format=None):
    """Compatibility wrapper for older patch points."""
    _ = (question, response_format)
    if scope == "stock":
        return _call_stock_llm(context, question, history)
    if scope == "home":
        return _call_home_llm(context, question, history)
    if scope != "home_prediction":
        raise OpenAIChatError(f"Unsupported AI scope: {scope}")
    decision = run_prediction_llm_decision(context, history=history)
    return {
        "answer": decision.get("raw_text", ""),
        "mode": decision.get("mode", "llm"),
        "model": decision.get("model"),
    }


def build_stock_ai_answer(company, question, target_currency, history=None):
    """Compatibility wrapper for stock-page AI."""
    context = build_stock_ai_context(company, target_currency)
    try:
        llm = _call_llm_with_context(scope="stock", context=context, question=question, history=history or [])
        return {
            "answer": llm["answer"],
            "context": context,
            "disclaimer": SIMULATION_DISCLAIMER,
            "mode": llm["mode"],
            "model": llm.get("model"),
        }
    except OpenAIChatError:
        return {
            "answer": AI_UNAVAILABLE_MESSAGE,
            "context": context,
            "disclaimer": SIMULATION_DISCLAIMER,
            "mode": "unavailable",
            "model": None,
        }


def build_home_ai_answer(companies, question, target_currency, history=None):
    """Compatibility wrapper for home-page chat AI."""
    context = build_home_ai_context(companies, target_currency)
    try:
        llm = _call_llm_with_context(scope="home", context=context, question=question, history=history or [])
        return {
            "answer": llm["answer"],
            "context": context,
            "disclaimer": SIMULATION_DISCLAIMER,
            "mode": llm["mode"],
            "model": llm.get("model"),
        }
    except OpenAIChatError:
        return {
            "answer": AI_UNAVAILABLE_MESSAGE,
            "context": context,
            "disclaimer": SIMULATION_DISCLAIMER,
            "mode": "unavailable",
            "model": None,
        }


__all__ = [
    "OpenAIChatError",
    "PREDICTION_FAILED_MESSAGE",
    "SIMULATION_DISCLAIMER",
    "_build_home_prediction_context",
    "_build_precise_home_prediction_plan",
    "_call_llm_with_context",
    "build_home_ai_answer",
    "build_home_prediction_answer",
    "build_home_ai_context",
    "build_portfolio_summary",
    "build_stock_ai_answer",
    "build_stock_ai_context",
    "ensure_stock_memory_for_watchlist",
    "fetch_trade_transaction_page",
    "get_company_analysis_summary_for_prediction",
    "serialize_company_analysis_summary",
    "update_stock_memory_from_prediction",
]

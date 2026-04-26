"""Stock page AI mode.

Flow: gather one-stock context -> call LLM -> render answer. No prediction
logic and no portfolio enforcement live here.
"""

import json
import logging

from ai_chat.services.ai_common.openai_client import OpenAIChatError, openai_chat_completion
from ai_chat.services.ai_common.text import sanitize_chat_history

from .context import build_stock_context
from .prompts import stock_system_prompt
from .render import AI_UNAVAILABLE_MESSAGE, build_stock_response

logger = logging.getLogger(__name__)


def _build_stock_messages(context, question, history):
    context_json = json.dumps(context, ensure_ascii=False, separators=(",", ":"))
    messages = [
        {"role": "system", "content": stock_system_prompt()},
        {"role": "system", "content": f"Context JSON:\n{context_json}"},
    ]
    messages.extend(sanitize_chat_history(history))
    messages.append({"role": "user", "content": question})
    return messages


def _call_stock_llm(context, question, history):
    """Call the LLM for a single-stock chat answer."""
    result = openai_chat_completion(_build_stock_messages(context, question, history), temperature=0.2)
    return {"answer": result.get("answer", ""), "mode": "llm", "model": result.get("model")}


def build_stock_ai_answer(company, question, target_currency, history=None):
    """Return the Stock page AI response payload."""
    context = build_stock_context(company, target_currency)
    try:
        llm = _call_stock_llm(context, question, history or [])
        return build_stock_response(
            answer=llm["answer"],
            context=context,
            mode=llm["mode"],
            model=llm.get("model"),
        )
    except OpenAIChatError as exc:
        logger.warning("Stock AI unavailable for %s: %s", company.ticker, exc)
    return build_stock_response(answer=AI_UNAVAILABLE_MESSAGE, context=context, mode="unavailable", model=None)


__all__ = ["build_stock_ai_answer", "_call_stock_llm"]


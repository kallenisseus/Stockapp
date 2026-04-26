"""Home page AI mode.

Flow: gather homepage context -> call LLM -> render answer. This is separate
from prediction and does not choose portfolio actions.
"""

import json
import logging

from ai_chat.services.ai_common.openai_client import OpenAIChatError, openai_chat_completion
from ai_chat.services.ai_common.text import sanitize_chat_history

from .context import build_home_context
from .prompts import home_system_prompt
from .render import AI_UNAVAILABLE_MESSAGE, build_home_response

logger = logging.getLogger(__name__)


def _build_home_messages(context, question, history):
    context_json = json.dumps(context, ensure_ascii=False, separators=(",", ":"))
    messages = [
        {"role": "system", "content": home_system_prompt()},
        {"role": "system", "content": f"Context JSON:\n{context_json}"},
    ]
    messages.extend(sanitize_chat_history(history))
    messages.append({"role": "user", "content": question})
    return messages


def _call_home_llm(context, question, history):
    """Call the LLM for a homepage chat answer."""
    result = openai_chat_completion(_build_home_messages(context, question, history), temperature=0.2)
    return {"answer": result.get("answer", ""), "mode": "llm", "model": result.get("model")}


def build_home_ai_answer(companies, question, target_currency, history=None):
    """Return the Home page AI response payload."""
    context = build_home_context(companies, target_currency)
    try:
        llm = _call_home_llm(context, question, history or [])
        return build_home_response(
            answer=llm["answer"],
            context=context,
            mode=llm["mode"],
            model=llm.get("model"),
        )
    except OpenAIChatError as exc:
        logger.warning("Home AI unavailable: %s", exc)
    return build_home_response(answer=AI_UNAVAILABLE_MESSAGE, context=context, mode="unavailable", model=None)


__all__ = ["build_home_ai_answer", "_call_home_llm"]


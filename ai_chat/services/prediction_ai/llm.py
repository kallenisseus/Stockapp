"""Prediction LLM prompt, schema, call, and parsing."""

import json

from ai_chat.services.ai_common.openai_client import OpenAIChatError, openai_chat_completion
from ai_chat.services.ai_common.text import sanitize_chat_history

from .prompts import prediction_system_prompt, prediction_user_task_prompt


def prediction_response_format():
    """Strict schema for the compact prediction decision."""
    return {
        "type": "json_schema",
        "json_schema": {
            "name": "home_prediction_recommendation",
            "strict": True,
            "schema": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "recommendation": {
                        "type": "object",
                        "additionalProperties": False,
                        "properties": {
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
                            "summary": {"type": "string"},
                            "why_this_action": {"type": "string"},
                            "why_not_the_alternatives": {"type": "string"},
                            "key_evidence": {
                                "type": "array",
                                "items": {"type": "string"},
                                "maxItems": 6,
                            },
                            "main_risk": {"type": "string"},
                            "what_would_change_my_view": {
                                "type": "array",
                                "items": {"type": "string"},
                                "maxItems": 6,
                            },
                        },
                        "required": [
                            "action_type",
                            "actions",
                            "summary",
                            "why_this_action",
                            "why_not_the_alternatives",
                            "key_evidence",
                            "main_risk",
                            "what_would_change_my_view",
                        ],
                    },
                    "new_prediction_thesis": {
                        "type": "object",
                        "additionalProperties": False,
                        "properties": {
                            "state": {"type": "string"},
                            "summary": {"type": "string"},
                            "portfolio_watch_triggers": {
                                "type": "array",
                                "items": {"type": "string"},
                                "maxItems": 6,
                            },
                        },
                        "required": ["state", "summary", "portfolio_watch_triggers"],
                    },
                    "cross_stock_comparison": {
                        "type": "object",
                        "additionalProperties": False,
                        "properties": {
                            "best_risk_reward": {"type": "string"},
                            "strongest_fundamentals": {"type": "string"},
                            "most_speculative": {"type": "string"},
                            "most_overvalued": {"type": "string"},
                            "most_near_term_catalyst": {"type": "string"},
                            "ranking": {
                                "type": "array",
                                "maxItems": 12,
                                "items": {
                                    "type": "object",
                                    "additionalProperties": False,
                                    "properties": {
                                        "ticker": {"type": "string"},
                                        "rank": {"type": "integer"},
                                        "reason": {"type": "string"},
                                    },
                                    "required": ["ticker", "rank", "reason"],
                                },
                            },
                        },
                        "required": [
                            "best_risk_reward",
                            "strongest_fundamentals",
                            "most_speculative",
                            "most_overvalued",
                            "most_near_term_catalyst",
                            "ranking",
                        ],
                    },
                    "per_stock_thesis_updates": {
                        "type": "array",
                        "maxItems": 12,
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "properties": {
                                "ticker": {"type": "string"},
                                "state": {"type": "string"},
                                "summary": {"type": "string"},
                                "watch_triggers": {
                                    "type": "array",
                                    "items": {"type": "string"},
                                    "maxItems": 5,
                                },
                            },
                            "required": ["ticker", "state", "summary", "watch_triggers"],
                        },
                    },
                },
                "required": [
                    "recommendation",
                    "cross_stock_comparison",
                    "new_prediction_thesis",
                    "per_stock_thesis_updates",
                ],
            },
        },
    }


def _extract_json_object(raw_text):
    text = str(raw_text or "").strip()
    if not text:
        return None
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        pass

    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return None
    try:
        parsed = json.loads(text[start : end + 1])
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


def build_prediction_messages(context, history):
    """Build prediction LLM messages with context JSON embedded."""
    context_json = json.dumps(context, ensure_ascii=False, separators=(",", ":"))
    messages = [
        {"role": "system", "content": prediction_system_prompt()},
        {"role": "system", "content": f"Context JSON:\n{context_json}"},
    ]
    messages.extend(sanitize_chat_history(history))
    messages.append({"role": "user", "content": prediction_user_task_prompt()})
    return messages


def run_prediction_llm_decision(context, history=None):
    """Run Prediction AI and return parsed structured decision payload."""
    messages = build_prediction_messages(context, history or [])
    result = openai_chat_completion(
        messages,
        temperature=0.2,
        response_format=prediction_response_format(),
    )
    parsed = _extract_json_object(result.get("answer"))
    if not isinstance(parsed, dict):
        raise OpenAIChatError("Prediction LLM returned invalid structured payload.")
    return {
        "raw_text": result.get("answer"),
        "parsed": parsed,
        "model": result.get("model"),
        "mode": "llm",
    }


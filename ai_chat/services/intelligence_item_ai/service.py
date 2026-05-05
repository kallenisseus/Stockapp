"""LLM execution for compact summaries on stored company intelligence rows."""

import json
import logging

from ai_chat.services.ai_common.openai_client import OpenAIChatError, openai_chat_completion

from .prompts import (
    ITEM_SUMMARY_SCHEMA,
    build_item_summary_prompt,
    item_summary_system_prompt,
    response_format,
)

logger = logging.getLogger(__name__)

VALID_DIRECTIONS = {"positive", "negative", "mixed", "neutral", "uncertain"}
VALID_HORIZON_RELEVANCE = {"high", "medium", "low", "uncertain"}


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
    except Exception:
        return None
    return parsed if isinstance(parsed, dict) else None


def _clean_text(value, *, max_len=800):
    text = str(value or "").strip()
    if len(text) <= max_len:
        return text
    return text[: max_len - 3].rstrip() + "..."


def _normalize_payload(payload):
    row = payload if isinstance(payload, dict) else {}
    summary = _clean_text(row.get("summary"), max_len=420)
    why_it_matters = _clean_text(row.get("why_it_matters"), max_len=420)
    direction = str(row.get("direction") or "").strip().lower()
    relevance = str(row.get("horizon_relevance_5_20d") or "").strip().lower()
    if direction not in VALID_DIRECTIONS:
        direction = "uncertain"
    if relevance not in VALID_HORIZON_RELEVANCE:
        relevance = "uncertain"
    if not summary or not why_it_matters:
        raise OpenAIChatError("Intelligence item summary response missed required text fields.")
    return {
        "summary": summary,
        "why_it_matters": why_it_matters,
        "direction": direction,
        "horizon_relevance_5_20d": relevance,
    }


def build_intelligence_item_summary_payload(row):
    """Ask the LLM for reusable summary fields for one stored intelligence row."""
    logger.info("Company intelligence item summary start for %s %s", row.company.ticker, row.url)
    messages = [
        {"role": "system", "content": item_summary_system_prompt()},
        {"role": "user", "content": build_item_summary_prompt(row)},
    ]
    response = openai_chat_completion(
        messages,
        temperature=0.1,
        response_format=response_format("company_intelligence_item_summary", ITEM_SUMMARY_SCHEMA),
    )
    parsed = _extract_json_object(response["answer"])
    if not isinstance(parsed, dict):
        raise OpenAIChatError("Intelligence item summary response was not valid JSON.")
    normalized = _normalize_payload(parsed)
    logger.info("Company intelligence item summary done for %s %s", row.company.ticker, row.url)
    return normalized

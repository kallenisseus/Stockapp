"""Public Stock Scenario AI service."""

import json
import logging

from ai_chat.models import CompanyScenarioSummary
from ai_chat.services.ai_common.openai_client import OpenAIChatError, openai_chat_completion

from .context import build_company_scenario_context, latest_scenario_evidence_updated_at
from .prompts import SCENARIO_SCHEMA, build_scenario_prompt, response_format, scenario_system_prompt
from .store import save_company_scenario_summary

logger = logging.getLogger(__name__)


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


def _clean_text(value, max_len=600):
    text = str(value or "").strip()
    if len(text) <= max_len:
        return text
    return text[: max_len - 3].rstrip() + "..."


def _clean_list(values, *, max_items=8, max_len=180):
    out = []
    seen = set()
    for value in values if isinstance(values, list) else []:
        text = _clean_text(value, max_len=max_len)
        if not text:
            continue
        key = text.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(text)
        if len(out) >= max_items:
            break
    return out


def _normalize_case(value):
    row = value if isinstance(value, dict) else {}
    return {
        "summary": _clean_text(row.get("summary"), max_len=520),
        "drivers": _clean_list(row.get("drivers"), max_items=6),
        "valuation_view": _clean_text(row.get("valuation_view"), max_len=360),
    }


def _normalize_payload(payload):
    row = payload if isinstance(payload, dict) else {}
    return {
        "bull_case": _normalize_case(row.get("bull_case")),
        "base_case": _normalize_case(row.get("base_case")),
        "bear_case": _normalize_case(row.get("bear_case")),
        "key_variables": _clean_list(row.get("key_variables"), max_items=8),
        "watch_triggers": _clean_list(row.get("watch_triggers"), max_items=8),
    }


def _scenario_is_current(summary, latest_evidence_at):
    if not summary or not summary.generated_at:
        return False
    if latest_evidence_at is None:
        return True
    return summary.generated_at >= latest_evidence_at


def ensure_company_scenario_summary(company, target_currency, *, force_rebuild=False):
    """Return saved bull/base/bear scenario memory, generating it when missing/stale."""
    existing = CompanyScenarioSummary.objects.filter(company=company).first()
    latest_evidence_at = latest_scenario_evidence_updated_at(company)
    if not force_rebuild and _scenario_is_current(existing, latest_evidence_at):
        return existing

    context = build_company_scenario_context(company, target_currency)
    try:
        response = openai_chat_completion(
            [
                {"role": "system", "content": scenario_system_prompt()},
                {"role": "user", "content": build_scenario_prompt(context)},
            ],
            temperature=0.1,
            response_format=response_format("stock_scenario_memory", SCENARIO_SCHEMA),
        )
    except Exception as exc:
        message = f"Stock scenario AI failed for {company.ticker}: {exc}"
        logger.warning(message)
        raise OpenAIChatError(message) from exc

    parsed = _extract_json_object(response.get("answer"))
    if not isinstance(parsed, dict):
        raise OpenAIChatError(f"Stock scenario AI failed for {company.ticker}: invalid JSON")
    normalized = _normalize_payload(parsed)
    return save_company_scenario_summary(
        company,
        context,
        normalized,
        raw_response=response.get("answer"),
        model_name=response.get("model"),
    )

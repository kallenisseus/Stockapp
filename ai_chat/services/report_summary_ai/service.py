"""LLM execution for Report Summary AI."""

import json
import logging

from ai_chat.services.ai_common.openai_client import OpenAIChatError, openai_chat_completion

from .extract import MAX_REPORT_EXCERPT_CHARS, clean_report_text, fetch_report_text, unique_text_items
from .prompts import (
    CURRENT_REPORT_SUMMARY_SCHEMA_VERSION,
    REPORT_SUMMARY_SCHEMA,
    build_report_summary_prompt,
    report_summary_system_prompt,
    response_format,
)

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


def _build_why_it_matters(summary):
    bullets = []
    if summary.get("guidance"):
        bullets.append(summary["guidance"])
    if summary.get("revenue_growth"):
        bullets.append(summary["revenue_growth"])
    if summary.get("ebit_margin"):
        bullets.append(summary["ebit_margin"])
    bullets.extend(summary.get("red_flags") or [])
    if not bullets and summary.get("summary"):
        bullets.append(summary["summary"])
    return unique_text_items(bullets, max_items=5, max_len=220)


def _normalize_special_situations(values):
    out = []
    for value in values if isinstance(values, list) else []:
        if not isinstance(value, dict):
            continue
        key_terms = []
        for term in value.get("key_terms") if isinstance(value.get("key_terms"), list) else []:
            if not isinstance(term, dict):
                continue
            name = clean_report_text(term.get("name"), max_len=80)
            term_value = clean_report_text(term.get("value"), max_len=180)
            if name or term_value:
                key_terms.append({"name": name, "value": term_value})
            if len(key_terms) >= 12:
                break
        situation = {
            "type": clean_report_text(value.get("type"), max_len=80) or "other",
            "summary": clean_report_text(value.get("summary"), max_len=260),
            "why_it_matters": clean_report_text(value.get("why_it_matters"), max_len=260),
            "key_terms": key_terms,
            "risk_or_opportunity": clean_report_text(value.get("risk_or_opportunity"), max_len=260),
        }
        if situation["summary"] or situation["why_it_matters"] or situation["key_terms"]:
            out.append(situation)
        if len(out) >= 3:
            break
    return out


def _normalize_summary(payload, row):
    summary = payload if isinstance(payload, dict) else {}
    normalized = {
        "schema_version": CURRENT_REPORT_SUMMARY_SCHEMA_VERSION,
        "summary": clean_report_text(summary.get("summary"), max_len=420),
        "period": clean_report_text(summary.get("period"), max_len=120),
        "revenue": clean_report_text(summary.get("revenue"), max_len=160),
        "revenue_growth": clean_report_text(summary.get("revenue_growth"), max_len=220),
        "gross_margin": clean_report_text(summary.get("gross_margin"), max_len=160),
        "ebit": clean_report_text(summary.get("ebit"), max_len=160),
        "ebit_margin": clean_report_text(summary.get("ebit_margin"), max_len=220),
        "net_income": clean_report_text(summary.get("net_income"), max_len=160),
        "eps": clean_report_text(summary.get("eps"), max_len=160),
        "cash": clean_report_text(summary.get("cash"), max_len=160),
        "debt": clean_report_text(summary.get("debt"), max_len=160),
        "free_cash_flow": clean_report_text(summary.get("free_cash_flow"), max_len=160),
        "guidance": clean_report_text(summary.get("guidance"), max_len=260),
        "capex": clean_report_text(summary.get("capex"), max_len=160),
        "order_backlog": clean_report_text(summary.get("order_backlog"), max_len=180),
        "customer_concentration": clean_report_text(summary.get("customer_concentration"), max_len=220),
        "management_tone": clean_report_text(summary.get("management_tone"), max_len=80),
        "red_flags": unique_text_items(summary.get("red_flags"), max_items=6),
        "why_it_matters_5_20d": unique_text_items(summary.get("why_it_matters_5_20d"), max_items=5),
        "why_it_matters_long_term": unique_text_items(summary.get("why_it_matters_long_term"), max_items=5),
        "special_situations": _normalize_special_situations(summary.get("special_situations")),
    }
    if not normalized["summary"]:
        normalized["summary"] = f"No structured report summary was generated for {row.title}."
    if not normalized["why_it_matters_5_20d"]:
        normalized["why_it_matters_5_20d"] = _build_why_it_matters(normalized)
    return normalized


def _run_llm_report_summary(row, extracted_text):
    messages = [
        {"role": "system", "content": report_summary_system_prompt()},
        {"role": "user", "content": build_report_summary_prompt(row, extracted_text)},
    ]
    response = openai_chat_completion(
        messages,
        temperature=0.1,
        response_format=response_format("report_summary", REPORT_SUMMARY_SCHEMA),
    )
    parsed = _extract_json_object(response["answer"])
    if not isinstance(parsed, dict):
        raise OpenAIChatError("Report summary response was not valid JSON.")
    return parsed


def build_report_summary_payload(row):
    """Fetch a report, ask the LLM for a structured summary, and return unsaved fields."""
    logger.info("Report summary start for %s %s (%s)", row.company.ticker, row.title, row.url)
    extracted_text = fetch_report_text(row)
    excerpt = clean_report_text(extracted_text, max_len=MAX_REPORT_EXCERPT_CHARS)
    if not extracted_text:
        message = f"Report summary AI failed for {row.url}: no extractable report text."
        logger.warning(message)
        raise OpenAIChatError(message)

    try:
        payload = _run_llm_report_summary(row, extracted_text)
    except Exception as exc:
        message = f"Report summary AI failed for {row.url}: {exc}"
        logger.warning(message)
        raise OpenAIChatError(message) from exc

    logger.info("Report summary done for %s %s", row.company.ticker, row.url)
    return {
        "excerpt": excerpt,
        "summary": _normalize_summary(payload, row),
    }

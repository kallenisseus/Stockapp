"""Prediction input: static stock overview memory and rolling evidence."""

import logging
import re
import time

from ai_chat.services.stock_overview_ai.service import (
    ensure_company_analysis_summary,
    get_company_analysis_summary_for_prediction,
)
from ai_chat.services.stock_overview_ai.context import fetch_company_intelligence
from ai_chat.services.stock_overview_ai.store import serialize_company_analysis_summary
from ai_chat.services.stock_scenario_ai.service import ensure_company_scenario_summary
from ai_chat.services.stock_scenario_ai.store import serialize_company_scenario_summary

logger = logging.getLogger(__name__)

MAX_KEYWORDS = 8
STOPWORDS = {
    "about",
    "after",
    "also",
    "and",
    "are",
    "business",
    "company",
    "from",
    "has",
    "have",
    "into",
    "its",
    "market",
    "markets",
    "more",
    "over",
    "that",
    "the",
    "their",
    "this",
    "through",
    "with",
}


def _as_text(value, *, max_chars=None):
    text = str(value or "").strip()
    if max_chars and len(text) > max_chars:
        return text[: max_chars - 3].rstrip() + "..."
    return text


def _as_list(value):
    return value if isinstance(value, list) else []


def keywords_from_text(*parts, max_items=MAX_KEYWORDS):
    """Derive readable fallback keywords when older rows lack stored keywords."""
    text = " ".join(str(part or "") for part in parts)
    tokens = []
    seen = set()
    for token in re.findall(r"[A-Za-z][A-Za-z0-9+-]{2,}", text):
        lowered = token.lower()
        if lowered in STOPWORDS or lowered in seen:
            continue
        seen.add(lowered)
        tokens.append(token)
        if len(tokens) >= max_items:
            break
    return tokens


def load_company_summaries_for_prediction(companies, target_currency, *, check_latest_news=False):
    """Load serialized stock overview memory for prediction.

    If `check_latest_news=True`, prediction explicitly checks for fresh company
    intelligence before asking the stock-overview AI to update stored memory.
    """
    summaries_by_ticker = {}
    started_at = time.monotonic()
    logger.info(
        "Prediction summary load start for %s ticker(s) (check_latest_news=%s)",
        len(companies),
        check_latest_news,
    )
    for company in companies:
        summary = None
        if check_latest_news:
            ticker_started_at = time.monotonic()
            logger.info("Prediction ticker refresh start for %s", company.ticker)
            try:
                fetch_company_intelligence(company, force=False, force_report_summaries=False)
            except Exception as exc:
                logger.warning(
                    "Prediction-time company intelligence fetch failed for %s: %s",
                    company.ticker,
                    exc,
                )
            try:
                summary = ensure_company_analysis_summary(company, target_currency)
            except Exception as exc:
                logger.warning(
                    "Prediction-time stock overview failed for %s; trying stored overview: %s",
                    company.ticker,
                    exc,
                )
                try:
                    summary = get_company_analysis_summary_for_prediction(company, target_currency)
                except Exception as stored_exc:
                    logger.warning(
                        "Stock overview failed for %s; no stored summary available: %s",
                        company.ticker,
                        stored_exc,
                    )
            logger.info(
                "Prediction ticker refresh done for %s in %.2fs",
                company.ticker,
                time.monotonic() - ticker_started_at,
            )
        else:
            try:
                summary = get_company_analysis_summary_for_prediction(company, target_currency)
            except Exception as exc:
                logger.warning("Stock overview failed for %s; no stored summary available: %s", company.ticker, exc)
        summaries_by_ticker[company.ticker] = serialize_company_analysis_summary(summary) if summary else {}
    logger.info("Prediction summary load done in %.2fs", time.monotonic() - started_at)
    return summaries_by_ticker


def load_scenario_memories_for_prediction(companies, target_currency):
    """Load saved bull/base/bear scenario memory, generating missing/stale rows."""
    scenarios_by_ticker = {}
    for company in companies:
        try:
            summary = ensure_company_scenario_summary(company, target_currency)
            scenarios_by_ticker[company.ticker] = serialize_company_scenario_summary(summary)
        except Exception as exc:
            logger.warning("Stock scenario memory failed for %s; continuing without it: %s", company.ticker, exc)
            scenarios_by_ticker[company.ticker] = {}
    return scenarios_by_ticker


def build_overview_memory_from_summary(serialized_summary):
    """Extract the static baseline overview block from a serialized summary."""
    baseline = serialized_summary.get("baseline", {}) if isinstance(serialized_summary, dict) else {}
    return {
        "company_overview": baseline.get("company_overview", ""),
        "business_model": baseline.get("business_model", ""),
        "business_keywords": baseline.get("business_keywords", []),
        "geography_keywords": baseline.get("geography_keywords", []),
        "risk_keywords": baseline.get("risk_keywords", []),
        "what_usually_moves_the_stock": baseline.get("what_usually_moves_the_stock", []),
        "key_risk_reward_drivers": baseline.get("key_risk_reward_drivers", []),
        "sector_sensitivity": baseline.get("sector_sensitivity", ""),
        "investment_profile": baseline.get("investment_profile", {}),
        "cutoff_date": baseline.get("cutoff_date"),
    }


def build_fresh_evidence_from_summary(serialized_summary):
    """Extract the dynamic rolling evidence block from a serialized summary."""
    rolling = serialized_summary.get("rolling", {}) if isinstance(serialized_summary, dict) else {}
    return {
        "rolling_cutoff_date": rolling.get("cutoff_date"),
        "thesis_summary": rolling.get("thesis_summary", ""),
        "thesis_state": rolling.get("thesis_state", "uncertain"),
        "what_changed": rolling.get("what_changed", []),
        "new_catalysts": rolling.get("new_catalysts", []),
        "new_risks": rolling.get("new_risks", []),
        "most_relevant_evidence": rolling.get("most_relevant_evidence", []),
        "latest_material_company_events": rolling.get("latest_material_company_events", []),
        "latest_material_macro_events": rolling.get("latest_material_macro_events", []),
        "latest_causal_analysis": rolling.get("latest_causal_analysis", []),
    }


def shape_static_overview(company, static_memory):
    """Shape baseline company memory for one stock packet."""
    overview = _as_text(static_memory.get("company_overview"), max_chars=520)
    business_model = _as_text(static_memory.get("business_model"), max_chars=420)
    drivers = _as_list(static_memory.get("what_usually_moves_the_stock"))
    risks = _as_list(static_memory.get("key_risk_reward_drivers"))
    sector = _as_text(static_memory.get("sector_sensitivity"), max_chars=280)
    return {
        "what_company_does": overview,
        "business_model": business_model,
        "business_keywords": _as_list(static_memory.get("business_keywords"))[:MAX_KEYWORDS]
        or keywords_from_text(overview, business_model, getattr(company, "sector", "")),
        "geography_keywords": _as_list(static_memory.get("geography_keywords"))[:5]
        or keywords_from_text(getattr(company, "country", ""), getattr(company, "market", ""), overview, max_items=5),
        "risk_keywords": _as_list(static_memory.get("risk_keywords"))[:MAX_KEYWORDS]
        or keywords_from_text(" ".join(map(str, risks)), sector),
        "what_usually_moves_stock": drivers[:6],
        "key_risks_and_drivers": risks[:6],
        "sector_sensitivity": sector,
        "investment_profile": static_memory.get("investment_profile") if isinstance(static_memory.get("investment_profile"), dict) else {},
    }


def build_watch_triggers(fresh_evidence, static_memory):
    """Build a short watch-trigger list from rolling risks/catalysts and baseline risks."""
    rows = []
    rows.extend(_as_list(fresh_evidence.get("new_risks")))
    rows.extend(_as_list(fresh_evidence.get("new_catalysts")))
    rows.extend(_as_list(static_memory.get("key_risk_reward_drivers")))
    out = []
    seen = set()
    for item in rows:
        text = _as_text(item, max_chars=140)
        if not text:
            continue
        key = text.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(text)
        if len(out) >= 5:
            break
    return out


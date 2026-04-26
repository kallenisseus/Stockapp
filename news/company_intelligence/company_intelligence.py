import json
import logging

from django.core.cache import cache

from stockapp.currency import detect_base_currency
from stocks.history_store import persist_metric_snapshot
from stocks.market_data import sanitized_symbol, yahoo_symbol_for_company

from .common import dedupe_items, normalize_url, sort_items
from .company_profile import build_company_metrics, fetch_ticker_profile
from ai_chat.services.report_summary_ai.store import ensure_report_summaries
from .company_site_scraper import fetch_company_site_updates
from .regulatory_sources import fetch_fi_pdmr_items, fetch_sec_filing_items
from .storage import (
    INTELLIGENCE_CATEGORY_INSIDER,
    INTELLIGENCE_CATEGORY_NEWS,
    INTELLIGENCE_CATEGORY_REPORTS,
    upsert_company_intelligence_items,
)

logger = logging.getLogger(__name__)


def fetch_company_intelligence(company, *, force=False):
    symbol = yahoo_symbol_for_company(company)
    cache_key = f"company_intelligence_v13_{sanitized_symbol(symbol)}"
    if not force:
        cached = cache.get(cache_key)
        if cached is not None:
            logger.info("Company intelligence cache hit for %s", company.ticker)
            ensure_report_summaries(company, cached.get("reports"))
            return cached

    logger.info("Company intelligence fetch start for %s (force=%s)", company.ticker, force)
    profile = fetch_ticker_profile(company)
    persist_metric_snapshot(
        company,
        profile.get("metrics", {}),
        detect_base_currency(company, profile.get("currency")),
    )
    website_url = normalize_url(company.website) or profile.get("website")
    site_updates = fetch_company_site_updates(website_url)
    sec_items = fetch_sec_filing_items(company, profile=profile)
    fi_pdmr_items = fetch_fi_pdmr_items(company, profile=profile)

    payload = {
        "website": website_url,
        "symbol": symbol,
        "overview": profile.get("business_summary") or "",
        "metrics": build_company_metrics(company, profile=profile),
        "reports": sort_items(
            dedupe_items(site_updates["reports"] + sec_items["reports"]),
        ),
        "official_updates": sort_items(
            dedupe_items(site_updates["updates"] + sec_items["updates"]),
        ),
        "insider_items": sort_items(dedupe_items(sec_items["insider"] + fi_pdmr_items)),
        "sources": {
            "website": website_url,
            "feeds": site_updates.get("feeds", []),
            "sec": bool(sec_items["reports"] or sec_items["updates"] or sec_items["insider"]),
            "fi_pdmr": bool(fi_pdmr_items),
        },
    }
    upsert_company_intelligence_items(company, INTELLIGENCE_CATEGORY_REPORTS, payload["reports"])
    upsert_company_intelligence_items(company, INTELLIGENCE_CATEGORY_NEWS, payload["official_updates"])
    upsert_company_intelligence_items(company, INTELLIGENCE_CATEGORY_INSIDER, payload["insider_items"])
    ensure_report_summaries(company, payload["reports"], force=force)

    cache.set(cache_key, payload, timeout=1800)
    logger.info(
        "Company intelligence fetch done for %s (reports=%s, news=%s, insider=%s)",
        company.ticker,
        len(payload["reports"]),
        len(payload["official_updates"]),
        len(payload["insider_items"]),
    )
    return payload


def intelligence_as_json(company):
    return json.dumps(fetch_company_intelligence(company), indent=2)

"""Readable company-intelligence refresh orchestration.

Flow:
1. If this company was checked recently, use DB.
2. Fetch latest external rows from company site, SEC, and FI PDMR.
3. Create only new URLs, with a small date overlap for safety.
4. Generate summaries for newly created rows.
5. Mark the company as checked.
"""

import json
import logging
from datetime import timedelta

from django.utils import timezone

from news.models import CompanyIntelligenceItem
from stockapp.currency import detect_base_currency
from stocks.history_store import persist_metric_snapshot
from stocks.market_data import yahoo_symbol_for_company

from .common import normalize_url
from .company_profile import build_company_metrics, fetch_ticker_profile
from .insider_trades import (
    fetch_pdmr_items,
    insider_items_from_sources,
    summarize_insider_rows,
)
from .news_ai import summarize_news_rows
from .regulatory_sources import fetch_sec_filing_items
from .report_ai import summarize_report_rows
from .reports import report_items_from_sources
from .stock_news import company_news_from_sources, fetch_company_site_intelligence
from .storage import (
    INTELLIGENCE_CATEGORY_INSIDER,
    INTELLIGENCE_CATEGORY_NEWS,
    INTELLIGENCE_CATEGORY_REPORTS,
    create_company_intelligence_items,
    fetch_company_intelligence_page,
    latest_saved_item_dates,
)

logger = logging.getLogger(__name__)

DEFAULT_COMPANY_INTELLIGENCE_REFRESH_TTL = timedelta(minutes=30)
INTELLIGENCE_DATE_OVERLAP_DAYS = 2


def _recently_checked(company, *, ttl):
    checked_at = getattr(company, "last_intelligence_check_at", None)
    return bool(checked_at and (timezone.now() - checked_at) < ttl)


def _mark_checked(company):
    company.last_intelligence_check_at = timezone.now()
    company.save(update_fields=["last_intelligence_check_at"])


def _date_floor(latest_date):
    if latest_date is None:
        return None
    return latest_date - timedelta(days=INTELLIGENCE_DATE_OVERLAP_DAYS)


def _db_payload(company, *, profile=None, website_url=None, symbol=None):
    profile = profile or fetch_ticker_profile(company, allow_network=False)
    website = website_url or normalize_url(company.website) or profile.get("website") or ""
    return {
        "website": website,
        "symbol": symbol or yahoo_symbol_for_company(company),
        "overview": profile.get("business_summary") or "",
        "metrics": build_company_metrics(company, profile=profile),
        "reports": fetch_company_intelligence_page(company, INTELLIGENCE_CATEGORY_REPORTS, limit=30)["items"],
        "official_updates": fetch_company_intelligence_page(company, INTELLIGENCE_CATEGORY_NEWS, limit=30)["items"],
        "insider_items": fetch_company_intelligence_page(company, INTELLIGENCE_CATEGORY_INSIDER, limit=30)["items"],
        "sources": {
            "from_db": True,
        },
    }


def _create_new_rows(company, *, category, items, latest_dates):
    return create_company_intelligence_items(
        company,
        category,
        items,
        min_item_date=_date_floor(latest_dates.get(category)),
    )


def fetch_company_intelligence(
    company,
    *,
    force=False,
    force_report_summaries=False,
    force_item_summaries=False,
    ttl=DEFAULT_COMPANY_INTELLIGENCE_REFRESH_TTL,
):
    """Refresh company intelligence when needed and return current DB-backed payload.

    `force=True` bypasses the recent-check guard. Normal prediction should leave
    this false so repeated predictions reuse saved rows and summaries.
    """
    symbol = yahoo_symbol_for_company(company)
    if not force and _recently_checked(company, ttl=ttl):
        logger.info("Company intelligence recently checked for %s; using DB", company.ticker)
        return _db_payload(company, symbol=symbol)

    logger.info("Company intelligence refresh start for %s (force=%s)", company.ticker, force)
    profile = fetch_ticker_profile(company)
    persist_metric_snapshot(
        company,
        profile.get("metrics", {}),
        detect_base_currency(company, profile.get("currency")),
    )
    website_url = normalize_url(company.website) or profile.get("website")

    site_updates = fetch_company_site_intelligence(website_url)
    sec_items = fetch_sec_filing_items(company, profile=profile)
    fi_pdmr_items = fetch_pdmr_items(company, profile=profile)

    report_items = report_items_from_sources(site_updates=site_updates, sec_items=sec_items)
    news_items = company_news_from_sources(site_updates=site_updates, sec_items=sec_items)
    insider_items = insider_items_from_sources(sec_items=sec_items, fi_pdmr_items=fi_pdmr_items)

    latest_dates = latest_saved_item_dates(company)
    new_report_rows = _create_new_rows(
        company,
        category=INTELLIGENCE_CATEGORY_REPORTS,
        items=report_items,
        latest_dates=latest_dates,
    )
    new_news_rows = _create_new_rows(
        company,
        category=INTELLIGENCE_CATEGORY_NEWS,
        items=news_items,
        latest_dates=latest_dates,
    )
    new_insider_rows = _create_new_rows(
        company,
        category=INTELLIGENCE_CATEGORY_INSIDER,
        items=insider_items,
        latest_dates=latest_dates,
    )

    if force_item_summaries:
        news_rows_for_summary = list(
            CompanyIntelligenceItem.objects.filter(
                company=company,
                category=CompanyIntelligenceItem.CATEGORY_NEWS,
            ).order_by("-item_date", "-id")[:4]
        )
    else:
        news_rows_for_summary = new_news_rows

    if force_report_summaries:
        report_rows_for_summary = list(
            CompanyIntelligenceItem.objects.filter(
                company=company,
                category=CompanyIntelligenceItem.CATEGORY_REPORTS,
            ).order_by("-item_date", "-id")[:2]
        )
    else:
        report_rows_for_summary = new_report_rows

    summarize_news_rows(news_rows_for_summary, force=force_item_summaries)
    summarize_report_rows(report_rows_for_summary, force=force_report_summaries)
    summarize_insider_rows(new_insider_rows, profile=profile)
    _mark_checked(company)

    logger.info(
        "Company intelligence refresh done for %s (new reports=%s, new news=%s, new insider=%s)",
        company.ticker,
        len(new_report_rows),
        len(new_news_rows),
        len(new_insider_rows),
    )
    return _db_payload(company, profile=profile, website_url=website_url, symbol=symbol)


def intelligence_as_json(company):
    return json.dumps(fetch_company_intelligence(company), indent=2)

"""
Compatibility facade for company-intelligence features.

New code should import from `news.company_intelligence`.
"""

from news.company_intelligence import fetch_company_intelligence, intelligence_as_json
from news.company_intelligence.common import (
    company_names_match as _company_names_match,
    extract_title_publication_date as _extract_title_publication_date,
    is_generic_item_title as _is_generic_item_title,
    request_get as _request,
)
from news.company_intelligence.company_profile import format_metric_value as _format_metric_value
from news.company_intelligence.company_site_scraper import extract_page_items as _extract_page_items
from news.company_intelligence.regulatory_sources import (
    fetch_fi_pdmr_items,
    fetch_sec_filing_items,
    get_sec_ticker_map as _get_sec_ticker_map,
)

__all__ = [
    "_company_names_match",
    "_extract_page_items",
    "_extract_title_publication_date",
    "_format_metric_value",
    "_get_sec_ticker_map",
    "_is_generic_item_title",
    "_request",
    "fetch_company_intelligence",
    "fetch_fi_pdmr_items",
    "fetch_sec_filing_items",
    "intelligence_as_json",
]

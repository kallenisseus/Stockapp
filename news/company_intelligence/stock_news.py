"""Company-news fetching from company-owned sources."""

from .common import dedupe_items, sort_items
from .company_site_scraper import fetch_company_site_updates


def fetch_company_site_intelligence(website_url):
    """Fetch company website reports/news once for the refresh coordinator."""
    return fetch_company_site_updates(website_url)


def company_news_from_sources(*, site_updates, sec_items):
    """Return company news/update items from website and SEC sources."""
    return sort_items(
        dedupe_items(
            (site_updates.get("updates") or [])
            + (sec_items.get("updates") or [])
        )
    )

import logging
import re
import xml.etree.ElementTree as ET
from datetime import timedelta
from email.utils import parsedate_to_datetime

import requests
from django.core.cache import cache
from django.utils import timezone
from news.models import GlobalIntelligenceItem

from .storage import (
    GLOBAL_CATEGORY_MACRO,
    GLOBAL_CATEGORY_MARKET,
    GLOBAL_CATEGORY_SECTOR,
    upsert_global_intelligence_items,
)

logger = logging.getLogger(__name__)

RSS_SOURCES = (
    {
        "url": "https://www.di.se/rss/",
        "source": "Dagens Industri (SE)",
        "category": GLOBAL_CATEGORY_MARKET,
    },
    {
        "url": "https://www.svt.se/nyheter/ekonomi/rss.xml",
        "source": "SVT Ekonomi (SE)",
        "category": GLOBAL_CATEGORY_SECTOR,
    },
    {
        "url": "https://www.ecb.europa.eu/rss/press.html",
        "source": "ECB (EU)",
        "category": GLOBAL_CATEGORY_MACRO,
    },
    {
        "url": "https://ec.europa.eu/commission/presscorner/api/rss?language=en",
        "source": "European Commission (EU)",
        "category": GLOBAL_CATEGORY_MACRO,
    },
    {
        "url": "https://feeds.bbci.co.uk/news/world/europe/rss.xml",
        "source": "BBC Europe",
        "category": GLOBAL_CATEGORY_MACRO,
    },
    {
        "url": "https://www.cnbc.com/id/100727362/device/rss/rss.html",
        "source": "CNBC Europe",
        "category": GLOBAL_CATEGORY_MARKET,
    },
    {
        "url": "https://rss.nytimes.com/services/xml/rss/nyt/Economy.xml",
        "source": "NYTimes",
        "category": GLOBAL_CATEGORY_MACRO,
    },
    {
        "url": "https://www.marketwatch.com/rss/topstories",
        "source": "MarketWatch",
        "category": GLOBAL_CATEGORY_MARKET,
    },
    {
        "url": "https://feeds.bbci.co.uk/news/business/rss.xml",
        "source": "BBC",
        "category": GLOBAL_CATEGORY_SECTOR,
    },
)

HTML_TAG_PATTERN = re.compile(r"<[^>]+>")
WHITESPACE_PATTERN = re.compile(r"\s+")
DEFAULT_GLOBAL_INTELLIGENCE_REFRESH_TTL = timedelta(hours=2)
GLOBAL_INTELLIGENCE_REFRESH_CACHE_KEY = "global_intelligence:last_refresh_at"
GLOBAL_INTELLIGENCE_REFRESH_LOCK_KEY = "global_intelligence:refresh_lock"
GLOBAL_INTELLIGENCE_REFRESH_LOCK_SECONDS = 120


def _clean_text(value, *, max_length=420):
    raw = (value or "").strip()
    if not raw:
        return ""
    no_html = HTML_TAG_PATTERN.sub(" ", raw)
    compact = WHITESPACE_PATTERN.sub(" ", no_html).strip()
    return compact[:max_length]


def _parse_rss_date(value):
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(value)
    except Exception:
        return None
    if parsed is None:
        return None
    return parsed.date().isoformat()


def _first_non_empty(*values):
    for value in values:
        if value and str(value).strip():
            return value
    return None


def _fetch_feed_items(source_config, *, max_items):
    url = source_config["url"]
    source_name = source_config["source"]
    category = source_config["category"]

    try:
        response = requests.get(
            url,
            timeout=6,
            headers={"User-Agent": "StockAppGlobalNewsFetcher/1.0 (+paper-portfolio)"},
        )
        response.raise_for_status()
    except requests.RequestException as exc:
        logger.warning("Could not fetch global news feed %s: %s", url, exc)
        return []

    try:
        root = ET.fromstring(response.text)
    except ET.ParseError as exc:
        logger.warning("Could not parse RSS feed %s: %s", url, exc)
        return []

    items = []
    for node in root.findall(".//item")[:max_items]:
        title = _clean_text(node.findtext("title"), max_length=240)
        link = (node.findtext("link") or "").strip()
        description = _clean_text(node.findtext("description"), max_length=480)
        pub_date = _first_non_empty(
            node.findtext("pubDate"),
            node.findtext("{http://purl.org/dc/elements/1.1/}date"),
            node.findtext("date"),
            node.findtext("updated"),
        )
        if not title or not link:
            continue

        summary = description or title
        impact = summary
        if ". " in summary:
            impact = summary.split(". ", 1)[0].strip()[:220]

        items.append(
            {
                "category": category,
                "title": title,
                "url": link,
                "source": source_name,
                "summary": summary,
                "impact_summary": impact,
                "date": _parse_rss_date(pub_date),
            }
        )
    return items


def refresh_global_intelligence(*, max_items_per_source=8):
    """Refresh persisted global intelligence items from configured RSS feeds."""
    by_category = {}
    total_rows = 0
    for source in RSS_SOURCES:
        rows = _fetch_feed_items(source, max_items=max_items_per_source)
        for row in rows:
            by_category.setdefault(row["category"], []).append(row)

    for category, rows in by_category.items():
        total_rows += upsert_global_intelligence_items(category, rows)
    return total_rows


def _latest_refresh_timestamp():
    cached_value = cache.get(GLOBAL_INTELLIGENCE_REFRESH_CACHE_KEY)
    if cached_value:
        return cached_value

    latest_seen = (
        GlobalIntelligenceItem.objects.order_by("-last_seen_at", "-id")
        .values_list("last_seen_at", flat=True)
        .first()
    )
    if latest_seen:
        cache.set(
            GLOBAL_INTELLIGENCE_REFRESH_CACHE_KEY,
            latest_seen,
            timeout=int(DEFAULT_GLOBAL_INTELLIGENCE_REFRESH_TTL.total_seconds() * 4),
        )
    return latest_seen


def refresh_global_intelligence_if_stale(*, force=False, max_items_per_source=8, ttl=DEFAULT_GLOBAL_INTELLIGENCE_REFRESH_TTL):
    """Refresh global intelligence only when stale, unless force=True."""
    now = timezone.now()
    latest_refresh = _latest_refresh_timestamp()
    if not force and latest_refresh and (now - latest_refresh) < ttl:
        return {
            "refreshed": False,
            "reason": "fresh",
            "last_refresh_at": latest_refresh,
            "updated_rows": 0,
        }

    lock_acquired = cache.add(GLOBAL_INTELLIGENCE_REFRESH_LOCK_KEY, True, timeout=GLOBAL_INTELLIGENCE_REFRESH_LOCK_SECONDS)
    if not lock_acquired:
        return {
            "refreshed": False,
            "reason": "in_progress",
            "last_refresh_at": latest_refresh,
            "updated_rows": 0,
        }

    try:
        updated_rows = refresh_global_intelligence(max_items_per_source=max_items_per_source)
        refreshed_at = timezone.now()
        cache.set(
            GLOBAL_INTELLIGENCE_REFRESH_CACHE_KEY,
            refreshed_at,
            timeout=int(ttl.total_seconds() * 4),
        )
        return {
            "refreshed": True,
            "reason": "updated",
            "last_refresh_at": refreshed_at,
            "updated_rows": updated_rows,
        }
    finally:
        cache.delete(GLOBAL_INTELLIGENCE_REFRESH_LOCK_KEY)

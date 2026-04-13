import logging
from urllib.parse import urljoin
import xml.etree.ElementTree as ET

from bs4 import BeautifulSoup
from django.core.cache import cache

from stocks.market_data import sanitized_symbol

from .common import (
    clean_text,
    dedupe_items,
    extract_publication_date_from_anchor,
    extract_title_publication_date,
    is_generic_item_title,
    is_generic_update_title,
    is_same_domain,
    looks_like_report,
    looks_like_update,
    normalize_url,
    parse_date,
    request_get,
    slug_from_url,
    sort_items,
)
from .constants import SITE_HEADERS, SOURCE_PAGE_KEYWORDS

logger = logging.getLogger(__name__)


def find_feed_urls(base_url, soup):
    urls = []
    for tag in soup.find_all(["link", "a"], href=True):
        href = normalize_url(urljoin(base_url, tag["href"]))
        if not href:
            continue
        descriptor = " ".join(
            filter(
                None,
                [
                    tag.get("type", ""),
                    tag.get("title", ""),
                    clean_text(tag.get_text(" ")),
                    href,
                ],
            )
        ).lower()
        if any(token in descriptor for token in ("rss", "atom", "feed")):
            if is_same_domain(base_url, href):
                urls.append(href)
    return dedupe_items([{"url": url} for url in urls], limit=3)


def find_candidate_pages(base_url, soup):
    pages = []
    for anchor in soup.find_all("a", href=True):
        href = normalize_url(urljoin(base_url, anchor["href"]))
        if not href or not is_same_domain(base_url, href):
            continue
        descriptor = f"{clean_text(anchor.get_text(' '))} {href}".lower()
        if any(keyword in descriptor for keyword in SOURCE_PAGE_KEYWORDS):
            pages.append(
                {
                    "url": href,
                    "title": clean_text(anchor.get_text(" ")) or slug_from_url(href),
                }
            )
    return dedupe_items(pages, limit=6)


def extract_page_items(page_url, html):
    soup = BeautifulSoup(html, "html.parser")
    reports = []
    updates = []

    for anchor in soup.find_all("a", href=True):
        target_url = normalize_url(urljoin(page_url, anchor["href"]))
        if not target_url:
            continue
        if not (target_url.endswith(".pdf") or is_same_domain(page_url, target_url)):
            continue

        title = clean_text(anchor.get_text(" ")) or slug_from_url(target_url)
        if not title:
            continue
        if is_generic_item_title(title):
            continue

        descriptor = f"{title} {target_url}".lower()
        date_value = extract_publication_date_from_anchor(anchor)
        date_value, normalized_title = extract_title_publication_date(title, fallback_date=date_value)
        item = {
            "title": normalized_title,
            "url": target_url,
            "date": date_value,
            "source": "Company website",
        }
        if looks_like_report(descriptor):
            reports.append({**item, "category": "report"})
        elif looks_like_update(descriptor) and not is_generic_update_title(title):
            updates.append({**item, "category": "official_update"})

    return {
        "reports": sort_items(dedupe_items(reports)),
        "updates": sort_items(dedupe_items(updates)),
    }


def extract_feed_items(feed_url, xml_text):
    reports = []
    updates = []

    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return {"reports": [], "updates": []}

    for entry in root.findall(".//item") + root.findall(".//{*}entry"):
        title = clean_text(entry.findtext("title") or entry.findtext("{*}title"))
        link = entry.findtext("link") or entry.findtext("{*}link")
        if not link:
            link_tag = entry.find("link") or entry.find("{*}link")
            if link_tag is not None:
                link = link_tag.get("href") or link_tag.get("url")
        target_url = normalize_url(urljoin(feed_url, link or ""))
        if not title or not target_url:
            continue
        if is_generic_item_title(title):
            continue

        descriptor = f"{title} {target_url}".lower()
        date_value = parse_date(
            entry.findtext("pubDate")
            or entry.findtext("{*}updated")
            or entry.findtext("{*}published")
        )
        date_value, normalized_title = extract_title_publication_date(title, fallback_date=date_value)
        item = {
            "title": normalized_title,
            "url": target_url,
            "date": date_value,
            "source": "Company feed",
        }

        if looks_like_report(descriptor):
            reports.append({**item, "category": "report"})
        elif looks_like_update(descriptor) and not is_generic_update_title(title):
            updates.append({**item, "category": "official_update"})

    return {
        "reports": sort_items(dedupe_items(reports)),
        "updates": sort_items(dedupe_items(updates)),
    }


def fetch_company_site_updates(website_url):
    normalized = normalize_url(website_url)
    if not normalized:
        return {"reports": [], "updates": [], "feeds": []}

    cache_key = f"company_site_updates_v10_{sanitized_symbol(normalized)}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    try:
        homepage = request_get(normalized, SITE_HEADERS)
    except Exception as exc:
        logger.warning("Could not fetch website %s: %s", normalized, exc)
        payload = {"reports": [], "updates": [], "feeds": []}
        cache.set(cache_key, payload, timeout=1800)
        return payload

    soup = BeautifulSoup(homepage.text, "html.parser")
    feed_candidates = [item["url"] for item in find_feed_urls(normalized, soup)]
    page_candidates = [normalized] + [item["url"] for item in find_candidate_pages(normalized, soup)]

    report_items = []
    update_items = []

    for page_url in page_candidates[:4]:
        try:
            page_response = homepage if page_url == normalized else request_get(page_url, SITE_HEADERS)
        except Exception:
            continue
        extracted = extract_page_items(page_url, page_response.text)
        report_items.extend(extracted["reports"])
        update_items.extend(extracted["updates"])

    for feed_url in feed_candidates[:3]:
        try:
            feed_response = request_get(feed_url, SITE_HEADERS)
        except Exception:
            continue
        extracted = extract_feed_items(feed_url, feed_response.text)
        report_items.extend(extracted["reports"])
        update_items.extend(extracted["updates"])

    payload = {
        "reports": sort_items(dedupe_items(report_items)),
        "updates": sort_items(dedupe_items(update_items)),
        "feeds": feed_candidates,
    }
    cache.set(cache_key, payload, timeout=1800)
    return payload

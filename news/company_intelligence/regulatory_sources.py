import logging
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from django.core.cache import cache

from .common import (
    clean_text,
    dedupe_items,
    fi_pdmr_fallback_detail_url,
    issuer_matches_company,
    issuer_search_terms,
    normalize_url,
    parse_date,
    request_get,
    sec_entry_matches_company,
    sort_items,
    supports_fi_pdmr,
)
from .constants import (
    FI_PDMR_BASE_URL,
    FI_PDMR_HEADERS,
    FI_PDMR_SEARCH_URL,
    SEC_FORM_LABELS,
    SEC_FORM_PRIORITY,
    SEC_HEADERS,
)

logger = logging.getLogger(__name__)


def extract_fi_pdmr_items(html, company, profile=None):
    soup = BeautifulSoup(html, "html.parser")
    insider_items = []
    seen_transactions = set()

    for row in soup.select("table tr")[1:]:
        cells = [clean_text(cell.get_text(" ")) for cell in row.find_all("td")]
        if len(cells) < 14:
            continue

        issuer_name = cells[1]
        if not issuer_name or not issuer_matches_company(company, issuer_name, profile=profile):
            continue

        detail_link = row.find("a", href=True)
        detail_url = normalize_url(
            urljoin(FI_PDMR_BASE_URL, detail_link["href"] if detail_link else fi_pdmr_fallback_detail_url())
        )
        if not detail_url:
            continue

        publication_date = parse_date(cells[0])
        person_name = cells[2]
        role = cells[3] or None
        transaction_type = cells[5]
        transaction_date = parse_date(cells[9]) or publication_date
        volume = cells[10]
        volume_unit = cells[11]
        price = cells[12]
        currency = cells[13]
        transaction_key = (
            issuer_name,
            person_name,
            role,
            transaction_type,
            transaction_date,
            volume,
            volume_unit,
            price,
            currency,
        )
        if transaction_key in seen_transactions:
            continue
        seen_transactions.add(transaction_key)

        title_parts = [person_name, transaction_type]
        if volume and volume_unit:
            title_parts.append(f"{volume} {volume_unit}")
        if price and currency and price not in {"0", "0,00", "0.00"}:
            title_parts.append(f"{price} {currency}")

        insider_items.append(
            {
                "title": " - ".join(part for part in title_parts if part),
                "url": detail_url,
                "date": transaction_date,
                "source": "FI PDMR",
                "form": role,
                "category": "insider",
            }
        )

    return sort_items(dedupe_items(insider_items))


def fetch_fi_pdmr_items(company, profile=None):
    if not supports_fi_pdmr(company):
        return []

    cache_key = f"fi_pdmr_v1_{company.pk}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    insider_items = []
    for issuer_term in issuer_search_terms(company, profile=profile):
        try:
            response = request_get(
                FI_PDMR_SEARCH_URL,
                FI_PDMR_HEADERS,
                params={
                    "SearchFunctionType": "Insyn",
                    "Utgivare": issuer_term,
                    "Page": 1,
                    "button": "search",
                },
            )
        except Exception as exc:
            logger.warning("Could not fetch FI PDMR results for %s: %s", issuer_term, exc)
            continue

        insider_items = extract_fi_pdmr_items(response.text, company, profile=profile)
        if insider_items:
            break

    cache.set(cache_key, insider_items, timeout=1800)
    return insider_items


def get_sec_ticker_map():
    cache_key = "sec_company_tickers_json"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    try:
        response = request_get("https://www.sec.gov/files/company_tickers.json", SEC_HEADERS)
        raw = response.json()
        mapping = {
            value["ticker"].upper(): {
                "cik": str(value["cik_str"]).zfill(10),
                "title": value["title"],
            }
            for value in raw.values()
        }
    except Exception as exc:
        logger.warning("Could not fetch SEC ticker map: %s", exc)
        mapping = {}

    cache.set(cache_key, mapping, timeout=86400)
    return mapping


def fetch_sec_filing_items(company, profile=None):
    ticker = (company.ticker or "").upper().replace(" ", "-")
    sec_entry = get_sec_ticker_map().get(ticker)
    if not sec_entry or not sec_entry_matches_company(company, sec_entry, profile=profile):
        return {"reports": [], "updates": [], "insider": []}

    cache_key = f"sec_filings_v3_{ticker}_{company.pk}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    payload = {"reports": [], "updates": [], "insider": []}
    try:
        response = request_get(
            f"https://data.sec.gov/submissions/CIK{sec_entry['cik']}.json",
            SEC_HEADERS,
        )
        recent = response.json().get("filings", {}).get("recent", {})
    except Exception as exc:
        logger.warning("Could not fetch SEC filings for %s: %s", ticker, exc)
        cache.set(cache_key, payload, timeout=3600)
        return payload

    forms = recent.get("form", [])
    accession_numbers = recent.get("accessionNumber", [])
    primary_documents = recent.get("primaryDocument", [])
    filing_dates = recent.get("filingDate", [])

    for form, accession, primary_document, filing_date in zip(
        forms,
        accession_numbers,
        primary_documents,
        filing_dates,
    ):
        if form not in SEC_FORM_PRIORITY:
            continue

        accession_slug = accession.replace("-", "")
        filing_url = (
            f"https://www.sec.gov/Archives/edgar/data/"
            f"{int(sec_entry['cik'])}/{accession_slug}/{primary_document}"
        )
        item = {
            "title": f"{form} - {SEC_FORM_LABELS.get(form, 'SEC filing')}",
            "url": filing_url,
            "date": filing_date,
            "source": "SEC",
            "form": form,
        }

        if form in {"10-Q", "10-K", "20-F", "40-F", "6-K"}:
            payload["reports"].append({**item, "category": "sec_report"})
        elif form in {"4", "4/A"}:
            payload["insider"].append({**item, "category": "insider"})
        else:
            payload["updates"].append({**item, "category": "sec_update"})

    for key in payload:
        payload[key] = sort_items(payload[key])

    cache.set(cache_key, payload, timeout=3600)
    return payload

import logging
import re
import unicodedata
from datetime import datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse

from dateutil import parser as date_parser
import requests

from .constants import (
    CONTEXTUAL_DATE_RE,
    DATE_ATTRIBUTE_NAMES,
    DATE_CONTEXT_TOKENS,
    FI_PDMR_SEARCH_URL,
    GENERIC_DATE_RE,
    GENERIC_ITEM_TITLES,
    GENERIC_ITEM_WORDS,
    LEGAL_SUFFIX_TOKENS,
    REPORT_KEYWORDS,
    REQUEST_TIMEOUT,
    TITLE_DATE_PREFIX_RE,
    UPDATE_KEYWORDS,
)

logger = logging.getLogger(__name__)


def request_get(url, headers, params=None):
    response = requests.get(url, headers=headers, params=params, timeout=REQUEST_TIMEOUT)
    response.raise_for_status()
    return response


def normalize_url(url):
    if not url:
        return None
    cleaned = str(url).strip()
    if not cleaned:
        return None
    if cleaned.startswith("//"):
        cleaned = f"https:{cleaned}"
    elif not cleaned.startswith(("http://", "https://")):
        cleaned = f"https://{cleaned.lstrip('/')}"
    return cleaned


def root_domain(url):
    parsed = urlparse(url)
    return parsed.netloc.lower()


def is_same_domain(base_url, target_url):
    base_domain = root_domain(base_url)
    target_domain = root_domain(target_url)
    return target_domain == base_domain or target_domain.endswith(f".{base_domain}")


def clean_text(value):
    return re.sub(r"\s+", " ", (value or "")).strip()


def slug_from_url(url):
    path = urlparse(url).path.rstrip("/").split("/")
    return clean_text(path[-1].replace("-", " ").replace("_", " "))


def parse_date(value):
    if not value:
        return None
    raw = clean_text(value)
    for parser in (date_parser.parse, parsedate_to_datetime):
        try:
            parsed = parser(raw)
            if isinstance(parsed, datetime):
                return parsed.date().isoformat()
        except Exception:
            continue
    return None


def parse_day_first_date(value):
    if not value:
        return None

    raw = clean_text(value)
    if not raw:
        return None

    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        try:
            return datetime.strptime(raw, "%Y-%m-%d").date().isoformat()
        except ValueError:
            return None

    if re.fullmatch(r"\d{1,2}/\d{1,2}/\d{2,4}", raw):
        for format_string in ("%d/%m/%Y", "%d/%m/%y"):
            try:
                return datetime.strptime(raw, format_string).date().isoformat()
            except ValueError:
                continue

    if re.fullmatch(r"\d{1,2}\.\d{1,2}\.\d{2,4}", raw):
        for format_string in ("%d.%m.%Y", "%d.%m.%y"):
            try:
                return datetime.strptime(raw, format_string).date().isoformat()
            except ValueError:
                continue

    try:
        return date_parser.parse(raw, dayfirst=True).date().isoformat()
    except Exception:
        return None


def extract_title_publication_date(title, fallback_date=None):
    cleaned_title = clean_text(title)
    if not cleaned_title:
        return fallback_date, cleaned_title

    match = TITLE_DATE_PREFIX_RE.match(cleaned_title)
    if match:
        parsed = parse_day_first_date(match.group("date")) or parse_date(match.group("date"))
        if parsed:
            normalized_title = clean_text(cleaned_title[match.end():])
            return fallback_date or parsed, normalized_title or cleaned_title

    return fallback_date, cleaned_title


def extract_date_from_text(text):
    cleaned = clean_text(text)
    if not cleaned:
        return None

    for pattern in (CONTEXTUAL_DATE_RE, GENERIC_DATE_RE):
        match = pattern.search(cleaned)
        if not match:
            continue

        parsed = parse_day_first_date(match.group("date")) or parse_date(match.group("date"))
        if parsed:
            return parsed

    return None


def node_has_date_context(node):
    if node is None:
        return False

    class_names = " ".join(node.get("class", []))
    descriptor = f"{node.name or ''} {class_names} {node.get('id', '')}".casefold()
    return any(token in descriptor for token in DATE_CONTEXT_TOKENS)


def candidate_date_fragments(node):
    fragments = []
    if node is None:
        return fragments

    for attribute_name in DATE_ATTRIBUTE_NAMES:
        attribute_value = node.get(attribute_name)
        if attribute_value:
            fragments.append(attribute_value)

    if node.name == "time" or node_has_date_context(node):
        fragments.append(node.get_text(" ", strip=True))

    for child in node.find_all(recursive=False):
        if child.name == "time" or node_has_date_context(child):
            for attribute_name in DATE_ATTRIBUTE_NAMES:
                attribute_value = child.get(attribute_name)
                if attribute_value:
                    fragments.append(attribute_value)
            fragments.append(child.get_text(" ", strip=True))

    return fragments


def extract_publication_date_from_anchor(anchor):
    current = anchor
    for _depth in range(4):
        if current is None:
            break

        for fragment in candidate_date_fragments(current):
            parsed = extract_date_from_text(fragment)
            if parsed:
                return parsed

        current = current.parent

    return None


def looks_like_report(text):
    lowered = text.lower()
    return any(keyword in lowered for keyword in REPORT_KEYWORDS)


def looks_like_update(text):
    lowered = text.lower()
    return any(keyword in lowered for keyword in UPDATE_KEYWORDS)


def ascii_fold(value):
    return (
        unicodedata.normalize("NFKD", value or "")
        .encode("ascii", "ignore")
        .decode("ascii")
    )


def tokenize_company_name(value):
    normalized = ascii_fold(value).casefold().replace("&", " and ")
    normalized = re.sub(r"[^a-z0-9]+", " ", normalized)
    return [token for token in normalized.split() if token and token not in LEGAL_SUFFIX_TOKENS]


def company_names_match(candidate_name, reference_name):
    candidate_tokens = tokenize_company_name(candidate_name)
    reference_tokens = tokenize_company_name(reference_name)
    if not candidate_tokens or not reference_tokens:
        return False

    candidate_set = set(candidate_tokens)
    reference_set = set(reference_tokens)
    common_tokens = candidate_set & reference_set
    if not common_tokens:
        return False

    overlap_ratio = len(common_tokens) / min(len(candidate_set), len(reference_set))
    return overlap_ratio >= 0.6


def sec_entry_matches_company(company, sec_entry, profile=None):
    candidate_names = [company.name]
    if profile and profile.get("shortName"):
        candidate_names.append(profile["shortName"])

    sec_title = sec_entry.get("title", "")
    return any(company_names_match(name, sec_title) for name in candidate_names if name)


def issuer_matches_company(company, issuer_name, profile=None):
    candidate_names = [company.name]
    if profile and profile.get("shortName"):
        candidate_names.append(profile["shortName"])
    return any(company_names_match(name, issuer_name) for name in candidate_names if name)


def clean_issuer_search_term(value):
    cleaned = clean_text(re.sub(r"\([^)]*\)", " ", value or "", flags=re.IGNORECASE))
    simplified = re.sub(r"\b(?:aktiebolag|ab|publ)\b\.?", " ", cleaned, flags=re.IGNORECASE)
    return clean_text(simplified)


def issuer_search_terms(company, profile=None):
    terms = []
    seen = set()

    for raw_value in [profile.get("shortName") if profile else None, company.name]:
        for candidate in (clean_text(raw_value), clean_issuer_search_term(raw_value)):
            if not candidate:
                continue
            key = candidate.casefold()
            if key in seen:
                continue
            seen.add(key)
            terms.append(candidate)

    return terms


def supports_fi_pdmr(company):
    market = (getattr(company, "market", "") or "").casefold()
    country = (getattr(company, "country", "") or "").casefold()
    return "stockholm" in market or "sweden" in country


def is_generic_item_title(title):
    lowered = ascii_fold(clean_text(title)).casefold()
    if not lowered:
        return True
    if lowered in GENERIC_ITEM_TITLES:
        return True
    if "{" in lowered or "}" in lowered:
        return True
    if (
        lowered.startswith("see all ")
        or lowered.startswith("read all ")
        or lowered.startswith("view all ")
    ):
        return True

    tokens = re.findall(r"[a-z0-9]+", lowered)
    if not tokens:
        return True
    if not any(any(character.isalpha() for character in token) for token in tokens):
        return True
    if len(tokens) == 1 and len(tokens[0]) <= 3:
        return True
    if len(tokens) <= 2 and tokens[0] in {"manage", "read", "see", "view"}:
        return True
    if tokens[0] in {"next", "prev", "previous"}:
        return True
    return all(token in GENERIC_ITEM_WORDS for token in tokens)


def is_generic_update_title(title):
    return is_generic_item_title(title)


def dedupe_items(items, limit=None):
    deduped = []
    seen = set()
    for item in items:
        key = item.get("url")
        if not key or key in seen:
            continue
        seen.add(key)
        deduped.append(item)
        if limit and len(deduped) >= limit:
            break
    return deduped


def sort_items(items, limit=None):
    def sort_key(item):
        return (
            item.get("date") is not None,
            item.get("date") or "",
            item.get("title") or "",
        )

    sorted_items = sorted(items, key=sort_key, reverse=True)
    return sorted_items[:limit] if limit else sorted_items


def fi_pdmr_fallback_detail_url():
    return FI_PDMR_SEARCH_URL

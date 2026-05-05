"""Report text fetching and extraction for Report Summary AI."""

import io

from bs4 import BeautifulSoup

MAX_REPORT_TEXT_CHARS = 18000
MAX_REPORT_EXCERPT_CHARS = 6000
REPORT_KEYWORD_PATTERNS = {
    "period": ("quarter", "interim", "fiscal year", "financial year", "period"),
    "revenue": ("revenue", "sales", "net sales"),
    "revenue_growth": ("revenue", "sales", "net sales", "organic growth", "growth"),
    "gross_margin": ("gross margin", "gross profit"),
    "ebit": ("ebit", "ebita", "ebitda", "operating income", "operating profit"),
    "ebit_margin": ("ebit", "ebita", "ebitda", "operating margin", "operating income", "margin"),
    "net_income": ("net income", "net profit", "profit for the period"),
    "eps": ("eps", "earnings per share"),
    "cash_debt_fcf": (
        "cash",
        "debt",
        "liquidity",
        "free cash flow",
        "operating cash flow",
        "dividend",
        "buyback",
        "share repurchase",
        "leverage",
        "balance sheet",
    ),
    "guidance": ("guidance", "outlook", "forecast", "expect", "targets", "raises", "lowers"),
    "capex": ("capex", "capital expenditure", "investment"),
    "order_backlog": ("order backlog", "backlog", "order intake"),
    "customer_concentration": ("customer concentration", "largest customer", "top customers"),
    "red_flags": (
        "risk",
        "soft",
        "softness",
        "headwind",
        "lower",
        "decline",
        "weak",
        "pressure",
        "uncertain",
    ),
    "special_situations": (
        "ipo",
        "listing",
        "offering",
        "rights issue",
        "share issue",
        "acquisition",
        "divestment",
        "contract",
        "regulatory",
        "litigation",
        "lock-up",
        "cornerstone",
    ),
}


def clean_text(value):
    """Patchable wrapper around the news text cleaner."""
    from news.company_intelligence.common import clean_text as _clean_text

    return _clean_text(value)


def normalize_url(url):
    """Patchable wrapper around the news URL normalizer."""
    from news.company_intelligence.common import normalize_url as _normalize_url

    return _normalize_url(url)


def request_get(url, headers, params=None):
    """Patchable wrapper around the news HTTP helper."""
    from news.company_intelligence.common import request_get as _request_get

    return _request_get(url, headers, params=params)


def clean_report_text(value, *, max_len=800):
    """Normalize and truncate report text."""
    text = clean_text(str(value or ""))
    if len(text) <= max_len:
        return text
    return text[: max_len - 3].rstrip() + "..."


def unique_text_items(values, *, max_items=6, max_len=220):
    """Deduplicate short text items while preserving order."""
    out = []
    seen = set()
    for value in values or []:
        text = clean_report_text(value, max_len=max_len)
        if not text:
            continue
        lowered = text.lower()
        if lowered in seen:
            continue
        seen.add(lowered)
        out.append(text)
        if len(out) >= max_items:
            break
    return out


def report_headers_for_url(url):
    """Choose request headers for report source."""
    from news.company_intelligence.constants import SEC_HEADERS, SITE_HEADERS

    normalized = normalize_url(url) or ""
    if "sec.gov" in normalized.lower():
        return SEC_HEADERS
    return SITE_HEADERS


def extract_pdf_text(content):
    """Extract text from the first pages of a PDF report."""
    try:
        from pypdf import PdfReader
    except Exception as exc:
        raise RuntimeError("pypdf is required to extract report PDFs.") from exc

    reader = PdfReader(io.BytesIO(content))
    pages = []
    for page in reader.pages[:12]:
        try:
            pages.append(page.extract_text() or "")
        except Exception:
            continue
    return "\n".join(pages)


def extract_html_text(html):
    """Extract readable text from an HTML report page."""
    soup = BeautifulSoup(html or "", "html.parser")
    for tag in soup(["script", "style", "noscript", "svg"]):
        tag.decompose()
    return soup.get_text("\n", strip=True)


def extract_relevant_lines(raw_text):
    """Keep the report lines most likely to matter for short-horizon analysis."""
    lines = []
    seen = set()
    for line in str(raw_text or "").splitlines():
        text = clean_report_text(line, max_len=400)
        if len(text) < 25:
            continue
        if text.lower() in seen:
            continue
        seen.add(text.lower())
        lines.append(text)

    keyword_lines = []
    for line in lines:
        lowered = line.lower()
        if any(token in lowered for patterns in REPORT_KEYWORD_PATTERNS.values() for token in patterns):
            keyword_lines.append(line)

    prioritized = keyword_lines[:60] or lines[:80]
    return clean_report_text("\n".join(prioritized), max_len=MAX_REPORT_TEXT_CHARS)


def fetch_report_text(row):
    """Fetch a report URL and extract trading-relevant text."""
    response = request_get(row.url, report_headers_for_url(row.url))
    content_type = (response.headers.get("Content-Type") or "").lower()
    url = (row.url or "").lower()
    if ".pdf" in url or "application/pdf" in content_type:
        text = extract_pdf_text(response.content)
    else:
        text = extract_html_text(response.text)
    return extract_relevant_lines(text)

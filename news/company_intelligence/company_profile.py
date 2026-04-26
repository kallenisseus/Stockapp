import logging

from django.core.cache import cache
import yfinance as yf

from stocks.market_data import sanitized_symbol, yahoo_symbol_for_company

from .common import normalize_url
from .constants import PROFILE_METRICS

logger = logging.getLogger(__name__)


def fetch_ticker_profile(company, *, allow_network=True):
    symbol = yahoo_symbol_for_company(company)
    cache_key = f"company_profile_{sanitized_symbol(symbol)}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    profile = {}
    if not allow_network:
        profile = {
            "symbol": symbol,
            "shortName": company.name,
            "website": normalize_url(company.website),
            "currency": None,
            "quoteType": None,
            "business_summary": "",
            "metrics": {},
        }
        return profile

    try:
        info = yf.Ticker(symbol).get_info() or {}
        profile = {
            "symbol": symbol,
            "shortName": info.get("shortName") or info.get("longName") or company.name,
            "website": normalize_url(info.get("website") or info.get("irWebsite")),
            "currency": info.get("currency"),
            "quoteType": info.get("quoteType"),
            "business_summary": info.get("longBusinessSummary") or info.get("longDescription") or "",
            "metrics": {field: info.get(field) for field, _label in PROFILE_METRICS},
        }
    except Exception as exc:
        logger.warning("Could not fetch profile for %s: %s", symbol, exc)
        profile = {
            "symbol": symbol,
            "shortName": company.name,
            "website": None,
            "currency": None,
            "business_summary": "",
            "metrics": {},
        }

    cache.set(cache_key, profile, timeout=1800)
    return profile


def format_metric_value(label, value):
    if value in (None, ""):
        return None
    if label in {"Trailing P/E", "Forward P/E", "Price / Book", "Beta"}:
        return f"{float(value):.2f}"
    if label in {"Dividend Yield"}:
        normalized = float(value)
        if abs(normalized) <= 1:
            normalized *= 100
        return f"{normalized:.2f}%"
    if label in {"Market Cap", "Enterprise Value", "Volume"}:
        absolute = float(value)
        if absolute >= 1_000_000_000_000:
            return f"{absolute / 1_000_000_000_000:.2f}T"
        if absolute >= 1_000_000_000:
            return f"{absolute / 1_000_000_000:.2f}B"
        if absolute >= 1_000_000:
            return f"{absolute / 1_000_000:.2f}M"
        return f"{absolute:,.0f}"
    return f"{float(value):,.2f}"


def build_company_metrics(company, profile=None):
    profile = profile or fetch_ticker_profile(company)
    metrics = []
    for field, label in PROFILE_METRICS:
        formatted = format_metric_value(label, profile.get("metrics", {}).get(field))
        if formatted is None:
            continue
        metrics.append({"label": label, "value": formatted})
    return metrics[:8]

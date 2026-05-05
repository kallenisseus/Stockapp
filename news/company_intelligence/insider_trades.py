"""Insider-trade fetching and deterministic signal shaping."""

import re
from decimal import Decimal

from django.utils import timezone

from .common import dedupe_items, sort_items
from .regulatory_sources import fetch_fi_pdmr_items

BUY_TOKENS = ("buy", "purchase", "acquisition", "acquires", "forvarv")
SELL_TOKENS = ("sell", "sale", "disposal", "sells", "avyttring")


def insider_items_from_sources(*, sec_items, fi_pdmr_items):
    """Return insider rows from SEC ownership filings and FI PDMR disclosures."""
    return sort_items(
        dedupe_items(
            (sec_items.get("insider") or [])
            + (fi_pdmr_items or [])
        )
    )


def fetch_pdmr_items(company, *, profile=None):
    """Fetch Swedish/EU PDMR insider disclosures when supported."""
    return fetch_fi_pdmr_items(company, profile=profile)


def _to_decimal(value):
    if value in (None, ""):
        return None
    try:
        return Decimal(str(value).replace(" ", "").replace(",", "."))
    except Exception:
        return None


def _infer_direction(title):
    lowered = str(title or "").casefold()
    has_buy = any(token in lowered for token in BUY_TOKENS)
    has_sell = any(token in lowered for token in SELL_TOKENS)
    if has_buy and not has_sell:
        return "positive"
    if has_sell and not has_buy:
        return "negative"
    if has_buy and has_sell:
        return "mixed"
    return "neutral"


def _infer_trade_value(title):
    """Best-effort value extraction from simple 'volume ... price currency' titles."""
    text = str(title or "")
    numbers = re.findall(r"\d[\d\s]*(?:[,.]\d+)?", text)
    if len(numbers) < 2:
        return None
    volume = _to_decimal(numbers[-2])
    price = _to_decimal(numbers[-1])
    if volume is None or price is None or volume <= 0 or price <= 0:
        return None
    return volume * price


def _market_cap(profile):
    metrics = (profile or {}).get("metrics") or {}
    value = metrics.get("marketCap")
    try:
        return Decimal(str(value)) if value not in (None, "") else None
    except Exception:
        return None


def _scale_note(trade_value, market_cap):
    if trade_value is None:
        return "Trade value could not be inferred from the stored disclosure title."
    if market_cap is None or market_cap <= 0:
        return f"Estimated disclosed value is about {trade_value:,.0f}, but market cap was unavailable."
    pct = (trade_value / market_cap) * Decimal("100")
    return f"Estimated disclosed value is about {trade_value:,.0f}, roughly {pct:.4f}% of market cap."


def summarize_insider_rows(rows, *, profile=None):
    """Attach deterministic summary fields to new insider rows.

    Insider disclosures are already structured signals. We avoid an LLM call and
    instead store a compact direction/importance note that prediction can read.
    """
    market_cap = _market_cap(profile)
    updated = 0
    now = timezone.now()
    for row in rows:
        direction = _infer_direction(row.title)
        trade_value = _infer_trade_value(row.title)
        if direction == "positive":
            signal = "Insider acquisition/buying disclosure."
            relevance = "medium"
        elif direction == "negative":
            signal = "Insider sale/disposal disclosure."
            relevance = "medium"
        else:
            signal = "Insider transaction disclosure."
            relevance = "low"

        row.ai_summary = f"{signal} {row.title}".strip()
        row.ai_why_it_matters = (
            f"{signal} Insider activity can affect confidence in the 5-20 day window. "
            f"{_scale_note(trade_value, market_cap)}"
        )
        row.ai_direction = direction
        row.ai_horizon_relevance = relevance
        row.ai_summary_generated_at = now
        row.save(
            update_fields=[
                "ai_summary",
                "ai_why_it_matters",
                "ai_direction",
                "ai_horizon_relevance",
                "ai_summary_generated_at",
                "updated_at",
            ]
        )
        updated += 1
    return updated

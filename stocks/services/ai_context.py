from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from django.db import transaction
from django.utils import timezone

from news.models import CompanyIntelligenceItem
from stockapp.currency import (
    get_conversion_rate,
    normalize_source_currency,
    normalize_target_currency,
)
from stocks.models import StockAISummary, StoredMetricSnapshot, StoredPriceBar
from users.portfolio import resolve_execution_quote

from .market_quotes import converted_quote_for_company

SUMMARY_STALE_AFTER = timedelta(hours=12)
RECENT_ITEMS_PER_CATEGORY = 4


def _quantize_decimal(value, places=2):
    quantizer = Decimal(f"1e-{places}")
    return Decimal(value).quantize(quantizer, rounding=ROUND_HALF_UP)


def _decimal_to_string(value, places=2):
    if value is None:
        return None
    return format(_quantize_decimal(value, places=places), "f")


def _convert_decimal_amount(amount, source_currency, target_currency, places=4):
    source_code, source_multiplier = normalize_source_currency(source_currency)
    target_code = normalize_target_currency(target_currency)
    rate = Decimal(str(get_conversion_rate(source_code, target_code)))
    converted = Decimal(amount) * Decimal(str(source_multiplier)) * rate
    return _quantize_decimal(converted, places=places)


def _latest_metric_snapshot(company):
    return (
        StoredMetricSnapshot.objects.filter(company=company)
        .order_by("-snapshot_date", "-id")
        .first()
    )


def _serialize_metric_snapshot(snapshot):
    if snapshot is None:
        return {}
    return {
        "snapshot_date": snapshot.snapshot_date.isoformat(),
        "source_currency": snapshot.source_currency,
        "trailing_pe": snapshot.trailing_pe,
        "forward_pe": snapshot.forward_pe,
        "price_to_book": snapshot.price_to_book,
        "market_cap": snapshot.market_cap,
        "enterprise_value": snapshot.enterprise_value,
        "dividend_yield": snapshot.dividend_yield,
        "beta": snapshot.beta,
        "fifty_two_week_high": snapshot.fifty_two_week_high,
        "fifty_two_week_low": snapshot.fifty_two_week_low,
        "regular_market_volume": snapshot.regular_market_volume,
    }


def _recent_intelligence_by_category(company, category):
    rows = list(
        CompanyIntelligenceItem.objects.filter(company=company, category=category)
        .order_by("-item_date", "-id")[:RECENT_ITEMS_PER_CATEGORY]
    )
    payload = []
    for row in rows:
        payload.append(
            {
                "id": row.id,
                "title": row.title,
                "url": row.url,
                "source": row.source,
                "form": row.form_label or None,
                "date": row.item_date.isoformat() if row.item_date else None,
            }
        )
    return payload


def _compute_period_return(company, days, target_currency):
    daily_rows = list(
        StoredPriceBar.objects.filter(
            company=company,
            granularity=StoredPriceBar.GRANULARITY_DAILY,
        )
        .order_by("-bar_date")[:420]
    )
    if len(daily_rows) < 2:
        return None

    latest = daily_rows[0]
    target_date = latest.bar_date - timedelta(days=days)

    comparison = None
    for row in daily_rows:
        if row.bar_date <= target_date:
            comparison = row
            break
    if comparison is None:
        comparison = daily_rows[-1]
    if comparison.id == latest.id:
        return None

    latest_close = _convert_decimal_amount(
        Decimal(str(latest.close)),
        latest.source_currency,
        target_currency,
        places=4,
    )
    comparison_close = _convert_decimal_amount(
        Decimal(str(comparison.close)),
        comparison.source_currency,
        target_currency,
        places=4,
    )
    if comparison_close == 0:
        return None

    pct = ((latest_close - comparison_close) / comparison_close) * Decimal("100")
    return _quantize_decimal(pct, places=2)


def _build_risk_summary(metric_snapshot):
    if not metric_snapshot:
        return "Limited risk context because recent metric snapshots are missing."

    beta = metric_snapshot.get("beta")
    dividend = metric_snapshot.get("dividend_yield")
    risk_flags = []

    if beta is not None:
        if beta >= 1.4:
            risk_flags.append("elevated volatility versus market")
        elif beta <= 0.8:
            risk_flags.append("lower historical volatility versus market")
    else:
        risk_flags.append("beta unavailable")

    if dividend is not None:
        normalized_dividend = dividend * 100 if abs(dividend) <= 1 else dividend
        if normalized_dividend >= 5:
            risk_flags.append("higher yield profile")
    return ", ".join(risk_flags) if risk_flags else "risk profile not fully available"


def _build_summary_text(company, latest_price, performance, metrics, intelligence):
    perf_parts = []
    for label, key in (("1w", "1w"), ("1m", "1m"), ("3m", "3m")):
        value = performance.get(key)
        if value is None:
            continue
        sign = "+" if value >= 0 else ""
        perf_parts.append(f"{label}: {sign}{value}%")
    perf_text = ", ".join(perf_parts) if perf_parts else "recent performance unavailable"

    valuation_bits = []
    if metrics.get("forward_pe") is not None:
        valuation_bits.append(f"Forward P/E {metrics['forward_pe']:.2f}")
    if metrics.get("trailing_pe") is not None:
        valuation_bits.append(f"Trailing P/E {metrics['trailing_pe']:.2f}")
    if metrics.get("price_to_book") is not None:
        valuation_bits.append(f"P/B {metrics['price_to_book']:.2f}")
    valuation_text = ", ".join(valuation_bits) if valuation_bits else "valuation multiples unavailable"

    newest_report = intelligence["reports"][0]["title"] if intelligence["reports"] else "no recent filing title"
    newest_news = intelligence["news"][0]["title"] if intelligence["news"] else "no recent news title"
    price_text = f"{latest_price}" if latest_price is not None else "price unavailable"
    return (
        f"{company.ticker} ({company.name}) latest price {price_text}. {perf_text}. "
        f"{valuation_text}. Latest filing: {newest_report}. Latest news: {newest_news}."
    )


def build_stock_summary_payload(company, target_currency):
    """Build a compact per-stock summary payload for AI context and homepage aggregation."""
    target_currency = normalize_target_currency(target_currency)
    quote = converted_quote_for_company(company, target_currency)
    if quote and quote.get("current_price") is not None:
        latest_price = _quantize_decimal(Decimal(str(quote["current_price"])), places=4)
    else:
        try:
            latest_price = resolve_execution_quote(company, target_currency).price
        except Exception:
            latest_price = None

    performance = {
        "1w": _compute_period_return(company, 7, target_currency),
        "1m": _compute_period_return(company, 30, target_currency),
        "3m": _compute_period_return(company, 90, target_currency),
    }
    latest_metrics = _serialize_metric_snapshot(_latest_metric_snapshot(company))
    intelligence = {
        "reports": _recent_intelligence_by_category(company, CompanyIntelligenceItem.CATEGORY_REPORTS),
        "news": _recent_intelligence_by_category(company, CompanyIntelligenceItem.CATEGORY_NEWS),
        "insider": _recent_intelligence_by_category(company, CompanyIntelligenceItem.CATEGORY_INSIDER),
    }
    summary_text = _build_summary_text(
        company=company,
        latest_price=_decimal_to_string(latest_price, places=4) if latest_price is not None else None,
        performance={key: value for key, value in performance.items()},
        metrics=latest_metrics,
        intelligence=intelligence,
    )

    return {
        "company": {
            "id": company.id,
            "ticker": company.ticker,
            "name": company.name,
            "sector": company.sector,
            "market": company.market,
            "country": company.country,
        },
        "currency": target_currency,
        "latest_price": _decimal_to_string(latest_price, places=4) if latest_price is not None else None,
        "performance": {
            "1w": _decimal_to_string(performance["1w"]) if performance["1w"] is not None else None,
            "1m": _decimal_to_string(performance["1m"]) if performance["1m"] is not None else None,
            "3m": _decimal_to_string(performance["3m"]) if performance["3m"] is not None else None,
        },
        "valuation": {
            "trailing_pe": latest_metrics.get("trailing_pe"),
            "forward_pe": latest_metrics.get("forward_pe"),
            "price_to_book": latest_metrics.get("price_to_book"),
            "market_cap": latest_metrics.get("market_cap"),
            "enterprise_value": latest_metrics.get("enterprise_value"),
        },
        "profitability": {
            "dividend_yield": latest_metrics.get("dividend_yield"),
        },
        "growth": {
            "one_month_return_pct": _decimal_to_string(performance["1m"]) if performance["1m"] is not None else None,
            "three_month_return_pct": _decimal_to_string(performance["3m"]) if performance["3m"] is not None else None,
        },
        "risk": {
            "beta": latest_metrics.get("beta"),
            "summary": _build_risk_summary(latest_metrics),
        },
        "recent_intelligence": intelligence,
        "ai_summary": summary_text,
    }


def refresh_stock_ai_summary(company, target_currency):
    """Refresh and persist the stock AI summary cache entry for one company/currency."""
    payload = build_stock_summary_payload(company, target_currency)
    now = timezone.now()

    with transaction.atomic():
        summary, _created = StockAISummary.objects.update_or_create(
            company=company,
            currency=payload["currency"],
            defaults={
                "summary_payload": payload,
                "summary_text": payload.get("ai_summary", ""),
                "refreshed_at": now,
            },
        )
    return summary


def get_or_build_stock_ai_summary(company, target_currency):
    """Return a recent summary cache entry, rebuilding it when stale or missing."""
    normalized_currency = normalize_target_currency(target_currency)
    summary = (
        StockAISummary.objects.filter(company=company, currency=normalized_currency)
        .order_by("-refreshed_at", "-id")
        .first()
    )
    if summary and summary.refreshed_at and timezone.now() - summary.refreshed_at <= SUMMARY_STALE_AFTER:
        return summary
    return refresh_stock_ai_summary(company, normalized_currency)


def build_stock_ai_context(company, target_currency):
    """Context builder for stock-specific AI questions."""
    summary = get_or_build_stock_ai_summary(company, target_currency)
    payload = summary.summary_payload or {}
    return {
        "generated_at": timezone.now().isoformat(),
        "company": payload.get("company", {}),
        "currency": payload.get("currency"),
        "latest_price": payload.get("latest_price"),
        "performance": payload.get("performance", {}),
        "valuation": payload.get("valuation", {}),
        "profitability": payload.get("profitability", {}),
        "growth": payload.get("growth", {}),
        "risk": payload.get("risk", {}),
        "recent_intelligence": payload.get("recent_intelligence", {}),
        "summary": payload.get("ai_summary", ""),
    }


def build_home_ai_context(companies, target_currency):
    """Context builder for homepage AI, composed from compact per-stock summaries."""
    normalized_currency = normalize_target_currency(target_currency)
    summaries = []
    for company in companies:
        summary = get_or_build_stock_ai_summary(company, normalized_currency)
        payload = summary.summary_payload or {}
        summaries.append(payload)

    aggregate = {
        "stock_count": len(summaries),
        "currency": normalized_currency,
        "tickers": [item.get("company", {}).get("ticker") for item in summaries if item.get("company")],
    }

    return {
        "generated_at": timezone.now().isoformat(),
        "aggregate": aggregate,
        "stocks": summaries,
    }

import logging

import yfinance as yf

from stockapp.currency import detect_base_currency
from stocks.market_data import yahoo_symbol_for_company
from stocks.models import StoredMetricSnapshot

from .constants import METRIC_DAILY_RETENTION, METRIC_DISPLAY_FIELDS, METRIC_FIELD_MAP
from .shared import coerce_float, coerce_int, metric_oldest_allowed, today

logger = logging.getLogger(__name__)


def normalize_metric_payload(profile_metrics):
    normalized = {}
    for source_field, target_field in METRIC_FIELD_MAP.items():
        value = profile_metrics.get(source_field)
        if target_field == "regular_market_volume":
            normalized[target_field] = coerce_int(value)
        else:
            normalized[target_field] = coerce_float(value)
    return normalized


def roll_up_metric_history(company, reference_date=None):
    reference_date = reference_date or today()
    oldest_allowed = metric_oldest_allowed(reference_date)
    daily_snapshots = list(
        StoredMetricSnapshot.objects.filter(
            company=company,
            snapshot_kind=StoredMetricSnapshot.SNAPSHOT_DAILY,
            snapshot_date__gte=oldest_allowed,
        ).order_by("-snapshot_date")
    )

    kept_daily = daily_snapshots[:METRIC_DAILY_RETENTION]
    kept_daily_dates = {snapshot.snapshot_date for snapshot in kept_daily}
    archival_daily = [snapshot for snapshot in daily_snapshots if snapshot.snapshot_date not in kept_daily_dates]

    weekly_by_week = {}
    for snapshot in archival_daily:
        iso_year, iso_week, _iso_weekday = snapshot.snapshot_date.isocalendar()
        key = (iso_year, iso_week)
        current = weekly_by_week.get(key)
        if current is None or snapshot.snapshot_date > current.snapshot_date:
            weekly_by_week[key] = snapshot

    for snapshot in weekly_by_week.values():
        defaults = {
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
        StoredMetricSnapshot.objects.update_or_create(
            company=company,
            snapshot_kind=StoredMetricSnapshot.SNAPSHOT_WEEKLY,
            snapshot_date=snapshot.snapshot_date,
            defaults=defaults,
        )

    if archival_daily:
        StoredMetricSnapshot.objects.filter(
            id__in=[snapshot.id for snapshot in archival_daily]
        ).delete()

    StoredMetricSnapshot.objects.filter(
        company=company,
        snapshot_kind=StoredMetricSnapshot.SNAPSHOT_WEEKLY,
        snapshot_date__lt=oldest_allowed,
    ).delete()


def persist_metric_snapshot(company, profile_metrics, source_currency, snapshot_date=None):
    snapshot_date = snapshot_date or today()
    normalized = normalize_metric_payload(profile_metrics or {})
    if not any(value is not None for value in normalized.values()):
        return None

    snapshot, _created = StoredMetricSnapshot.objects.update_or_create(
        company=company,
        snapshot_kind=StoredMetricSnapshot.SNAPSHOT_DAILY,
        snapshot_date=snapshot_date,
        defaults={
            "source_currency": source_currency,
            **normalized,
        },
    )
    roll_up_metric_history(company, reference_date=snapshot_date)
    return snapshot


def serialize_metric_snapshots(snapshots):
    serialized = []
    for snapshot in snapshots:
        serialized.append(
            {
                "date": snapshot.snapshot_date.isoformat(),
                "snapshot_kind": snapshot.snapshot_kind,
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
        )
    return serialized


def format_metric_value(label, value):
    if value in (None, ""):
        return None
    numeric = float(value)
    if label in {"Trailing P/E", "Forward P/E", "Price / Book", "Beta"}:
        return f"{numeric:.2f}"
    if label == "Dividend Yield":
        normalized = numeric
        if abs(normalized) <= 1:
            normalized *= 100
        return f"{normalized:.2f}%"
    if label in {"Market Cap", "Enterprise Value", "Volume"}:
        absolute = numeric
        if absolute >= 1_000_000_000_000:
            return f"{absolute / 1_000_000_000_000:.2f}T"
        if absolute >= 1_000_000_000:
            return f"{absolute / 1_000_000_000:.2f}B"
        if absolute >= 1_000_000:
            return f"{absolute / 1_000_000:.2f}M"
        return f"{absolute:,.0f}"
    return f"{numeric:,.2f}"


def build_metric_history_sections(company):
    history = get_company_metric_history(company)
    sections = []

    for key, title in (
        ("daily", "Daily Snapshots"),
        ("weekly", "Weekly Snapshots"),
    ):
        rows = []
        for snapshot in history[key]:
            metrics = []
            for field_name, label in METRIC_DISPLAY_FIELDS:
                formatted = format_metric_value(label, snapshot.get(field_name))
                if formatted is None:
                    continue
                metrics.append({"label": label, "value": formatted})

            rows.append(
                {
                    "date": snapshot["date"],
                    "snapshot_kind": snapshot["snapshot_kind"],
                    "source_currency": snapshot["source_currency"],
                    "metrics": metrics,
                }
            )

        sections.append(
            {
                "title": title,
                "count": len(rows),
                "rows": rows,
            }
        )

    return sections


def build_metric_history_payload(company):
    snapshots = StoredMetricSnapshot.objects.filter(company=company).order_by("-snapshot_date")
    payload = []

    for snapshot in snapshots:
        metrics = []
        for field_name, label in METRIC_DISPLAY_FIELDS:
            formatted = format_metric_value(label, getattr(snapshot, field_name))
            if formatted is None:
                continue
            metrics.append({"label": label, "value": formatted})

        payload.append(
            {
                "date": snapshot.snapshot_date.isoformat(),
                "snapshot_kind": snapshot.snapshot_kind,
                "source_currency": snapshot.source_currency,
                "metrics": metrics,
            }
        )

    return payload


def get_company_metric_history(company):
    daily_snapshots = list(
        StoredMetricSnapshot.objects.filter(
            company=company,
            snapshot_kind=StoredMetricSnapshot.SNAPSHOT_DAILY,
        ).order_by("-snapshot_date")[:METRIC_DAILY_RETENTION]
    )
    oldest_daily = min((snapshot.snapshot_date for snapshot in daily_snapshots), default=None)

    weekly_queryset = StoredMetricSnapshot.objects.filter(
        company=company,
        snapshot_kind=StoredMetricSnapshot.SNAPSHOT_WEEKLY,
    )
    if oldest_daily is not None:
        weekly_queryset = weekly_queryset.filter(snapshot_date__lt=oldest_daily)

    return {
        "daily": serialize_metric_snapshots(reversed(daily_snapshots)),
        "weekly": serialize_metric_snapshots(weekly_queryset.order_by("snapshot_date")),
    }


def sync_company_metric_snapshot(company, stock=None, snapshot_date=None):
    symbol = yahoo_symbol_for_company(company)
    stock = stock or yf.Ticker(symbol)

    try:
        info = stock.get_info() or {}
    except Exception as exc:
        logger.warning("Could not fetch metric snapshot for %s: %s", symbol, exc)
        return None

    source_currency = detect_base_currency(company, info.get("currency"))
    profile_metrics = {field: info.get(field) for field in METRIC_FIELD_MAP}
    return persist_metric_snapshot(
        company,
        profile_metrics,
        source_currency,
        snapshot_date=snapshot_date,
    )

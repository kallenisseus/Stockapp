import logging
from datetime import timedelta

from django.db import transaction
from django.db.models import Max
from django.utils import timezone
import pandas as pd
import yfinance as yf

from stockapp.currency import detect_base_currency
from stocks.market_data import yahoo_symbol_for_company
from stocks.models import StoredPriceBar, StoredPriceSyncMarker

from .constants import MARKET_TZ
from .shared import coerce_date, coerce_float, coerce_int, price_boundaries

logger = logging.getLogger(__name__)
INCREMENTAL_SYNC_OVERLAP_DAYS = 10


def normalize_history_frame(history_frame):
    if history_frame is None or history_frame.empty:
        return []

    frame = history_frame.copy()
    index = pd.to_datetime(frame.index, errors="coerce")
    if getattr(index, "tz", None) is None:
        index = index.tz_localize("UTC")
    frame.index = index.tz_convert(MARKET_TZ)

    rows = []
    for index_value, row in frame.iterrows():
        open_value = coerce_float(row.get("Open"))
        high_value = coerce_float(row.get("High"))
        low_value = coerce_float(row.get("Low"))
        close_value = coerce_float(row.get("Close"))
        if None in {open_value, high_value, low_value, close_value}:
            continue

        rows.append(
            {
                "date": index_value.date(),
                "open": round(open_value, 4),
                "high": round(high_value, 4),
                "low": round(low_value, 4),
                "close": round(close_value, 4),
                "volume": coerce_int(row.get("Volume")),
            }
        )
    return rows


def aggregate_weekly_price_rows(rows):
    weekly = {}
    for row in sorted(rows, key=lambda item: coerce_date(item["date"])):
        row_date = coerce_date(row["date"])
        iso_year, iso_week, _iso_weekday = row_date.isocalendar()
        key = (iso_year, iso_week)
        entry = weekly.get(key)

        if entry is None:
            weekly[key] = {
                "date": row_date,
                "open": float(row["open"]),
                "high": float(row["high"]),
                "low": float(row["low"]),
                "close": float(row["close"]),
                "volume": int(row["volume"] or 0),
            }
            continue

        entry["date"] = row_date
        entry["high"] = max(entry["high"], float(row["high"]))
        entry["low"] = min(entry["low"], float(row["low"]))
        entry["close"] = float(row["close"])
        entry["volume"] = int(entry["volume"] or 0) + int(row["volume"] or 0)

    return list(sorted(weekly.values(), key=lambda item: item["date"]))


def replace_company_price_history(company, daily_rows, source_currency, reference_date=None):
    boundaries = price_boundaries(reference_date)
    recent_daily = []
    older_daily = []

    for row in daily_rows:
        row_date = coerce_date(row["date"])
        if row_date < boundaries["oldest_allowed"]:
            continue
        if row_date >= boundaries["daily_storage_start"]:
            recent_daily.append({**row, "date": row_date})
        else:
            older_daily.append({**row, "date": row_date})

    weekly_rows = aggregate_weekly_price_rows(older_daily)
    objects = [
        StoredPriceBar(
            company=company,
            granularity=StoredPriceBar.GRANULARITY_DAILY,
            bar_date=row["date"],
            source_currency=source_currency,
            open=row["open"],
            high=row["high"],
            low=row["low"],
            close=row["close"],
            volume=row["volume"],
        )
        for row in recent_daily
    ] + [
        StoredPriceBar(
            company=company,
            granularity=StoredPriceBar.GRANULARITY_WEEKLY,
            bar_date=row["date"],
            source_currency=source_currency,
            open=row["open"],
            high=row["high"],
            low=row["low"],
            close=row["close"],
            volume=row["volume"],
        )
        for row in weekly_rows
    ]

    with transaction.atomic():
        StoredPriceBar.objects.filter(company=company).delete()
        if objects:
            StoredPriceBar.objects.bulk_create(objects, batch_size=1000)

    return {
        "daily_count": len(recent_daily),
        "weekly_count": len(weekly_rows),
    }


def get_price_sync_marker(company):
    return StoredPriceSyncMarker.objects.filter(company=company).first()


def get_company_price_source_currency(company, fallback="USD"):
    marker = get_price_sync_marker(company)
    if marker and marker.source_currency:
        return marker.source_currency

    latest_currency = (
        StoredPriceBar.objects.filter(company=company)
        .order_by("-bar_date")
        .values_list("source_currency", flat=True)
        .first()
    )
    return latest_currency or fallback


def serialize_price_bars(rows):
    serialized = []
    for row in rows:
        row_date = coerce_date(row.get("date") or row.get("bar_date"))
        serialized.append(
            {
                "date": row_date.isoformat(),
                "open": round(float(row["open"]), 4),
                "high": round(float(row["high"]), 4),
                "low": round(float(row["low"]), 4),
                "close": round(float(row["close"]), 4),
                "volume": coerce_int(row.get("volume")),
            }
        )
    return serialized


def get_company_price_history(company, period, reference_date=None):
    boundaries = price_boundaries(reference_date)

    if period == "1y":
        queryset = StoredPriceBar.objects.filter(
            company=company,
            granularity=StoredPriceBar.GRANULARITY_DAILY,
            bar_date__gte=boundaries["daily_cutoff"],
        ).order_by("bar_date")
        return serialize_price_bars(
            queryset.values("bar_date", "open", "high", "low", "close", "volume")
        )

    if period == "5y":
        weekly_queryset = StoredPriceBar.objects.filter(
            company=company,
            granularity=StoredPriceBar.GRANULARITY_WEEKLY,
        ).order_by("bar_date")
        daily_queryset = StoredPriceBar.objects.filter(
            company=company,
            granularity=StoredPriceBar.GRANULARITY_DAILY,
            bar_date__gte=boundaries["daily_storage_start"],
        ).order_by("bar_date")

        recent_weekly = aggregate_weekly_price_rows(
            [
                {
                    "date": row["bar_date"],
                    "open": row["open"],
                    "high": row["high"],
                    "low": row["low"],
                    "close": row["close"],
                    "volume": row["volume"],
                }
                for row in daily_queryset.values("bar_date", "open", "high", "low", "close", "volume")
            ]
        )
        older_weekly = [
            {
                "date": row["bar_date"],
                "open": row["open"],
                "high": row["high"],
                "low": row["low"],
                "close": row["close"],
                "volume": row["volume"],
            }
            for row in weekly_queryset.values("bar_date", "open", "high", "low", "close", "volume")
        ]
        return serialize_price_bars(older_weekly + recent_weekly)

    raise ValueError(f"Unsupported stored price period: {period}")


def _current_price_counts(company):
    return {
        "daily_count": StoredPriceBar.objects.filter(
            company=company,
            granularity=StoredPriceBar.GRANULARITY_DAILY,
        ).count(),
        "weekly_count": StoredPriceBar.objects.filter(
            company=company,
            granularity=StoredPriceBar.GRANULARITY_WEEKLY,
        ).count(),
    }


def _bulk_upsert_price_bars(company, granularity, rows, source_currency):
    if not rows:
        return 0

    now = timezone.now()
    objects = [
        StoredPriceBar(
            company=company,
            granularity=granularity,
            bar_date=coerce_date(row["date"]),
            source_currency=source_currency,
            open=float(row["open"]),
            high=float(row["high"]),
            low=float(row["low"]),
            close=float(row["close"]),
            volume=coerce_int(row.get("volume")),
            fetched_at=now,
        )
        for row in rows
    ]
    StoredPriceBar.objects.bulk_create(
        objects,
        batch_size=1000,
        update_conflicts=True,
        update_fields=[
            "source_currency",
            "open",
            "high",
            "low",
            "close",
            "volume",
            "fetched_at",
        ],
        unique_fields=["company", "granularity", "bar_date"],
    )
    return len(objects)


def _upsert_incremental_daily_rows(company, rows, source_currency, reference_date=None):
    boundaries = price_boundaries(reference_date)
    eligible_daily_rows = []

    for row in rows:
        row_date = coerce_date(row["date"])
        if row_date < boundaries["oldest_allowed"]:
            continue
        if row_date >= boundaries["daily_storage_start"]:
            eligible_daily_rows.append({**row, "date": row_date})

    return _bulk_upsert_price_bars(
        company,
        StoredPriceBar.GRANULARITY_DAILY,
        eligible_daily_rows,
        source_currency,
    )


def _roll_older_daily_into_weekly(company, source_currency, reference_date=None):
    boundaries = price_boundaries(reference_date)
    archival_daily_rows = [
        {
            "date": row["bar_date"],
            "open": row["open"],
            "high": row["high"],
            "low": row["low"],
            "close": row["close"],
            "volume": row["volume"],
        }
        for row in StoredPriceBar.objects.filter(
            company=company,
            granularity=StoredPriceBar.GRANULARITY_DAILY,
            bar_date__gte=boundaries["oldest_allowed"],
            bar_date__lt=boundaries["daily_storage_start"],
        )
        .order_by("bar_date")
        .values("bar_date", "open", "high", "low", "close", "volume")
    ]

    weekly_rows = aggregate_weekly_price_rows(archival_daily_rows)
    _bulk_upsert_price_bars(
        company,
        StoredPriceBar.GRANULARITY_WEEKLY,
        weekly_rows,
        source_currency,
    )

    StoredPriceBar.objects.filter(
        company=company,
        granularity=StoredPriceBar.GRANULARITY_DAILY,
        bar_date__lt=boundaries["daily_storage_start"],
    ).delete()
    StoredPriceBar.objects.filter(
        company=company,
        granularity=StoredPriceBar.GRANULARITY_WEEKLY,
        bar_date__lt=boundaries["oldest_allowed"],
    ).delete()

    return len(weekly_rows)


def sync_company_price_history(company, stock=None, force_full=False):
    symbol = yahoo_symbol_for_company(company)
    stock = stock or yf.Ticker(symbol)
    boundaries = price_boundaries()

    try:
        fast_currency = getattr(stock, "fast_info", {}).get("currency")
    except Exception:
        fast_currency = None
    source_currency = detect_base_currency(company, fast_currency)

    marker, _created = StoredPriceSyncMarker.objects.get_or_create(
        company=company,
        defaults={"source_currency": source_currency},
    )
    latest_known_bar = marker.last_bar_date or (
        StoredPriceBar.objects.filter(company=company).aggregate(last_bar=Max("bar_date"))["last_bar"]
    )

    sync_mode = "full" if force_full or latest_known_bar is None else "incremental"
    latest_bar_date = latest_known_bar

    try:
        if sync_mode == "full":
            history_frame = stock.history(period="5y", interval="1d", auto_adjust=False, prepost=False)
            if history_frame.empty:
                counts = _current_price_counts(company)
            else:
                rows = normalize_history_frame(history_frame)
                counts = replace_company_price_history(company, rows, source_currency)
                latest_bar_date = max((coerce_date(row["date"]) for row in rows), default=latest_bar_date)
        else:
            incremental_start = max(
                boundaries["oldest_allowed"],
                latest_known_bar - timedelta(days=INCREMENTAL_SYNC_OVERLAP_DAYS),
            )
            incremental_end = boundaries["reference_date"] + timedelta(days=1)
            incremental_frame = stock.history(
                start=incremental_start.isoformat(),
                end=incremental_end.isoformat(),
                interval="1d",
                auto_adjust=False,
                prepost=False,
            )
            incremental_rows = [
                row
                for row in normalize_history_frame(incremental_frame)
                if incremental_start <= coerce_date(row["date"]) <= incremental_end
            ]

            with transaction.atomic():
                _upsert_incremental_daily_rows(
                    company,
                    incremental_rows,
                    source_currency,
                    reference_date=boundaries["reference_date"],
                )
                _roll_older_daily_into_weekly(
                    company,
                    source_currency,
                    reference_date=boundaries["reference_date"],
                )
            counts = _current_price_counts(company)
            incremental_dates = [coerce_date(row["date"]) for row in incremental_rows if row.get("date")]
            latest_bar_date = max([latest_bar_date] + incremental_dates) if incremental_dates else latest_bar_date
    except Exception as exc:
        logger.warning("Could not sync price history for %s: %s", symbol, exc)
        counts = _current_price_counts(company)
        return {**counts, "sync_mode": "failed"}

    marker.source_currency = source_currency
    marker.last_synced_at = timezone.now()
    marker.last_bar_date = latest_bar_date
    marker.save(update_fields=["source_currency", "last_synced_at", "last_bar_date", "updated_at"])

    return {
        **counts,
        "sync_mode": sync_mode,
        "last_bar_date": latest_bar_date.isoformat() if latest_bar_date else None,
    }

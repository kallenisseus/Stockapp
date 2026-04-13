import logging
from datetime import timedelta

from django.core.cache import cache
from django.utils import timezone
import pandas as pd
import yfinance as yf

from stockapp.currency import (
    convert_ohlc_series,
    detect_base_currency,
)
from stocks.charting import build_tick_positions
from stocks.history_store import (
    get_company_price_history,
    get_company_price_source_currency,
    get_price_sync_marker,
    sync_company_price_history,
)

from .market_quotes import sanitized_symbol, yahoo_symbol_for_company

logger = logging.getLogger(__name__)

CHART_PERIODS = {
    "1d": ("1d", "1m"),
    "1w": ("5d", "5m"),
    "1mo": ("1mo", "15m"),
    "1y": ("1y", "1d"),
    "5y": ("5y", "1d"),
}

INITIAL_STORED_PERIODS = ("5y", "1y")
SHORT_PERIODS = {"1d", "1w", "1mo"}
LONG_TERM_PERIODS = {"1y", "5y"}
CHART_CACHE_KEY_VERSION = "v12"
LONG_TERM_SYNC_PERIOD = timedelta(hours=12)


def compute_change(dataset):
    if not dataset:
        return 0.0, 0.0
    first_close = dataset[0]["close"]
    last_close = dataset[-1]["close"]
    price_change = last_close - first_close
    percent_change = (price_change / first_close * 100) if first_close != 0 else 0.0
    return round(price_change, 2), round(percent_change, 2)


def fetch_live_period_dataset(stock, yahoo_symbol, period, yf_period, interval, source_currency):
    try:
        data = stock.history(period=yf_period, interval=interval, auto_adjust=False, prepost=False)
        if data.empty:
            raise ValueError(f"No data returned for {yahoo_symbol} ({period})")

        if getattr(data.index, "tz", None) is None:
            data.index = data.index.tz_localize("UTC")
        data.index = data.index.tz_convert("Europe/Stockholm")
        historical_data = [
            {
                "date": index.isoformat(),
                "open": round(float(row["Open"]), 4),
                "high": round(float(row["High"]), 4),
                "low": round(float(row["Low"]), 4),
                "close": round(float(row["Close"]), 4),
                "volume": int(row["Volume"]) if not pd.isna(row.get("Volume")) else None,
            }
            for index, row in data.iterrows()
        ]
        return {
            "ohlc_raw": historical_data,
            "tick_positions": build_tick_positions(historical_data, period),
            "source_currency": source_currency,
        }
    except Exception as exc:
        logger.error("Error fetching %s (%s): %s", yahoo_symbol, period, exc)
        return {
            "ohlc_raw": [],
            "tick_positions": [],
            "source_currency": source_currency,
        }


def resolve_stock_source_currency(stock, company):
    try:
        fast_info = getattr(stock, "fast_info", {}) or {}
        fast_currency = fast_info.get("currency")
    except Exception:
        fast_currency = None
    return detect_base_currency(company, fast_currency)


def _cache_key(yahoo_symbol, period):
    return f"stock_data_raw_{CHART_CACHE_KEY_VERSION}_{sanitized_symbol(yahoo_symbol)}_{period}"


def _cached_period_data(yahoo_symbol, period):
    return cache.get(_cache_key(yahoo_symbol, period))


def _store_cached_period_data(yahoo_symbol, period, payload):
    cache.set(_cache_key(yahoo_symbol, period), payload, 3600)


def _build_period_payload(raw_payload, selected_currency, fallback_source_currency):
    period_source_currency = raw_payload.get("source_currency", fallback_source_currency)
    converted_ohlc = convert_ohlc_series(
        raw_payload.get("ohlc_raw", []),
        period_source_currency,
        selected_currency,
    )
    change_price, change_percent = compute_change(converted_ohlc)
    return {
        "ohlc": converted_ohlc,
        "tick_positions": raw_payload.get("tick_positions", []),
        "change_price": change_price,
        "change_percent": change_percent,
    }


def _build_stored_period_raw(company, period, source_currency):
    stored_rows = get_company_price_history(company, period)
    if not stored_rows:
        return None
    return {
        "ohlc_raw": stored_rows,
        "tick_positions": build_tick_positions(stored_rows, period),
        "source_currency": source_currency,
    }


def _empty_period_raw(source_currency):
    return {
        "ohlc_raw": [],
        "tick_positions": [],
        "source_currency": source_currency,
    }


def _should_refresh_long_term(company):
    marker = get_price_sync_marker(company)
    if marker is None or marker.last_synced_at is None:
        return True
    if marker.last_bar_date is None:
        return True

    today = timezone.localdate()
    if marker.last_synced_at.date() < today and marker.last_bar_date < today:
        return True

    now = timezone.now()
    return now - marker.last_synced_at >= LONG_TERM_SYNC_PERIOD


def _invalidate_period_cache(yahoo_symbol, periods):
    for period in periods:
        cache.delete(_cache_key(yahoo_symbol, period))


def build_initial_stock_period_data(company, selected_currency):
    yahoo_symbol = yahoo_symbol_for_company(company)
    source_currency = get_company_price_source_currency(
        company,
        fallback=detect_base_currency(company, None),
    )

    all_data = {}
    for period in INITIAL_STORED_PERIODS:
        raw_payload = _cached_period_data(yahoo_symbol, period)
        if raw_payload is None:
            raw_payload = _build_stored_period_raw(company, period, source_currency)
            if raw_payload is not None:
                _store_cached_period_data(yahoo_symbol, period, raw_payload)

        all_data[period] = _build_period_payload(
            raw_payload or _empty_period_raw(source_currency),
            selected_currency,
            source_currency,
        )

    return all_data


def build_background_stock_period_data(company, selected_currency):
    yahoo_symbol = yahoo_symbol_for_company(company)
    stock = yf.Ticker(yahoo_symbol)
    source_currency = resolve_stock_source_currency(stock, company)
    should_refresh_long_term = _should_refresh_long_term(company)

    if should_refresh_long_term:
        sync_company_price_history(company, stock=stock)
        source_currency = get_company_price_source_currency(company, fallback=source_currency)
        _invalidate_period_cache(yahoo_symbol, LONG_TERM_PERIODS)

    all_data = {}

    for period, (yf_period, interval) in CHART_PERIODS.items():
        cached_data = _cached_period_data(yahoo_symbol, period)

        if cached_data is None:
            if period in SHORT_PERIODS:
                cached_data = fetch_live_period_dataset(
                    stock,
                    yahoo_symbol,
                    period,
                    yf_period,
                    interval,
                    source_currency,
                )
            else:
                cached_data = _build_stored_period_raw(company, period, source_currency)
                if cached_data is None:
                    cached_data = fetch_live_period_dataset(
                        stock,
                        yahoo_symbol,
                        period,
                        yf_period,
                        interval,
                        source_currency,
                    )
            _store_cached_period_data(yahoo_symbol, period, cached_data)

        all_data[period] = _build_period_payload(
            cached_data,
            selected_currency,
            source_currency,
        )

    return all_data


def build_stock_period_data(company, selected_currency):
    return build_background_stock_period_data(company, selected_currency)

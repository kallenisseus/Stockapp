from urllib.parse import unquote
import json
import logging

from django.core.cache import cache
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
import pandas as pd
import yfinance as yf

from search.models import Company
from stockapp.currency import (
    convert_ohlc_series,
    currency_symbol,
    detect_base_currency,
    normalize_target_currency,
)
from stocks.services import sanitized_symbol, yahoo_symbol_for_company
from users.services import get_or_create_preferences

logger = logging.getLogger(__name__)


def ticker_creation(all_data):
    tickers = {}
    for period, dataset in all_data.items():
        if not dataset:
            tickers[period] = []
            continue

        dates = pd.to_datetime(
            [point["date"] for point in dataset],
            errors="coerce",
            utc=True,
        ).tz_convert("Europe/Stockholm")
        dates = pd.Series(dates)

        if dates.empty:
            tickers[period] = []
            continue

        if period == "1d":
            filtered = dates[(dates.dt.minute == 0) & (dates.dt.hour >= 9) & (dates.dt.hour <= 24)]
            fmt = "%H:%M"
        elif period in {"1w", "1mo"}:
            filtered = dates.groupby(dates.dt.date).first()
            fmt = "%d %b"
        elif period == "1y":
            filtered = dates.groupby([dates.dt.year, dates.dt.month]).first()
            fmt = "%b %y"
        elif period == "5y":
            filtered = dates.groupby(dates.dt.year).first()
            fmt = "%Y"
        else:
            filtered = dates
            fmt = "%Y-%m-%d"

        sampled = filtered.iloc[::1]
        tickers[period] = [
            {
                "ts": int(d.timestamp() * 1000),
                "label": d.strftime(fmt),
            }
            for d in sampled
        ]

    return tickers


def compute_change(dataset):
    if not dataset:
        return 0.0, 0.0
    first_close = dataset[0]["close"]
    last_close = dataset[-1]["close"]
    price_change = last_close - first_close
    percent_change = (price_change / first_close * 100) if first_close != 0 else 0.0
    return round(price_change, 2), round(percent_change, 2)


def stock_detail(request, ticker):
    original_ticker = unquote(ticker).strip()
    company = get_object_or_404(Company, ticker__iexact=original_ticker)

    preference = get_or_create_preferences(request.user)
    selected_currency = normalize_target_currency(getattr(preference, "currency", "USD"))

    yahoo_symbol = yahoo_symbol_for_company(company)
    stock = yf.Ticker(yahoo_symbol)

    try:
        fast_info = getattr(stock, "fast_info", {}) or {}
        fast_currency = fast_info.get("currency")
    except Exception:
        fast_currency = None
    source_currency = detect_base_currency(company, fast_currency)

    all_periods = {
        "1d": ("1d", "1m"),
        "1w": ("5d", "5m"),
        "1mo": ("1mo", "15m"),
        "1y": ("1y", "1d"),
        "5y": ("5y", "1d"),
    }

    all_data = {}

    for period, (yf_period, interval) in all_periods.items():
        cache_key = f"stock_data_raw_{sanitized_symbol(yahoo_symbol)}_{period}"
        cached_data = cache.get(cache_key)

        if not cached_data:
            try:
                data = stock.history(period=yf_period, interval=interval, auto_adjust=False, prepost=False)
                if data.empty:
                    raise Exception(f"No data returned for {yahoo_symbol} ({period})")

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
                    }
                    for index, row in data.iterrows()
                ]

                tickers = ticker_creation({period: historical_data})[period]
                cached_data = {
                    "ohlc_raw": historical_data,
                    "tickers": tickers,
                    "source_currency": source_currency,
                }
                cache.set(cache_key, cached_data, 3600)
                logger.debug(f"Fetched raw {yahoo_symbol} {period}: {len(historical_data)} rows")
            except Exception as exc:
                logger.error(f"Error fetching {yahoo_symbol} ({period}): {exc}")
                cached_data = {
                    "ohlc_raw": [],
                    "tickers": [],
                    "source_currency": source_currency,
                }

        period_source_currency = cached_data.get("source_currency", source_currency)
        converted_ohlc = convert_ohlc_series(
            cached_data.get("ohlc_raw", []),
            period_source_currency,
            selected_currency,
        )
        change_price, change_percent = compute_change(converted_ohlc)

        all_data[period] = {
            "ohlc": converted_ohlc,
            "tickers": cached_data.get("tickers", []),
            "change_price": change_price,
            "change_percent": change_percent,
        }

    context = {
        "company": company,
        "all_data_json": json.dumps(all_data),
        "current_period": "1y",
        "selected_currency": selected_currency,
        "selected_currency_symbol": currency_symbol(selected_currency),
    }

    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return JsonResponse(
            {
                "all_data_json": context["all_data_json"],
                "selected_currency": selected_currency,
            }
        )

    return render(request, "stocks/stock_detail.html", context)

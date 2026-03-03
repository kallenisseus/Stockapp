from django.shortcuts import render, get_object_or_404
from search.models import Company
from urllib.parse import unquote
import json
from django.http import JsonResponse
import yfinance as yf
from django.core.cache import cache
import logging
import re
import pandas as pd

logger = logging.getLogger(__name__)

def ticker_creation(all_data):
    tickers = {}
    for period, dataset in all_data.items():
        if not dataset:
            tickers[period] = []
            continue

        # Convert to Series so .dt works
        dates = pd.to_datetime(
            [point["date"] for point in dataset],
            errors="coerce",
            utc=True
        ).tz_convert("Europe/Stockholm")
        dates = pd.Series(dates)

        if dates.empty:
            tickers[period] = []
            continue

        # Filtering rules (no max_ticks or downsampling - use all filtered)
        if period == "1d":
            # Fixed to Stockholm opening hours (9-17:30)
            filtered = dates[
                (dates.dt.minute == 0) & 
                (dates.dt.hour >= 9) &
                (dates.dt.hour <= 24)
            ]
            fmt = "%H:%M"

        elif period == "1w":
            filtered = dates.groupby(dates.dt.date).first()
            fmt = "%d %b"

        elif period == "1mo":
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

        # No downsampling - step=1 to use all
        sampled = filtered.iloc[::1]

        # Return list of dicts: { "ts": timestamp_ms, "label": formatted }
        tickers[period] = [
            {
                "ts": int(d.timestamp() * 1000),  # ms
                "label": d.strftime(fmt)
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
    """
    Handles displaying a stock's details + OHLC chart data.
    """
    # 1. Normalize ticker input
    original_ticker = unquote(ticker).strip()
    company = get_object_or_404(Company, ticker__iexact=original_ticker)

    decoded_ticker = company.ticker
    market = getattr(company, 'market', '').lower()

    # Convert to Yahoo Finance format
    decoded_ticker = decoded_ticker.replace(" ", "-")
    if market == 'nasdaq stockholm':
        decoded_ticker += ".ST"

    # 2. Define all periods we support
    all_periods = {
        "1d": ("1d", "1m"),
        "1w": ("5d", "5m"),
        "1mo": ("1mo", "15m"),
        "1y": ("1y", "1d"),
        "5y": ("5y", "1d"),
    }

    # 3. Prepare dictionary to hold all datasets and derived values
    all_data = {}

    for period, (yf_period, interval) in all_periods.items():
        # Sanitize cache key
        cache_key = f"stock_data_{re.sub(r'[^a-zA-Z0-9.-]', '_', decoded_ticker)}_{period}"

        # Try cache first (now caches the full dict with derived values)
        cached_data = cache.get(cache_key)

        if cached_data:
            all_data[period] = cached_data
            logger.info(f"Cache hit for {decoded_ticker} {period}")
            continue

        # Fetch if cache miss
        try:
            stock = yf.Ticker(decoded_ticker)
            data = stock.history(period=yf_period, interval=interval, auto_adjust=False, prepost=False)

            if data.empty:
                raise Exception(f"No data returned for {decoded_ticker} ({period})")

            # Ensure timezone is Stockholm
            data.index = data.index.tz_convert("Europe/Stockholm")

            # Transform into JSON-serializable list of dicts
            historical_data = [
                {
                    "date": index.isoformat(),
                    "open": round(float(row["Open"]), 2),
                    "high": round(float(row["High"]), 2),
                    "low": round(float(row["Low"]), 2),
                    "close": round(float(row["Close"]), 2),
                }
                for index, row in data.iterrows()
            ]

            # Compute derived values
            tickers = ticker_creation({period: historical_data})[period]  # Per-period call for simplicity
            change_price, change_percent = compute_change(historical_data)

            # Bundle into dict for caching
            cached_data = {
                "ohlc": historical_data,
                "tickers": tickers,
                "change_price": change_price,
                "change_percent": change_percent,
            }

            # Cache the full bundle for 1 hour
            cache.set(cache_key, cached_data, 3600)
            logger.info(f"Fetched and computed {decoded_ticker} {period}: {len(historical_data)} items")

        except Exception as e:
            logger.error(f"Error fetching {decoded_ticker} ({period}): {e}")
            cached_data = {
                "ohlc": [],
                "tickers": [],
                "change_price": 0.0,
                "change_percent": 0.0,
            }

        # Store in all_data
        all_data[period] = cached_data

    # 4. Pass everything to the template
    context = {
        "company": company,
        "all_data_json": json.dumps(all_data),
        "current_period": "1y",
    }

    # Return JSON only for Ajax (optional)
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return JsonResponse({"all_data_json": context["all_data_json"]})

    return render(request, "stocks/stock_detail.html", context)
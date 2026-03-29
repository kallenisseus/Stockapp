import re

from django.core.cache import cache
import yfinance as yf

from stockapp.currency import convert_amount, detect_base_currency


def yahoo_symbol_for_company(company):
    ticker = (company.ticker or "").strip().replace(" ", "-").replace("/", "-")
    market = (getattr(company, "market", "") or "").lower().strip()
    if market == "nasdaq stockholm" and not ticker.endswith(".ST"):
        ticker += ".ST"
    return ticker


def sanitized_symbol(symbol):
    return re.sub(r"[^a-zA-Z0-9.-]", "_", symbol)


def raw_quote_for_company(company):
    symbol = yahoo_symbol_for_company(company)
    cache_key = f"stock_quote_raw_{sanitized_symbol(symbol)}"
    cached = cache.get(cache_key)
    if cached is not None:
        return None if cached is False else cached

    try:
        ticker = yf.Ticker(symbol)
        data = ticker.history(period="2d", interval="1d", auto_adjust=False, prepost=False)
        if data.empty:
            cache.set(cache_key, False, timeout=300)
            return None

        source_currency = detect_base_currency(
            company, getattr(ticker, "fast_info", {}).get("currency")
        )
        current_price = float(data["Close"].iloc[-1])
        previous_close = float(data["Close"].iloc[-2]) if len(data) > 1 else current_price
    except Exception:
        cache.set(cache_key, False, timeout=300)
        return None

    payload = {
        "symbol": symbol,
        "source_currency": source_currency,
        "current_price": current_price,
        "previous_close": previous_close,
    }
    cache.set(cache_key, payload, timeout=300)
    return payload


def converted_quote_for_company(company, target_currency):
    raw = raw_quote_for_company(company)
    if not raw:
        return None

    current_converted = convert_amount(
        raw["current_price"], raw["source_currency"], target_currency, precision=2
    )
    previous_converted = convert_amount(
        raw["previous_close"], raw["source_currency"], target_currency, precision=2
    )
    if previous_converted:
        change_percent = round(
            ((current_converted - previous_converted) / previous_converted) * 100, 2
        )
    else:
        change_percent = 0.0

    return {
        "source_currency": raw["source_currency"],
        "current_price": current_converted,
        "previous_close": previous_converted,
        "change_price": round(current_converted - previous_converted, 2),
        "change_percent": change_percent,
    }

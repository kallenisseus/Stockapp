

from django.core.cache import cache
import yfinance as yf

# 3 indices
INDEX_TICKERS = {
    "OMX Stockholm 30": "^OMX",
    "Nasdaq": "^IXIC",
    "S&P 500": "^GSPC",
    "FTSE 100": "^FTSE",
    "DAX": "^GDAXI",
    "Hang Seng": "^HSI",
}

def fetch_index_change(symbol):
    """Fetch latest percent change for a given ticker."""
    try:
        data = yf.Ticker(symbol).history(period="2d")
        if data.empty or len(data) < 2:
            return 0.0
        last_close = data["Close"].iloc[-1]
        prev_close = data["Close"].iloc[-2]
        change = ((last_close - prev_close) / prev_close) * 100
        return round(change, 2)
    except Exception:
        return None

def stock_indexes(request):
    """Return cached index data, fetch fresh if cache expired."""
    indexes = cache.get("market_indexes")

    if indexes is None:
        fresh_indexes = []
        for name, symbol in INDEX_TICKERS.items():
            change = fetch_index_change(symbol)
            if change is not None:
                fresh_indexes.append({"name": name, "change": change})

        if fresh_indexes:
            cache.set("market_indexes", fresh_indexes, timeout=70)  # 70 seconds cache
            indexes = fresh_indexes
        else:
            # fallback to last cached values if fetch fails
            indexes = cache.get("market_indexes_last", [])

    # always keep last known good data
    if indexes:
        cache.set("market_indexes_last", indexes, None)

    return {"indexes": indexes}

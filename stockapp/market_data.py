from django.core.cache import cache
import yfinance as yf

INDEX_TICKERS = {
    "OMX Stockholm 30": "^OMX",
    "Nasdaq": "^IXIC",
    "S&P 500": "^GSPC",
    "FTSE 100": "^FTSE",
    "DAX": "^GDAXI",
    "Hang Seng": "^HSI",
}

def get_market_indexes():
    indexes = cache.get("market_indexes")
    if indexes is not None:
        return indexes

    fresh = []
    for name, symbol in INDEX_TICKERS.items():
        try:
            data = yf.Ticker(symbol).history(period="2d")
            if len(data) < 2:
                continue
            last_close = data["Close"].iloc[-1]
            prev_close = data["Close"].iloc[-2]
            change = round(((last_close - prev_close) / prev_close) * 100, 2)
            fresh.append({"name": name, "change": change})
        except Exception:
            pass

    if fresh:
        cache.set("market_indexes", fresh, timeout=70)
        cache.set("market_indexes_last", fresh, None)
        return fresh

    return cache.get("market_indexes_last", [])

from django.core.cache import cache
import yfinance as yf

SUPPORTED_CURRENCIES = (
    "USD",
    "EUR",
    "SEK",
    "GBP",
    "NOK",
    "DKK",
    "CHF",
    "JPY",
    "CNY",
)

CURRENCY_SYMBOLS = {
    "USD": "$",
    "EUR": "EUR ",
    "SEK": "SEK ",
    "GBP": "GBP ",
    "NOK": "NOK ",
    "DKK": "DKK ",
    "CHF": "CHF ",
    "JPY": "JPY ",
    "CNY": "CNY ",
}

MARKET_DEFAULT_CURRENCY = {
    "nasdaq stockholm": "SEK",
    "global": "USD",
}

FALLBACK_USD_RATES = {
    "USD": 1.0,
    "EUR": 0.92,
    "SEK": 10.3,
    "GBP": 0.79,
    "NOK": 10.7,
    "DKK": 6.9,
    "CHF": 0.89,
    "JPY": 149.0,
    "CNY": 7.2,
}


def normalize_source_currency(code):
    if not code:
        return "USD", 1.0

    raw = str(code).strip()
    if raw == "GBp":
        return "GBP", 0.01

    normalized = raw.upper()
    if normalized == "GBP":
        return "GBP", 1.0
    if normalized == "GBX":
        return "GBP", 0.01
    if normalized == "ZAC":
        return "ZAR", 0.01

    return normalized, 1.0


def normalize_target_currency(code):
    if not code:
        return "USD"
    normalized = str(code).upper()
    if normalized in SUPPORTED_CURRENCIES:
        return normalized
    return "USD"


def _fallback_rate(source_currency, target_currency):
    if source_currency not in FALLBACK_USD_RATES or target_currency not in FALLBACK_USD_RATES:
        return 1.0
    return FALLBACK_USD_RATES[target_currency] / FALLBACK_USD_RATES[source_currency]


def _fetch_rate(source_currency, target_currency):
    if source_currency == target_currency:
        return 1.0

    pair = f"{source_currency}{target_currency}=X"
    try:
        data = yf.Ticker(pair).history(period="1d", interval="1d")
        if not data.empty:
            return float(data["Close"].iloc[-1])
    except Exception:
        pass

    try:
        # Fallback via USD cross if direct pair is unavailable.
        to_usd = yf.Ticker(f"{source_currency}USD=X").history(period="1d", interval="1d")
        from_usd = yf.Ticker(f"USD{target_currency}=X").history(period="1d", interval="1d")
        if not to_usd.empty and not from_usd.empty:
            return float(to_usd["Close"].iloc[-1]) * float(from_usd["Close"].iloc[-1])
    except Exception:
        pass

    return _fallback_rate(source_currency, target_currency)


def get_conversion_rate(source_currency, target_currency):
    source_currency, _ = normalize_source_currency(source_currency)
    target_currency = normalize_target_currency(target_currency)
    cache_key = f"fx_rate_{source_currency}_{target_currency}"
    rate = cache.get(cache_key)
    if rate is not None:
        return rate

    rate = _fetch_rate(source_currency, target_currency)
    cache.set(cache_key, rate, timeout=1800)
    return rate


def convert_amount(amount, source_currency, target_currency, precision=2):
    if amount is None:
        return None

    source_currency, source_multiplier = normalize_source_currency(source_currency)
    target_currency = normalize_target_currency(target_currency)
    rate = get_conversion_rate(source_currency, target_currency)
    converted = float(amount) * source_multiplier * rate
    return round(converted, precision)


def convert_ohlc_series(ohlc_rows, source_currency, target_currency):
    normalized_source, source_multiplier = normalize_source_currency(source_currency)
    normalized_target = normalize_target_currency(target_currency)
    rate = get_conversion_rate(normalized_source, normalized_target)

    converted = []
    for row in ohlc_rows:
        converted.append(
            {
                "date": row["date"],
                "open": round(float(row["open"]) * source_multiplier * rate, 4),
                "high": round(float(row["high"]) * source_multiplier * rate, 4),
                "low": round(float(row["low"]) * source_multiplier * rate, 4),
                "close": round(float(row["close"]) * source_multiplier * rate, 4),
                "volume": int(row["volume"]) if row.get("volume") is not None else None,
            }
        )
    return converted


def detect_base_currency(company, yahoo_currency=None):
    if yahoo_currency:
        source, _ = normalize_source_currency(yahoo_currency)
        return source
    market = (getattr(company, "market", "") or "").lower().strip()
    return MARKET_DEFAULT_CURRENCY.get(market, "USD")


def currency_symbol(currency):
    normalized = normalize_target_currency(currency)
    return CURRENCY_SYMBOLS.get(normalized, normalized)


def format_currency(amount, currency, precision=2):
    if amount is None:
        return "-"
    symbol = currency_symbol(currency)
    return f"{symbol}{float(amount):,.{precision}f}"

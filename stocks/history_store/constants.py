PRICE_HISTORY_YEARS = 5
PRICE_DAILY_LOOKBACK_DAYS = 365
METRIC_HISTORY_YEARS = 5
METRIC_DAILY_RETENTION = 7
MARKET_TZ = "Europe/Stockholm"

METRIC_FIELD_MAP = {
    "trailingPE": "trailing_pe",
    "forwardPE": "forward_pe",
    "priceToBook": "price_to_book",
    "marketCap": "market_cap",
    "enterpriseValue": "enterprise_value",
    "dividendYield": "dividend_yield",
    "beta": "beta",
    "fiftyTwoWeekHigh": "fifty_two_week_high",
    "fiftyTwoWeekLow": "fifty_two_week_low",
    "regularMarketVolume": "regular_market_volume",
}

METRIC_DISPLAY_FIELDS = (
    ("trailing_pe", "Trailing P/E"),
    ("forward_pe", "Forward P/E"),
    ("price_to_book", "Price / Book"),
    ("market_cap", "Market Cap"),
    ("enterprise_value", "Enterprise Value"),
    ("dividend_yield", "Dividend Yield"),
    ("beta", "Beta"),
    ("fifty_two_week_high", "52W High"),
    ("fifty_two_week_low", "52W Low"),
    ("regular_market_volume", "Volume"),
)

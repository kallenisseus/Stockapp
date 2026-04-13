import re


def yahoo_symbol_for_company(company):
    ticker = (company.ticker or "").strip().replace(" ", "-").replace("/", "-")
    market = (getattr(company, "market", "") or "").lower().strip()
    if market == "nasdaq stockholm" and not ticker.endswith(".ST"):
        ticker += ".ST"
    return ticker


def sanitized_symbol(symbol):
    return re.sub(r"[^a-zA-Z0-9.-]", "_", symbol)

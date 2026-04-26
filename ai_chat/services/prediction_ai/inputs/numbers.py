"""Prediction input: portfolio, prices, position state, and user stock memory."""

from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from stocks.services.ai_context import build_home_ai_context
from users.models import UserWatchlist
from users.portfolio import build_portfolio_summary, fetch_trade_transaction_page

from ai_chat.services.prediction_ai.store import ensure_stock_memory_for_watchlist

MAX_RECENT_WATCHLIST_ADDITIONS = 4
WATCHLIST_ADDITION_LOOKBACK_DAYS = 30


def to_decimal(value):
    if value in (None, ""):
        return None
    try:
        return Decimal(str(value))
    except Exception:
        return None


def fetch_watchlist_snapshot(companies, target_currency, *, fast_mode=True, force_refresh=False):
    """Fetch the latest watchlist stock snapshot used by prediction."""
    return build_home_ai_context(
        companies,
        target_currency,
        fast_mode=fast_mode,
        force_refresh=force_refresh,
    )


def fetch_portfolio_snapshot(user, *, transaction_limit=20):
    """Fetch current paper-portfolio state and recent transactions."""
    portfolio = build_portfolio_summary(user)
    recent_transactions = fetch_trade_transaction_page(user, limit=transaction_limit)
    return {
        "portfolio": portfolio,
        "recent_transactions": recent_transactions.get("items", []),
    }


def fetch_stock_memory_snapshot(user, companies, target_currency, *, fast_mode=True):
    """Fetch user-specific stock memory for all prediction tickers."""
    return ensure_stock_memory_for_watchlist(
        user,
        companies,
        target_currency,
        fast_mode=fast_mode,
    )


def fetch_recent_watchlist_additions(user, companies):
    """Return a small list of recently added watchlist stocks."""
    if not user or not companies:
        return []

    rows = list(
        UserWatchlist.objects.filter(user=user, company__in=companies)
        .select_related("company")
        .order_by("-created_at", "-id")
    )
    if not rows:
        return []

    cutoff = timezone.now() - timedelta(days=WATCHLIST_ADDITION_LOOKBACK_DAYS)
    recent_rows = [row for row in rows if row.created_at and row.created_at >= cutoff]
    selected = (recent_rows or rows)[:MAX_RECENT_WATCHLIST_ADDITIONS]
    return [
        {
            "ticker": row.company.ticker,
            "name": row.company.name,
            "sector": row.company.sector,
            "added_at": row.created_at.isoformat() if row.created_at else None,
        }
        for row in selected
    ]


def stock_rows_by_ticker(watchlist_universe):
    """Map watchlist stock snapshots by ticker."""
    rows = {}
    for stock in watchlist_universe if isinstance(watchlist_universe, list) else []:
        company = stock.get("company", {}) if isinstance(stock, dict) else {}
        ticker = str(company.get("ticker") or "").strip().upper()
        if ticker:
            rows[ticker] = stock
    return rows


def holdings_by_ticker(portfolio):
    """Map portfolio holdings by ticker."""
    rows = {}
    holdings = portfolio.get("holdings", []) if isinstance(portfolio, dict) else []
    for holding in holdings if isinstance(holdings, list) else []:
        ticker = str(holding.get("ticker") or "").strip().upper()
        if ticker:
            rows[ticker] = holding
    return rows


def allocation_pct(holding, portfolio):
    """Return holding allocation percentage if enough data exists."""
    if holding.get("allocation_pct") is not None:
        return holding.get("allocation_pct")
    market_value = to_decimal(holding.get("market_value"))
    total_value = to_decimal(portfolio.get("total_equity")) or to_decimal(portfolio.get("total_value"))
    if market_value is None or total_value is None or total_value <= 0:
        return None
    return format(((market_value / total_value) * Decimal("100")).quantize(Decimal("0.01")), "f")


def shape_position(holding, portfolio):
    """Shape a current-position packet for one stock."""
    if not holding:
        return {"shares": "0", "allocation_pct": "0", "unrealized_pct": None}
    return {
        "shares": holding.get("quantity") or "0",
        "allocation_pct": allocation_pct(holding, portfolio),
        "unrealized_pct": holding.get("unrealized_gain_loss_pct"),
    }


def volatility_label(stock):
    """Classify simple volatility using beta from the stock snapshot."""
    beta = to_decimal((stock.get("risk") or {}).get("beta")) if isinstance(stock, dict) else None
    if beta is None:
        return "unknown"
    if beta >= Decimal("1.35"):
        return "high"
    if beta <= Decimal("0.80"):
        return "low"
    return "medium"


def shape_market_context(stock):
    """Shape current price, momentum, valuation, and simple risk state."""
    performance = stock.get("performance", {}) if isinstance(stock, dict) else {}
    valuation = stock.get("valuation", {}) if isinstance(stock, dict) else {}
    return {
        "current_price": stock.get("latest_price") if isinstance(stock, dict) else None,
        "return_1d": performance.get("1d"),
        "return_1w": performance.get("1w"),
        "return_1m": performance.get("1m"),
        "return_3m": performance.get("3m"),
        "forward_pe": valuation.get("forward_pe"),
        "volatility_20d": volatility_label(stock or {}),
    }


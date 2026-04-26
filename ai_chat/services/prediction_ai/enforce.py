"""Deterministic enforcement for prediction recommendations.

This module validates LLM intent and computes executable whole-share actions.
It does not choose strategy; it only enforces hard portfolio constraints.
"""

from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal

MAX_SINGLE_POSITION_PCT = Decimal("35.00")
TRIM_TARGET_POSITION_PCT = Decimal("35.00")
RESERVE_FROM_CASH_PCT = Decimal("10.00")
RESERVE_FROM_EQUITY_PCT = Decimal("5.00")
MONEY_STEP = Decimal("0.01")
HOLD_LIKE_ACTIONS = {"hold", "keep_cash", "no_change", "no_action"}


def _to_decimal(value):
    if value in (None, ""):
        return None
    try:
        return Decimal(str(value))
    except Exception:
        return None


def _quantize_money(value):
    return Decimal(value).quantize(MONEY_STEP, rounding=ROUND_HALF_UP)


def _whole_share(value):
    quantity = _to_decimal(value)
    if quantity is None or quantity <= 0:
        return Decimal("0")
    return quantity.to_integral_value(rounding=ROUND_DOWN)


def _format_money(value):
    if value is None:
        return "0.00"
    return format(_quantize_money(value), "f")


def _format_quantity(value):
    return str(int(_whole_share(value)))


def _normalize_action_type(value):
    return str(value or "").strip().lower().replace(" ", "_")


def _normalize_actions(rows):
    actions = rows if isinstance(rows, list) else []
    normalized = []
    seen = set()
    for row in actions:
        if not isinstance(row, dict):
            continue
        ticker = str(row.get("ticker") or "").strip().upper()
        action = _normalize_action_type(row.get("action"))
        if not ticker or not action:
            continue
        key = (ticker, action)
        if key in seen:
            continue
        seen.add(key)
        normalized.append({"ticker": ticker, "action": action})
    return normalized


def _reserve_target_cash(cash_amount, equity_amount):
    cash = _quantize_money(max(_to_decimal(cash_amount) or Decimal("0.00"), Decimal("0.00")))
    equity = _quantize_money(max(_to_decimal(equity_amount) or Decimal("0.00"), Decimal("0.00")))
    reserve_from_cash = _quantize_money((cash * RESERVE_FROM_CASH_PCT) / Decimal("100"))
    reserve_from_equity = _quantize_money((equity * RESERVE_FROM_EQUITY_PCT) / Decimal("100")) if equity > 0 else Decimal("0.00")
    reserve = max(reserve_from_cash, reserve_from_equity)
    return min(reserve, cash)


def _constraint_state_from_compact_context(context):
    """Build constraints from the simplified prediction context shape."""
    if not isinstance(context, dict) or not isinstance(context.get("stocks"), list):
        return None

    portfolio = context.get("portfolio", {}) if isinstance(context.get("portfolio"), dict) else {}
    stocks = context.get("stocks", [])

    available_cash = _quantize_money(_to_decimal(portfolio.get("available_cash")) or Decimal("0.00"))
    total_value = _to_decimal(portfolio.get("total_value")) or available_cash
    equity_for_limits = _quantize_money(total_value if total_value > 0 else available_cash)
    reserve_cash = _reserve_target_cash(available_cash, equity_for_limits)
    investable_cash = _quantize_money(max(available_cash - reserve_cash, Decimal("0.00")))

    holdings_by_ticker = {}
    watchlist_by_ticker = {}
    for stock in stocks:
        if not isinstance(stock, dict):
            continue
        ticker = str(stock.get("ticker") or "").strip().upper()
        if not ticker:
            continue

        market_context = stock.get("market_context", {}) if isinstance(stock.get("market_context"), dict) else {}
        price = _to_decimal(market_context.get("current_price"))
        watchlist_by_ticker[ticker] = {
            "company": {"ticker": ticker},
            "latest_price": _format_money(price) if price is not None else None,
        }

        position = stock.get("current_position", {}) if isinstance(stock.get("current_position"), dict) else {}
        quantity = _whole_share(position.get("shares"))
        if quantity <= 0 or price is None or price <= 0:
            continue

        market_value = _quantize_money(quantity * price)
        allocation_pct = _to_decimal(position.get("allocation_pct"))
        if allocation_pct is None and equity_for_limits > 0:
            allocation_pct = _quantize_money((market_value / equity_for_limits) * Decimal("100"))
        holdings_by_ticker[ticker] = {
            "ticker": ticker,
            "quantity": quantity,
            "price": price,
            "market_value": market_value,
            "allocation_pct": _quantize_money(allocation_pct or Decimal("0.00")),
            "unrealized_pct": _to_decimal(position.get("unrealized_pct")),
        }

    return {
        "available_cash": available_cash,
        "equity_for_limits": equity_for_limits,
        "reserve_cash": reserve_cash,
        "investable_cash": investable_cash,
        "holdings_by_ticker": holdings_by_ticker,
        "watchlist_by_ticker": watchlist_by_ticker,
    }


def build_constraint_state(context):
    """Build hard-constraint state from portfolio/watchlist context."""
    compact_state = _constraint_state_from_compact_context(context)
    if compact_state is not None:
        return compact_state

    portfolio = context.get("portfolio", {}) if isinstance(context, dict) else {}
    holdings = portfolio.get("holdings", []) if isinstance(portfolio, dict) else []
    watchlist = context.get("watchlist_universe", []) if isinstance(context, dict) else []

    available_cash = _quantize_money(_to_decimal(portfolio.get("available_cash")) or Decimal("0.00"))
    total_equity = _to_decimal(portfolio.get("total_equity")) or available_cash
    equity_for_limits = _quantize_money(total_equity if total_equity > 0 else available_cash)
    reserve_cash = _reserve_target_cash(available_cash, equity_for_limits)
    investable_cash = _quantize_money(max(available_cash - reserve_cash, Decimal("0.00")))

    holdings_by_ticker = {}
    for holding in holdings:
        ticker = str(holding.get("ticker") or "").strip().upper()
        if not ticker:
            continue
        quantity = _whole_share(holding.get("quantity"))
        if quantity <= 0:
            continue
        price = _to_decimal(holding.get("current_price"))
        if price is None:
            continue
        market_value = _to_decimal(holding.get("market_value")) or _quantize_money(quantity * price)
        allocation_pct = Decimal("0.00")
        if equity_for_limits > 0:
            allocation_pct = _quantize_money((market_value / equity_for_limits) * Decimal("100"))
        holdings_by_ticker[ticker] = {
            "ticker": ticker,
            "quantity": quantity,
            "price": price,
            "market_value": _quantize_money(market_value),
            "allocation_pct": allocation_pct,
            "unrealized_pct": _to_decimal(holding.get("unrealized_gain_loss_pct")),
        }

    watchlist_by_ticker = {}
    for stock in watchlist:
        company = stock.get("company", {}) if isinstance(stock, dict) else {}
        ticker = str(company.get("ticker") or "").strip().upper()
        if not ticker:
            continue
        watchlist_by_ticker[ticker] = stock

    return {
        "available_cash": available_cash,
        "equity_for_limits": equity_for_limits,
        "reserve_cash": reserve_cash,
        "investable_cash": investable_cash,
        "holdings_by_ticker": holdings_by_ticker,
        "watchlist_by_ticker": watchlist_by_ticker,
    }


def serialize_constraints_for_llm(state):
    """Serialize hard constraints for context visibility in LLM step."""
    holdings = []
    for row in state.get("holdings_by_ticker", {}).values():
        holdings.append(
            {
                "ticker": row["ticker"],
                "quantity": _format_quantity(row["quantity"]),
                "allocation_pct": _format_money(row["allocation_pct"]),
                "current_price": _format_money(row["price"]),
            }
        )
    holdings.sort(key=lambda row: row["allocation_pct"], reverse=True)

    return {
        "whole_share_only": True,
        "max_single_position_pct": _format_money(MAX_SINGLE_POSITION_PCT),
        "reserve_cash_required": _format_money(state.get("reserve_cash")),
        "available_cash": _format_money(state.get("available_cash")),
        "investable_cash_after_reserve": _format_money(state.get("investable_cash")),
        "holdings": holdings,
    }


def _hold_actions(state):
    actions = []
    for row in state.get("holdings_by_ticker", {}).values():
        if row["quantity"] <= 0:
            continue
        actions.append(
            {
                "ticker": row["ticker"],
                "action": "hold",
                "quantity": _format_quantity(row["quantity"]),
            }
        )
    return actions or [{"ticker": "CASH", "action": "no_action", "quantity": "0"}]


def _first_action_ticker(actions, valid_tickers, allowed_actions):
    for row in actions:
        if row.get("action") not in allowed_actions:
            continue
        ticker = row.get("ticker")
        if ticker in valid_tickers:
            return ticker
    return None


def _size_trim_quantity(holding_row, equity_for_limits):
    quantity = _whole_share(holding_row.get("quantity"))
    price = _to_decimal(holding_row.get("price"))
    if quantity <= 0 or price is None or price <= 0:
        return Decimal("0")

    allocation_pct = _to_decimal(holding_row.get("allocation_pct")) or Decimal("0.00")
    if allocation_pct > TRIM_TARGET_POSITION_PCT and equity_for_limits > 0:
        target_value = _quantize_money((equity_for_limits * TRIM_TARGET_POSITION_PCT) / Decimal("100"))
        target_quantity = _whole_share(target_value / price)
    else:
        target_quantity = _whole_share(quantity * Decimal("0.75"))

    trim_qty = _whole_share(quantity - target_quantity)
    if trim_qty <= 0 and quantity > 0:
        trim_qty = Decimal("1")
    return min(trim_qty, quantity)


def _build_enforcement_result(
    *,
    action_type,
    actions,
    available_cash,
    reserve_cash,
    projected_cash_end,
    sell_proceeds,
    buy_spend,
    reason,
):
    action_summary = "; ".join(_format_action_summary_row(row) for row in actions)
    return {
        "action_type": action_type,
        "actions": actions,
        "action_summary": action_summary,
        "reason": reason,
        "cash": {
            "available_now": _format_money(available_cash),
            "sell_proceeds": _format_money(sell_proceeds),
            "buy_spend": _format_money(buy_spend),
            "projected_cash_end": _format_money(projected_cash_end),
            "reserve_cash": _format_money(reserve_cash),
        },
    }


def _format_action_summary_row(row):
    action = str(row.get("action") or "hold").replace("_", " ").lower()
    ticker = row.get("ticker") or "CASH"
    quantity = row.get("quantity") or "0"
    if action == "trim":
        return f"Trim {ticker}: sell {quantity} share(s)"
    if action == "sell":
        return f"Sell {ticker}: sell {quantity} share(s)"
    if action == "buy":
        return f"Buy {ticker}: buy {quantity} share(s)"
    if action == "hold":
        return f"Hold {ticker}: keep {quantity} share(s)"
    return f"{action.title()} {ticker}: {quantity} share(s)"


def enforce_llm_recommendation(decision_payload, state):
    """Validate LLM recommendation intent and convert to executable actions."""
    recommendation = (
        decision_payload.get("recommendation")
        if isinstance(decision_payload, dict) and isinstance(decision_payload.get("recommendation"), dict)
        else {}
    )
    action_type = _normalize_action_type(recommendation.get("action_type")) or "hold"
    if action_type == "sell_and_buy":
        action_type = "rebalance"
    requested_actions = _normalize_actions(recommendation.get("actions"))

    holdings = state.get("holdings_by_ticker", {})
    watchlist = state.get("watchlist_by_ticker", {})
    available_cash = _to_decimal(state.get("available_cash")) or Decimal("0.00")
    equity_for_limits = _to_decimal(state.get("equity_for_limits")) or Decimal("0.00")
    reserve_cash = _to_decimal(state.get("reserve_cash")) or Decimal("0.00")
    investable_cash = _to_decimal(state.get("investable_cash")) or Decimal("0.00")

    sell_ticker = _first_action_ticker(requested_actions, set(holdings.keys()), {"sell", "trim"})
    buy_ticker = _first_action_ticker(requested_actions, set(watchlist.keys()), {"buy", "rebalance"})

    sell_proceeds = Decimal("0.00")
    buy_spend = Decimal("0.00")
    projected_cash_end = available_cash

    if action_type in HOLD_LIKE_ACTIONS:
        resolved_actions = _hold_actions(state)
        return _build_enforcement_result(
            action_type="hold",
            actions=resolved_actions,
            available_cash=available_cash,
            reserve_cash=reserve_cash,
            projected_cash_end=projected_cash_end,
            sell_proceeds=sell_proceeds,
            buy_spend=buy_spend,
            reason="hold",
        )

    if action_type == "buy":
        stock = watchlist.get(buy_ticker or "")
        price = _to_decimal((stock or {}).get("latest_price"))
        if price is None or price <= 0:
            return _build_enforcement_result(
                action_type="no_action",
                actions=[{"ticker": "CASH", "action": "no_action", "quantity": "0"}],
                available_cash=available_cash,
                reserve_cash=reserve_cash,
                projected_cash_end=projected_cash_end,
                sell_proceeds=sell_proceeds,
                buy_spend=buy_spend,
                reason="invalid_buy_price_or_ticker",
            )
        current_value = _to_decimal((holdings.get(buy_ticker or {}) or {}).get("market_value")) or Decimal("0.00")
        max_position_value = _quantize_money((equity_for_limits * MAX_SINGLE_POSITION_PCT) / Decimal("100"))
        position_capacity = _quantize_money(max(max_position_value - current_value, Decimal("0.00")))
        budget = min(investable_cash, position_capacity)
        quantity = _whole_share(budget / price) if budget > 0 else Decimal("0")
        if quantity <= 0:
            return _build_enforcement_result(
                action_type="no_action",
                actions=[{"ticker": "CASH", "action": "no_action", "quantity": "0"}],
                available_cash=available_cash,
                reserve_cash=reserve_cash,
                projected_cash_end=projected_cash_end,
                sell_proceeds=sell_proceeds,
                buy_spend=buy_spend,
                reason="insufficient_buy_budget_after_constraints",
            )
        buy_spend = _quantize_money(quantity * price)
        projected_cash_end = _quantize_money(max(available_cash - buy_spend, Decimal("0.00")))
        return _build_enforcement_result(
            action_type="buy",
            actions=[{"ticker": buy_ticker, "action": "buy", "quantity": _format_quantity(quantity)}],
            available_cash=available_cash,
            reserve_cash=reserve_cash,
            projected_cash_end=projected_cash_end,
            sell_proceeds=sell_proceeds,
            buy_spend=buy_spend,
            reason="buy",
        )

    if action_type in {"sell", "trim"}:
        holding = holdings.get(sell_ticker or "")
        if not holding:
            return _build_enforcement_result(
                action_type="no_action",
                actions=[{"ticker": "CASH", "action": "no_action", "quantity": "0"}],
                available_cash=available_cash,
                reserve_cash=reserve_cash,
                projected_cash_end=projected_cash_end,
                sell_proceeds=sell_proceeds,
                buy_spend=buy_spend,
                reason="invalid_sell_ticker",
            )
        quantity = _whole_share(holding.get("quantity")) if action_type == "sell" else _size_trim_quantity(holding, equity_for_limits)
        price = _to_decimal(holding.get("price"))
        if quantity <= 0 or price is None or price <= 0:
            return _build_enforcement_result(
                action_type="no_action",
                actions=[{"ticker": "CASH", "action": "no_action", "quantity": "0"}],
                available_cash=available_cash,
                reserve_cash=reserve_cash,
                projected_cash_end=projected_cash_end,
                sell_proceeds=sell_proceeds,
                buy_spend=buy_spend,
                reason="non_executable_sell",
            )
        sell_proceeds = _quantize_money(quantity * price)
        projected_cash_end = _quantize_money(available_cash + sell_proceeds)
        return _build_enforcement_result(
            action_type=action_type,
            actions=[{"ticker": sell_ticker, "action": action_type, "quantity": _format_quantity(quantity)}],
            available_cash=available_cash,
            reserve_cash=reserve_cash,
            projected_cash_end=projected_cash_end,
            sell_proceeds=sell_proceeds,
            buy_spend=buy_spend,
            reason=action_type,
        )

    if action_type == "rebalance":
        sell_row = holdings.get(sell_ticker or "")
        buy_row = watchlist.get(buy_ticker or "")
        sell_price = _to_decimal((sell_row or {}).get("price"))
        buy_price = _to_decimal((buy_row or {}).get("latest_price"))
        trim_qty = _size_trim_quantity(sell_row, equity_for_limits) if sell_row else Decimal("0")
        if (
            not sell_row
            or not buy_row
            or sell_ticker == buy_ticker
            or trim_qty <= 0
            or sell_price is None
            or sell_price <= 0
            or buy_price is None
            or buy_price <= 0
        ):
            return _build_enforcement_result(
                action_type="no_action",
                actions=[{"ticker": "CASH", "action": "no_action", "quantity": "0"}],
                available_cash=available_cash,
                reserve_cash=reserve_cash,
                projected_cash_end=projected_cash_end,
                sell_proceeds=sell_proceeds,
                buy_spend=buy_spend,
                reason="invalid_rebalance_pair",
            )
        sell_proceeds = _quantize_money(trim_qty * sell_price)
        cash_after_sell = _quantize_money(available_cash + sell_proceeds)
        reserve_cash_after_sell = _reserve_target_cash(cash_after_sell, equity_for_limits)
        current_buy_value = _to_decimal((holdings.get(buy_ticker) or {}).get("market_value")) or Decimal("0.00")
        max_position_value = _quantize_money((equity_for_limits * MAX_SINGLE_POSITION_PCT) / Decimal("100"))
        position_capacity = _quantize_money(max(max_position_value - current_buy_value, Decimal("0.00")))
        budget = min(_quantize_money(max(cash_after_sell - reserve_cash_after_sell, Decimal("0.00"))), position_capacity)
        buy_qty = _whole_share(budget / buy_price) if budget > 0 else Decimal("0")
        if buy_qty <= 0:
            projected_cash_end = cash_after_sell
            return _build_enforcement_result(
                action_type="trim",
                actions=[{"ticker": sell_ticker, "action": "trim", "quantity": _format_quantity(trim_qty)}],
                available_cash=available_cash,
                reserve_cash=reserve_cash_after_sell,
                projected_cash_end=projected_cash_end,
                sell_proceeds=sell_proceeds,
                buy_spend=buy_spend,
                reason="rebalance_degraded_to_trim",
            )
        buy_spend = _quantize_money(buy_qty * buy_price)
        projected_cash_end = _quantize_money(max(cash_after_sell - buy_spend, Decimal("0.00")))
        return _build_enforcement_result(
            action_type="rebalance",
            actions=[
                {"ticker": sell_ticker, "action": "trim", "quantity": _format_quantity(trim_qty)},
                {"ticker": buy_ticker, "action": "buy", "quantity": _format_quantity(buy_qty)},
            ],
            available_cash=available_cash,
            reserve_cash=reserve_cash_after_sell,
            projected_cash_end=projected_cash_end,
            sell_proceeds=sell_proceeds,
            buy_spend=buy_spend,
            reason="rebalance",
        )

    return _build_enforcement_result(
        action_type="no_action",
        actions=[{"ticker": "CASH", "action": "no_action", "quantity": "0"}],
        available_cash=available_cash,
        reserve_cash=reserve_cash,
        projected_cash_end=projected_cash_end,
        sell_proceeds=sell_proceeds,
        buy_spend=buy_spend,
        reason="unsupported_action_type",
    )


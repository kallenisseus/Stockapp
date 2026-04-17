import base64
import json
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_DOWN, ROUND_HALF_UP
from datetime import datetime

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from stockapp.currency import (
    get_conversion_rate,
    normalize_source_currency,
    normalize_target_currency,
)
from stocks.market_data import converted_quote_for_company, raw_quote_for_company
from stocks.models import StoredPriceBar

from .models import PaperPortfolio, PaperPosition, PaperTransaction

MONEY_STEP = Decimal("0.01")
PRICE_STEP = Decimal("0.0001")
QUANTITY_STEP = Decimal("0.000001")

DEFAULT_TRANSACTION_PAGE_SIZE = 20
MAX_TRANSACTION_PAGE_SIZE = 100
MAX_CHART_MARKERS = 200


class PortfolioError(ValueError):
    pass


@dataclass(frozen=True)
class ExecutionQuote:
    price: Decimal
    source_currency: str
    reference_price_source: str


def _decimal_to_string(value, places=2):
    if value is None:
        return None
    quantizer = MONEY_STEP if places == 2 else Decimal(f"1e-{places}")
    return format(value.quantize(quantizer, rounding=ROUND_HALF_UP), "f")


def _parse_decimal(value, field_name, minimum=None):
    if value in (None, ""):
        raise PortfolioError(f"{field_name} is required.")
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, TypeError):
        raise PortfolioError(f"{field_name} must be a valid number.") from None

    if minimum is not None and parsed < minimum:
        raise PortfolioError(f"{field_name} must be at least {minimum}.")
    return parsed


def _quantize_money(value):
    return Decimal(value).quantize(MONEY_STEP, rounding=ROUND_HALF_UP)


def _quantize_price(value):
    return Decimal(value).quantize(PRICE_STEP, rounding=ROUND_HALF_UP)


def _quantize_quantity(value):
    return Decimal(value).quantize(QUANTITY_STEP, rounding=ROUND_DOWN)


def _convert_decimal_amount(amount, source_currency, target_currency, places=4):
    source_code, source_multiplier = normalize_source_currency(source_currency)
    target_code = normalize_target_currency(target_currency)
    if source_code == target_code and source_multiplier == 1:
        quantizer = Decimal(f"1e-{places}")
        return Decimal(amount).quantize(quantizer, rounding=ROUND_HALF_UP)

    rate = Decimal(str(get_conversion_rate(source_code, target_code)))
    converted = Decimal(amount) * Decimal(str(source_multiplier)) * rate
    quantizer = Decimal(f"1e-{places}")
    return converted.quantize(quantizer, rounding=ROUND_HALF_UP)


def get_or_create_portfolio(user, currency=None):
    if not getattr(user, "is_authenticated", False):
        raise PortfolioError("Authentication is required.")

    selected_currency = normalize_target_currency(currency or getattr(getattr(user, "preferences", None), "currency", "USD"))
    portfolio, created = PaperPortfolio.objects.get_or_create(
        user=user,
        defaults={
            "currency": selected_currency,
            "total_budget": PaperPortfolio.DEFAULT_STARTING_BUDGET,
            "available_cash": PaperPortfolio.DEFAULT_STARTING_BUDGET,
        },
    )
    if created:
        PaperTransaction.objects.create(
            portfolio=portfolio,
            transaction_type=PaperTransaction.TYPE_RESET,
            total_amount=PaperPortfolio.DEFAULT_STARTING_BUDGET,
            cash_delta=PaperPortfolio.DEFAULT_STARTING_BUDGET,
            portfolio_currency=portfolio.currency,
            source_currency=portfolio.currency,
            reference_price_source="initial_budget",
            notes="Initial virtual budget",
            executed_at=timezone.now(),
        )
    return portfolio


def _latest_stored_close_quote(company, target_currency):
    bar = (
        StoredPriceBar.objects.filter(company=company)
        .order_by("-bar_date", "-id")
        .values("close", "source_currency")
        .first()
    )
    if not bar:
        return None
    converted = _convert_decimal_amount(
        Decimal(str(bar["close"])),
        bar["source_currency"],
        target_currency,
        places=4,
    )
    return ExecutionQuote(
        price=converted,
        source_currency=bar["source_currency"],
        reference_price_source="stored_close",
    )


def resolve_execution_quote(company, target_currency):
    raw_quote = raw_quote_for_company(company)
    if raw_quote:
        converted = _convert_decimal_amount(
            Decimal(str(raw_quote["current_price"])),
            raw_quote["source_currency"],
            target_currency,
            places=4,
        )
        return ExecutionQuote(
            price=converted,
            source_currency=raw_quote["source_currency"],
            reference_price_source="quote_cache",
        )

    fallback = _latest_stored_close_quote(company, target_currency)
    if fallback:
        return fallback
    raise PortfolioError("No reference price is available for this stock right now.")


def _resolve_trade_quantity_and_total(price, amount=None, quantity=None):
    parsed_amount = None
    parsed_quantity = None

    if amount not in (None, ""):
        parsed_amount = _parse_decimal(amount, "amount", minimum=MONEY_STEP)
    if quantity not in (None, ""):
        parsed_quantity = _parse_decimal(quantity, "quantity", minimum=QUANTITY_STEP)

    if parsed_amount is None and parsed_quantity is None:
        raise PortfolioError("Provide either amount or quantity.")

    if parsed_quantity is None:
        parsed_quantity = _quantize_quantity(parsed_amount / price)
        if parsed_quantity <= 0:
            raise PortfolioError("Amount is too small for the current reference price.")

    total = _quantize_money(parsed_quantity * price)
    if total <= 0:
        raise PortfolioError("Trade total must be greater than zero.")

    if parsed_amount is not None and total > _quantize_money(parsed_amount):
        raise PortfolioError("Requested amount is lower than the computed trade total.")

    return parsed_quantity, total


def _create_transaction(
    *,
    portfolio,
    transaction_type,
    total_amount,
    cash_delta,
    company=None,
    quantity=None,
    price_per_share=None,
    source_currency="",
    reference_price_source="",
    notes="",
):
    return PaperTransaction.objects.create(
        portfolio=portfolio,
        company=company,
        transaction_type=transaction_type,
        quantity=quantity,
        price_per_share=price_per_share,
        total_amount=total_amount,
        cash_delta=cash_delta,
        portfolio_currency=portfolio.currency,
        source_currency=source_currency,
        reference_price_source=reference_price_source,
        notes=(notes or "")[:240],
        executed_at=timezone.now(),
    )


def top_up_virtual_budget(user, amount, notes="Manual top-up"):
    increment = _quantize_money(_parse_decimal(amount, "amount", minimum=MONEY_STEP))
    portfolio = get_or_create_portfolio(user)

    with transaction.atomic():
        portfolio = PaperPortfolio.objects.select_for_update().get(pk=portfolio.pk)
        portfolio.total_budget = _quantize_money(portfolio.total_budget + increment)
        portfolio.available_cash = _quantize_money(portfolio.available_cash + increment)
        portfolio.save(update_fields=["total_budget", "available_cash", "updated_at"])

        ledger_entry = _create_transaction(
            portfolio=portfolio,
            transaction_type=PaperTransaction.TYPE_DEPOSIT,
            total_amount=increment,
            cash_delta=increment,
            source_currency=portfolio.currency,
            reference_price_source="manual",
            notes=notes,
        )
    return portfolio, ledger_entry


def reset_virtual_budget(user, amount, notes="Manual budget reset"):
    new_budget = _quantize_money(_parse_decimal(amount, "amount", minimum=Decimal("0.00")))
    portfolio = get_or_create_portfolio(user)

    with transaction.atomic():
        portfolio = PaperPortfolio.objects.select_for_update().get(pk=portfolio.pk)
        previous_cash = portfolio.available_cash
        PaperPosition.objects.filter(portfolio=portfolio).delete()

        portfolio.total_budget = new_budget
        portfolio.available_cash = new_budget
        portfolio.save(update_fields=["total_budget", "available_cash", "updated_at"])

        ledger_entry = _create_transaction(
            portfolio=portfolio,
            transaction_type=PaperTransaction.TYPE_RESET,
            total_amount=new_budget,
            cash_delta=_quantize_money(new_budget - previous_cash),
            source_currency=portfolio.currency,
            reference_price_source="manual",
            notes=notes,
        )
    return portfolio, ledger_entry


def execute_buy(user, company, *, amount=None, quantity=None, notes="Paper buy"):
    portfolio = get_or_create_portfolio(user)

    with transaction.atomic():
        portfolio = PaperPortfolio.objects.select_for_update().get(pk=portfolio.pk)
        quote = resolve_execution_quote(company, portfolio.currency)
        trade_quantity, trade_total = _resolve_trade_quantity_and_total(
            quote.price,
            amount=amount,
            quantity=quantity,
        )

        if trade_total > portfolio.available_cash:
            raise PortfolioError("Not enough available cash for this simulated buy.")

        position = (
            PaperPosition.objects.select_for_update()
            .filter(portfolio=portfolio, company=company)
            .first()
        )
        if position is None:
            position = PaperPosition.objects.create(
                portfolio=portfolio,
                company=company,
                quantity=trade_quantity,
                average_cost=quote.price,
            )
        else:
            existing_cost = position.quantity * position.average_cost
            incoming_cost = trade_quantity * quote.price
            new_quantity = _quantize_quantity(position.quantity + trade_quantity)
            if new_quantity <= 0:
                raise PortfolioError("Computed position quantity is invalid.")
            position.average_cost = _quantize_price((existing_cost + incoming_cost) / new_quantity)
            position.quantity = new_quantity
            position.save(update_fields=["quantity", "average_cost", "updated_at"])

        portfolio.available_cash = _quantize_money(portfolio.available_cash - trade_total)
        portfolio.save(update_fields=["available_cash", "updated_at"])

        transaction_entry = _create_transaction(
            portfolio=portfolio,
            company=company,
            transaction_type=PaperTransaction.TYPE_BUY,
            quantity=trade_quantity,
            price_per_share=quote.price,
            total_amount=trade_total,
            cash_delta=-trade_total,
            source_currency=quote.source_currency,
            reference_price_source=quote.reference_price_source,
            notes=notes,
        )

    return portfolio, position, transaction_entry


def execute_sell(user, company, *, amount=None, quantity=None, notes="Paper sell"):
    portfolio = get_or_create_portfolio(user)

    with transaction.atomic():
        portfolio = PaperPortfolio.objects.select_for_update().get(pk=portfolio.pk)
        position = (
            PaperPosition.objects.select_for_update()
            .filter(portfolio=portfolio, company=company)
            .first()
        )
        if position is None or position.quantity <= 0:
            raise PortfolioError("No simulated holdings are available to sell.")

        quote = resolve_execution_quote(company, portfolio.currency)
        trade_quantity, trade_total = _resolve_trade_quantity_and_total(
            quote.price,
            amount=amount,
            quantity=quantity,
        )

        if trade_quantity > position.quantity:
            raise PortfolioError("You cannot sell more than your simulated holdings.")

        cost_basis = _quantize_money(trade_quantity * position.average_cost)
        realized_gain = _quantize_money(trade_total - cost_basis)
        remaining_quantity = _quantize_quantity(position.quantity - trade_quantity)

        if remaining_quantity <= 0:
            PaperPosition.objects.filter(pk=position.pk).delete()
            position = None
        else:
            position.quantity = remaining_quantity
            position.realized_pnl = _quantize_money(position.realized_pnl + realized_gain)
            position.save(update_fields=["quantity", "realized_pnl", "updated_at"])

        portfolio.available_cash = _quantize_money(portfolio.available_cash + trade_total)
        portfolio.save(update_fields=["available_cash", "updated_at"])

        transaction_entry = _create_transaction(
            portfolio=portfolio,
            company=company,
            transaction_type=PaperTransaction.TYPE_SELL,
            quantity=trade_quantity,
            price_per_share=quote.price,
            total_amount=trade_total,
            cash_delta=trade_total,
            source_currency=quote.source_currency,
            reference_price_source=quote.reference_price_source,
            notes=notes,
        )

    return portfolio, position, transaction_entry


def _serialize_holding(position, current_price):
    quantity = _quantize_quantity(position.quantity)
    average_cost = _quantize_price(position.average_cost)
    cost_basis = _quantize_money(quantity * average_cost)
    market_value = _quantize_money(quantity * current_price) if current_price is not None else None
    unrealized = (
        _quantize_money(market_value - cost_basis)
        if market_value is not None
        else None
    )
    unrealized_pct = (
        ((unrealized / cost_basis) * Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if unrealized is not None and cost_basis > 0
        else None
    )

    return {
        "company_id": position.company_id,
        "ticker": position.company.ticker,
        "name": position.company.name,
        "quantity": _decimal_to_string(quantity, places=6),
        "average_cost": _decimal_to_string(average_cost, places=4),
        "current_price": _decimal_to_string(current_price, places=4) if current_price is not None else None,
        "cost_basis": _decimal_to_string(cost_basis),
        "market_value": _decimal_to_string(market_value) if market_value is not None else None,
        "unrealized_gain_loss": _decimal_to_string(unrealized) if unrealized is not None else None,
        "unrealized_gain_loss_pct": _decimal_to_string(unrealized_pct) if unrealized_pct is not None else None,
        "realized_gain_loss": _decimal_to_string(position.realized_pnl),
    }


def _resolve_current_position_price(company, currency):
    quote = converted_quote_for_company(company, currency)
    if quote and quote.get("current_price") is not None:
        return _quantize_price(Decimal(str(quote["current_price"])))

    fallback = _latest_stored_close_quote(company, currency)
    if fallback:
        return fallback.price
    return None


def build_portfolio_summary(user):
    portfolio = get_or_create_portfolio(user)
    positions = (
        PaperPosition.objects.filter(portfolio=portfolio)
        .select_related("company")
        .order_by("company__ticker")
    )

    holdings = []
    holdings_value = Decimal("0.00")
    realized_total = Decimal("0.00")
    for position in positions:
        current_price = _resolve_current_position_price(position.company, portfolio.currency)
        item = _serialize_holding(position, current_price)
        holdings.append(item)

        if item["market_value"] is not None:
            holdings_value += Decimal(item["market_value"])
        realized_total += position.realized_pnl

    holdings_value = _quantize_money(holdings_value)
    available_cash = _quantize_money(portfolio.available_cash)
    total_equity = _quantize_money(available_cash + holdings_value)
    total_return = _quantize_money(total_equity - portfolio.total_budget)
    return_pct = (
        ((total_return / portfolio.total_budget) * Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if portfolio.total_budget > 0
        else Decimal("0.00")
    )
    unrealized_total = _quantize_money(
        sum(
            Decimal(item["unrealized_gain_loss"])
            for item in holdings
            if item["unrealized_gain_loss"] is not None
        )
    )

    allocation = []
    if holdings_value > 0:
        for item in holdings:
            if item["market_value"] is None:
                continue
            allocation_pct = (
                (Decimal(item["market_value"]) / holdings_value) * Decimal("100")
            ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            allocation.append(
                {
                    "ticker": item["ticker"],
                    "name": item["name"],
                    "market_value": item["market_value"],
                    "allocation_pct": _decimal_to_string(allocation_pct),
                }
            )

    return {
        "currency": portfolio.currency,
        "total_budget": _decimal_to_string(portfolio.total_budget),
        "available_cash": _decimal_to_string(available_cash),
        "holdings_value": _decimal_to_string(holdings_value),
        "total_equity": _decimal_to_string(total_equity),
        "total_return": _decimal_to_string(total_return),
        "total_return_pct": _decimal_to_string(return_pct),
        "realized_gain_loss": _decimal_to_string(_quantize_money(realized_total)),
        "unrealized_gain_loss": _decimal_to_string(unrealized_total),
        "holdings_count": len(holdings),
        "holdings": holdings,
        "allocation": allocation,
    }


def _encode_transaction_cursor(transaction_row):
    payload = {
        "ts": transaction_row.executed_at.isoformat(),
        "id": transaction_row.id,
    }
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _decode_transaction_cursor(cursor):
    if not cursor:
        return None
    try:
        normalized = cursor + "=" * (-len(cursor) % 4)
        decoded = base64.urlsafe_b64decode(normalized.encode("ascii")).decode("utf-8")
        payload = json.loads(decoded)
        executed_at = datetime.fromisoformat(payload["ts"])
        if timezone.is_naive(executed_at):
            executed_at = timezone.make_aware(executed_at, timezone.get_current_timezone())
        return {
            "executed_at": executed_at,
            "id": int(payload["id"]),
        }
    except Exception:
        return None


def serialize_transaction(transaction_row):
    return {
        "id": transaction_row.id,
        "transaction_type": transaction_row.transaction_type,
        "ticker": transaction_row.company.ticker if transaction_row.company_id else None,
        "company_name": transaction_row.company.name if transaction_row.company_id else None,
        "quantity": _decimal_to_string(transaction_row.quantity, places=6) if transaction_row.quantity is not None else None,
        "price_per_share": _decimal_to_string(transaction_row.price_per_share, places=4)
        if transaction_row.price_per_share is not None
        else None,
        "total_amount": _decimal_to_string(transaction_row.total_amount),
        "cash_delta": _decimal_to_string(transaction_row.cash_delta),
        "portfolio_currency": transaction_row.portfolio_currency,
        "source_currency": transaction_row.source_currency,
        "reference_price_source": transaction_row.reference_price_source,
        "notes": transaction_row.notes,
        "executed_at": timezone.localtime(transaction_row.executed_at).isoformat(),
    }


def fetch_transaction_page(user, *, cursor=None, limit=DEFAULT_TRANSACTION_PAGE_SIZE, company=None):
    portfolio = get_or_create_portfolio(user)
    page_size = max(1, min(int(limit or DEFAULT_TRANSACTION_PAGE_SIZE), MAX_TRANSACTION_PAGE_SIZE))

    queryset = (
        PaperTransaction.objects.filter(portfolio=portfolio)
        .select_related("company")
        .order_by("-executed_at", "-id")
    )
    if company is not None:
        queryset = queryset.filter(company=company)

    cursor_payload = _decode_transaction_cursor(cursor)
    if cursor_payload:
        cursor_executed_at = cursor_payload["executed_at"]
        queryset = queryset.filter(
            Q(executed_at__lt=cursor_executed_at)
            | Q(executed_at=cursor_executed_at, id__lt=cursor_payload["id"])
        )

    rows = list(queryset[: page_size + 1])
    has_more = len(rows) > page_size
    page_rows = rows[:page_size]
    next_cursor = _encode_transaction_cursor(page_rows[-1]) if has_more and page_rows else None

    return {
        "items": [serialize_transaction(row) for row in page_rows],
        "next_cursor": next_cursor,
        "has_more": has_more,
    }


def fetch_trade_transaction_page(user, *, cursor=None, limit=DEFAULT_TRANSACTION_PAGE_SIZE, company=None):
    portfolio = get_or_create_portfolio(user)
    page_size = max(1, min(int(limit or DEFAULT_TRANSACTION_PAGE_SIZE), MAX_TRANSACTION_PAGE_SIZE))

    queryset = (
        PaperTransaction.objects.filter(
            portfolio=portfolio,
            transaction_type__in=[PaperTransaction.TYPE_BUY, PaperTransaction.TYPE_SELL],
        )
        .select_related("company")
        .order_by("-executed_at", "-id")
    )
    if company is not None:
        queryset = queryset.filter(company=company)

    cursor_payload = _decode_transaction_cursor(cursor)
    if cursor_payload:
        cursor_executed_at = cursor_payload["executed_at"]
        queryset = queryset.filter(
            Q(executed_at__lt=cursor_executed_at)
            | Q(executed_at=cursor_executed_at, id__lt=cursor_payload["id"])
        )

    rows = list(queryset[: page_size + 1])
    has_more = len(rows) > page_size
    page_rows = rows[:page_size]
    next_cursor = _encode_transaction_cursor(page_rows[-1]) if has_more and page_rows else None

    return {
        "items": [serialize_transaction(row) for row in page_rows],
        "next_cursor": next_cursor,
        "has_more": has_more,
    }


def build_chart_markers(user, company, limit=MAX_CHART_MARKERS):
    portfolio = get_or_create_portfolio(user)
    rows = list(
        PaperTransaction.objects.filter(
            portfolio=portfolio,
            company=company,
            transaction_type__in=[PaperTransaction.TYPE_BUY, PaperTransaction.TYPE_SELL],
        )
        .order_by("executed_at", "id")[: max(1, min(limit, MAX_CHART_MARKERS))]
    )

    markers = []
    for row in rows:
        markers.append(
            {
                "id": row.id,
                "transaction_type": row.transaction_type,
                "executed_at": timezone.localtime(row.executed_at).isoformat(),
                "quantity": _decimal_to_string(row.quantity, places=6) if row.quantity is not None else None,
                "price_per_share": _decimal_to_string(row.price_per_share, places=4)
                if row.price_per_share is not None
                else None,
                "total_amount": _decimal_to_string(row.total_amount),
                "portfolio_currency": row.portfolio_currency,
            }
        )
    return markers

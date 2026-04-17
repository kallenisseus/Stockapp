import json

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_GET, require_POST

from search.models import Company

from .portfolio import (
    PortfolioError,
    build_chart_markers,
    build_portfolio_summary,
    execute_buy,
    execute_sell,
    fetch_transaction_page,
    fetch_trade_transaction_page,
    reset_virtual_budget,
    top_up_virtual_budget,
)


def _parse_json_body(request):
    try:
        return json.loads(request.body.decode("utf-8") or "{}")
    except json.JSONDecodeError:
        return {}


@login_required
@require_GET
def portfolio_summary_api(request):
    return JsonResponse({"portfolio": build_portfolio_summary(request.user)})


@login_required
@require_GET
def portfolio_holdings_api(request):
    summary = build_portfolio_summary(request.user)
    return JsonResponse(
        {
            "currency": summary["currency"],
            "holdings": summary["holdings"],
            "allocation": summary["allocation"],
        }
    )


@login_required
@require_GET
def portfolio_transactions_api(request):
    cursor = request.GET.get("cursor") or None
    limit = request.GET.get("limit")
    ticker = request.GET.get("ticker")
    include_budget_events = (request.GET.get("include_budget_events") or "").strip().lower() in {
        "1",
        "true",
        "yes",
    }

    company = None
    if ticker:
        company = get_object_or_404(Company, ticker__iexact=ticker)

    if include_budget_events:
        page = fetch_transaction_page(
            request.user,
            cursor=cursor,
            limit=limit,
            company=company,
        )
    else:
        page = fetch_trade_transaction_page(
            request.user,
            cursor=cursor,
            limit=limit,
            company=company,
        )
    return JsonResponse(page)


@login_required
@require_POST
def portfolio_budget_api(request):
    payload = _parse_json_body(request)
    action = (payload.get("action") or "").strip().lower()
    amount = payload.get("amount")

    try:
        if action == "top_up":
            top_up_virtual_budget(request.user, amount)
        elif action == "reset":
            reset_virtual_budget(request.user, amount if amount not in (None, "") else "0")
        else:
            return JsonResponse({"error": "Unsupported action."}, status=400)
    except PortfolioError as exc:
        return JsonResponse({"error": str(exc)}, status=400)

    return JsonResponse({"portfolio": build_portfolio_summary(request.user)})


@login_required
@require_POST
def portfolio_trade_api(request, ticker):
    payload = _parse_json_body(request)
    action = (payload.get("action") or "").strip().lower()
    amount = payload.get("amount")
    quantity = payload.get("quantity")
    notes = (payload.get("notes") or "").strip()
    company = get_object_or_404(Company, ticker__iexact=ticker)

    try:
        if action == "buy":
            execute_buy(request.user, company, amount=amount, quantity=quantity, notes=notes or "Paper buy")
        elif action == "sell":
            execute_sell(request.user, company, amount=amount, quantity=quantity, notes=notes or "Paper sell")
        else:
            return JsonResponse({"error": "Unsupported action."}, status=400)
    except PortfolioError as exc:
        return JsonResponse({"error": str(exc)}, status=400)

    transactions = fetch_trade_transaction_page(request.user, company=company, limit=20)
    return JsonResponse(
        {
            "portfolio": build_portfolio_summary(request.user),
            "stock_transactions": transactions,
            "chart_markers": build_chart_markers(request.user, company),
        }
    )

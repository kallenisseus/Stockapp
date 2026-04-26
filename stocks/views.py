import logging
import json
from urllib.parse import unquote

from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_GET, require_POST

from news.company_intelligence import fetch_company_intelligence
from news.company_intelligence.storage import (
    DEFAULT_INTELLIGENCE_PAGE_SIZE,
    MAX_INTELLIGENCE_PAGE_SIZE,
    build_company_intelligence_initial_sections,
    fetch_company_intelligence_page,
    normalize_intelligence_category,
)
from search.models import Company
from stockapp.currency import (
    currency_symbol,
    normalize_target_currency,
)
from stocks.charting import build_tick_positions
from stocks.history_store import build_metric_history_payload
from stocks.services.stock_detail_page import (
    build_background_stock_period_data,
    build_initial_stock_period_data,
)
from users.portfolio import (
    PortfolioError,
    build_chart_markers,
    build_portfolio_summary,
    execute_buy,
    execute_sell,
    fetch_trade_transaction_page,
    resolve_execution_quote,
)
from users.services import get_or_create_preferences

logger = logging.getLogger(__name__)
INITIAL_INTELLIGENCE_PAGE_SIZE = DEFAULT_INTELLIGENCE_PAGE_SIZE

EMPTY_COMPANY_INTELLIGENCE = {
    "website": "",
    "overview": "",
    "metrics": [],
    "sections": {
        "overview": {"items": [], "next_cursor": None, "has_more": False},
        "reports": {"items": [], "next_cursor": None, "has_more": False},
        "news": {"items": [], "next_cursor": None, "has_more": False},
        "insider": {"items": [], "next_cursor": None, "has_more": False},
    },
}


def _build_overview_section(company, overview_text):
    normalized = (overview_text or "").strip()
    if not normalized:
        return {"items": [], "next_cursor": None, "has_more": False}

    title = f"{company.name} ({company.ticker})"
    return {
        "items": [
            {
                "title": title,
                "summary": normalized,
                "source": "Company profile",
                "date": None,
                "url": "",
            }
        ],
        "next_cursor": None,
        "has_more": False,
    }


def stock_detail_payload(request, ticker):
    original_ticker = unquote(ticker).strip()
    company = get_object_or_404(Company, ticker__iexact=original_ticker)

    preference = get_or_create_preferences(request.user)
    selected_currency = normalize_target_currency(getattr(preference, "currency", "USD"))

    all_data = build_initial_stock_period_data(company, selected_currency)
    metric_history = build_metric_history_payload(company)

    return JsonResponse(
        {
            "all_data": all_data,
            "metric_history": metric_history,
            "selected_currency": selected_currency,
            "selected_currency_symbol": currency_symbol(selected_currency),
        }
    )


def stock_detail_background_payload(request, ticker):
    original_ticker = unquote(ticker).strip()
    company = get_object_or_404(Company, ticker__iexact=original_ticker)

    preference = get_or_create_preferences(request.user)
    selected_currency = normalize_target_currency(getattr(preference, "currency", "USD"))

    all_data = build_background_stock_period_data(company, selected_currency)
    website = ""
    overview = ""
    metrics = []
    try:
        company_intelligence = fetch_company_intelligence(company)
        website = company_intelligence.get("website") or ""
        overview = (company_intelligence.get("overview") or "").strip()
        metrics = company_intelligence.get("metrics") or []
    except Exception as exc:
        logger.warning(
            "Could not fetch company intelligence for %s (%s): %s",
            company.ticker,
            company.id,
            exc,
        )
    sections = build_company_intelligence_initial_sections(
        company,
        page_size=INITIAL_INTELLIGENCE_PAGE_SIZE,
    )
    sections["overview"] = _build_overview_section(company, overview)
    metric_history = build_metric_history_payload(company)

    return JsonResponse(
        {
            "all_data": all_data,
            "company_intelligence": {
                "website": website,
                "overview": overview,
                "metrics": metrics,
                "sections": sections,
                "overview_section": sections["overview"]["items"],
                "reports": sections["reports"]["items"],
                "official_updates": sections["news"]["items"],
                "insider_items": sections["insider"]["items"],
            },
            "metric_history": metric_history,
            "selected_currency": selected_currency,
            "selected_currency_symbol": currency_symbol(selected_currency),
        }
    )


def stock_detail_intelligence_page(request, ticker, category):
    original_ticker = unquote(ticker).strip()
    company = get_object_or_404(Company, ticker__iexact=original_ticker)

    normalized_category = normalize_intelligence_category(category)
    if not normalized_category:
        return JsonResponse({"error": "Unsupported category"}, status=400)

    limit_raw = request.GET.get("limit")
    try:
        limit = int(limit_raw) if limit_raw is not None else DEFAULT_INTELLIGENCE_PAGE_SIZE
    except (TypeError, ValueError):
        limit = DEFAULT_INTELLIGENCE_PAGE_SIZE
    limit = max(1, min(limit, MAX_INTELLIGENCE_PAGE_SIZE))

    cursor = request.GET.get("cursor") or None
    page = fetch_company_intelligence_page(
        company=company,
        category=normalized_category,
        limit=limit,
        cursor=cursor,
    )
    return JsonResponse(
        {
            "category": normalized_category,
            **page,
        }
    )


def stock_detail(request, ticker):
    original_ticker = unquote(ticker).strip()
    company = get_object_or_404(Company, ticker__iexact=original_ticker)

    preference = get_or_create_preferences(request.user)
    selected_currency = normalize_target_currency(getattr(preference, "currency", "USD"))

    context = {
        "company": company,
        "company_intelligence": EMPTY_COMPANY_INTELLIGENCE,
        "current_period": "5y",
        "selected_currency": selected_currency,
        "selected_currency_symbol": currency_symbol(selected_currency),
    }

    return render(request, "stocks/stock_detail.html", context)


def _parse_json_payload(request):
    try:
        return json.loads(request.body.decode("utf-8") or "{}")
    except json.JSONDecodeError:
        return {}


def _stock_portfolio_payload_for_user(user, company):
    summary = build_portfolio_summary(user)
    stock_transactions = fetch_trade_transaction_page(user, company=company, limit=20)
    markers = build_chart_markers(user, company)
    stock_position = next(
        (holding for holding in summary["holdings"] if holding["ticker"] == company.ticker),
        None,
    )
    reference_price = None
    reference_price_source = ""
    try:
        quote = resolve_execution_quote(company, summary["currency"])
        reference_price = format(quote.price, "f")
        reference_price_source = quote.reference_price_source
    except PortfolioError:
        if stock_position and stock_position.get("current_price") is not None:
            reference_price = stock_position["current_price"]
            reference_price_source = "portfolio_snapshot"

    return {
        "portfolio": summary,
        "stock_position": stock_position,
        "stock_transactions": stock_transactions,
        "chart_markers": markers,
        "reference_price": reference_price,
        "reference_price_source": reference_price_source,
    }


@require_GET
def stock_detail_paper_payload(request, ticker):
    if not request.user.is_authenticated:
        return JsonResponse({"error": "Authentication required."}, status=401)

    original_ticker = unquote(ticker).strip()
    company = get_object_or_404(Company, ticker__iexact=original_ticker)
    return JsonResponse(_stock_portfolio_payload_for_user(request.user, company))


@require_POST
def stock_detail_paper_trade(request, ticker):
    if not request.user.is_authenticated:
        return JsonResponse({"error": "Authentication required."}, status=401)

    original_ticker = unquote(ticker).strip()
    company = get_object_or_404(Company, ticker__iexact=original_ticker)
    payload = _parse_json_payload(request)
    action = (payload.get("action") or "").strip().lower()

    try:
        if action == "buy":
            execute_buy(
                request.user,
                company,
                amount=payload.get("amount"),
                quantity=payload.get("quantity"),
                notes=(payload.get("notes") or "Paper buy"),
            )
        elif action == "sell":
            execute_sell(
                request.user,
                company,
                amount=payload.get("amount"),
                quantity=payload.get("quantity"),
                notes=(payload.get("notes") or "Paper sell"),
            )
        else:
            return JsonResponse({"error": "Unsupported action."}, status=400)
    except PortfolioError as exc:
        return JsonResponse({"error": str(exc)}, status=400)

    return JsonResponse(_stock_portfolio_payload_for_user(request.user, company))


__all__ = [
    "build_tick_positions",
    "stock_detail",
    "stock_detail_background_payload",
    "stock_detail_intelligence_page",
    "stock_detail_paper_payload",
    "stock_detail_paper_trade",
    "stock_detail_payload",
]

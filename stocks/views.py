import logging
from urllib.parse import unquote

from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render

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
from users.services import get_or_create_preferences

logger = logging.getLogger(__name__)
INITIAL_INTELLIGENCE_PAGE_SIZE = DEFAULT_INTELLIGENCE_PAGE_SIZE

EMPTY_COMPANY_INTELLIGENCE = {
    "website": "",
    "metrics": [],
    "sections": {
        "reports": {"items": [], "next_cursor": None, "has_more": False},
        "news": {"items": [], "next_cursor": None, "has_more": False},
        "insider": {"items": [], "next_cursor": None, "has_more": False},
    },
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
    metrics = []
    try:
        company_intelligence = fetch_company_intelligence(company)
        website = company_intelligence.get("website") or ""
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
    metric_history = build_metric_history_payload(company)

    return JsonResponse(
        {
            "all_data": all_data,
            "company_intelligence": {
                "website": website,
                "metrics": metrics,
                "sections": sections,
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


__all__ = [
    "build_tick_positions",
    "stock_detail",
    "stock_detail_background_payload",
    "stock_detail_intelligence_page",
    "stock_detail_payload",
]

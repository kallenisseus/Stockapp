from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET

from news.global_intelligence import (
    DEFAULT_GLOBAL_INTELLIGENCE_PAGE_SIZE,
    MAX_GLOBAL_INTELLIGENCE_PAGE_SIZE,
    fetch_global_intelligence_page,
)
from news.utils import (
    get_companies_from_db,
    get_company_website_from_bolagsverket,
    scrape_financial_reports,
)


def swedish_reports():
    """Legacy helper for the dedicated news page."""
    companies = get_companies_from_db(limit=50)
    all_reports = {}
    for company in companies:
        website = get_company_website_from_bolagsverket(company.name)
        if website:
            all_reports[company.ticker] = scrape_financial_reports(website)
        else:
            all_reports[company.ticker] = []
    return all_reports


def news_page(request):
    """Render the news page with legacy Swedish report scraping output."""
    return render(request, "news/news.html", {"all_reports": swedish_reports()})


@require_GET
def global_intelligence_page(request):
    """Serve paginated global intelligence rows for home-page/global AI use."""
    limit_raw = request.GET.get("limit")
    try:
        limit = int(limit_raw) if limit_raw is not None else DEFAULT_GLOBAL_INTELLIGENCE_PAGE_SIZE
    except (TypeError, ValueError):
        limit = DEFAULT_GLOBAL_INTELLIGENCE_PAGE_SIZE
    limit = max(1, min(limit, MAX_GLOBAL_INTELLIGENCE_PAGE_SIZE))

    cursor = request.GET.get("cursor") or None
    category = request.GET.get("category") or None
    payload = fetch_global_intelligence_page(category=category, limit=limit, cursor=cursor)
    return JsonResponse(payload)

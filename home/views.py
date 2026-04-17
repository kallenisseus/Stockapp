import logging
from django.shortcuts import render
from news.global_intelligence import refresh_global_intelligence_if_stale
from news.global_intelligence.storage import (
    DEFAULT_GLOBAL_INTELLIGENCE_PAGE_SIZE,
    fetch_global_intelligence_page,
)
from search.models import Company
from stocks.services.market_quotes import converted_quote_for_company
from users.models import UserWatchlist
from users.services import (
    DEFAULT_WATCHLIST_SIZE,
    get_or_create_preferences,
)

logger = logging.getLogger(__name__)


def home_view(request):
    """Render homepage stocks plus global intelligence and AI panel context."""
    preference = get_or_create_preferences(request.user)
    target_currency = getattr(preference, "currency", "USD")

    try:
        refresh_global_intelligence_if_stale()
    except Exception as exc:
        logger.warning("Global intelligence refresh failed on home view: %s", exc)

    if request.user.is_authenticated:
        watchlist = (
            UserWatchlist.objects.filter(user=request.user)
            .select_related("company")
            .order_by("created_at")[:DEFAULT_WATCHLIST_SIZE]
        )
        companies = [item.company for item in watchlist]
    else:
        companies = list(Company.objects.order_by("?")[:DEFAULT_WATCHLIST_SIZE])

    stocks = []
    for company in companies:
        quote = converted_quote_for_company(company, target_currency)
        stocks.append(
            {
                "company": company,
                "quote": quote,
            }
        )

    global_news_page = fetch_global_intelligence_page(
        limit=DEFAULT_GLOBAL_INTELLIGENCE_PAGE_SIZE,
    )

    return render(
        request,
        "home/home.html",
        {
            "stocks": stocks,
            "global_news_items": global_news_page["items"],
            "global_news_has_more": global_news_page["has_more"],
            "global_news_next_cursor": global_news_page["next_cursor"],
            "selected_currency": target_currency,
        },
    )

    

# StockP\stockapp\home\views.py

from django.shortcuts import render
from search.models import Company
from stocks.services import converted_quote_for_company
from users.models import UserWatchlist
from users.services import (
    DEFAULT_WATCHLIST_SIZE,
    ensure_watchlist_size,
    get_or_create_preferences,
)

def home_view(request):
    preference = get_or_create_preferences(request.user)
    target_currency = getattr(preference, "currency", "USD")

    if request.user.is_authenticated:
        ensure_watchlist_size(request.user, target_size=DEFAULT_WATCHLIST_SIZE)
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

    return render(
        request,
        "home/home.html",
        {
            "stocks": stocks,
            "selected_currency": target_currency,
        },
    )

    

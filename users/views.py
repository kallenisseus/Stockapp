# stockapp/users/views.py

from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.shortcuts import redirect, render
from django.utils.translation import gettext as _

from stockapp.currency import format_currency
from stocks.services import converted_quote_for_company

from .forms import UserPreferenceForm, WatchlistAddForm
from .models import UserWatchlist
from .services import (
    DEFAULT_WATCHLIST_SIZE,
    ensure_watchlist_size,
    get_or_create_preferences,
    remove_watchlist_stock,
    replace_watchlist_with_random,
)

@login_required
def users_view(request):
    preference = get_or_create_preferences(request.user)

    if request.method == "POST":
        action = request.POST.get("action")

        if action == "update_preferences":
            preference_form = UserPreferenceForm(request.POST, instance=preference)
            if preference_form.is_valid():
                preference_form.save()
                messages.success(request, _("Settings updated."))
            else:
                messages.error(request, _("Could not update settings."))
            return redirect("users:profile")

        if action == "add_watchlist":
            add_form = WatchlistAddForm(request.POST)
            if add_form.is_valid():
                company = add_form.cleaned_data["company"]
                _watchlist_item, created = UserWatchlist.objects.get_or_create(
                    user=request.user,
                    company=company,
                )
                if created:
                    messages.success(request, _("Stock added to your watchlist."))
                else:
                    messages.info(request, _("Stock is already in your watchlist."))
            else:
                messages.error(request, _("Could not add stock."))
            return redirect("users:profile")

        if action == "remove_watchlist":
            company_id = request.POST.get("company_id")
            remove_watchlist_stock(request.user, company_id)
            messages.success(request, _("Stock removed from your watchlist."))
            return redirect("users:profile")

        if action == "randomize_watchlist":
            replace_watchlist_with_random(request.user, target_size=DEFAULT_WATCHLIST_SIZE)
            messages.success(request, _("Watchlist refreshed with random real stocks."))
            return redirect("users:profile")

    ensure_watchlist_size(request.user, target_size=DEFAULT_WATCHLIST_SIZE)
    watchlist = (
        UserWatchlist.objects.filter(user=request.user)
        .select_related("company")
        .order_by("created_at")
    )

    preference_form = UserPreferenceForm(instance=preference)
    add_form = WatchlistAddForm()
    selected_currency = preference.currency

    watchlist_rows = []
    total_value = 0.0
    for item in watchlist:
        quote = converted_quote_for_company(item.company, selected_currency)
        if quote and quote["current_price"] is not None:
            total_value += quote["current_price"]
        watchlist_rows.append({"item": item, "quote": quote})

    return render(
        request,
        "users/profile.html",
        {
            "profile_user": request.user,
            "watchlist_rows": watchlist_rows,
            "watchlist_count": len(watchlist_rows),
            "selected_currency": selected_currency,
            "total_value_display": format_currency(total_value, selected_currency),
            "preference_form": preference_form,
            "add_form": add_form,
        },
    )

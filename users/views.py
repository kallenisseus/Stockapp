# stockapp/users/views.py

from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.urls import reverse
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.decorators import method_decorator
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST
from allauth.account.views import LoginView

from stockapp.currency import format_currency
from stocks.services.market_quotes import converted_quote_for_company

from .forms import UserPreferenceForm, WatchlistAddForm
from .models import UserWatchlist
from .services import (
    DEFAULT_WATCHLIST_SIZE,
    get_or_create_preferences,
    remove_watchlist_stock,
    set_selected_currency,
)


@method_decorator(never_cache, name="dispatch")
class StockAppLoginView(LoginView):
    template_name = "account/login.html"


def _get_safe_redirect_target(request):
    next_url = request.POST.get("next") or request.META.get("HTTP_REFERER")
    if next_url and url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return next_url
    return reverse("home")


@require_POST
def update_currency(request):
    set_selected_currency(request, request.POST.get("currency"))
    return redirect(_get_safe_redirect_target(request))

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
                current_count = UserWatchlist.objects.filter(user=request.user).count()
                if current_count >= DEFAULT_WATCHLIST_SIZE:
                    messages.error(
                        request,
                        _("You can keep at most %(max)s stocks in your watchlist.") % {
                            "max": DEFAULT_WATCHLIST_SIZE,
                        },
                    )
                else:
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

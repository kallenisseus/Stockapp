from types import SimpleNamespace

from django.conf import settings
from django.contrib.auth import get_user_model

from search.models import Company
from stockapp.currency import normalize_target_currency

from .models import UserPreference, UserWatchlist

DEFAULT_WATCHLIST_SIZE = 10
DEMO_USERNAME = "Admin"
DEMO_PASSWORD = "Admin"
SESSION_CURRENCY_KEY = "preferred_currency"


def ensure_demo_admin_user():
    """
    Development convenience only: create/update Admin/Admin when DEBUG is enabled.
    """
    if not settings.DEBUG:
        return None

    User = get_user_model()
    user, created = User.objects.get_or_create(
        username=DEMO_USERNAME,
        defaults={
            "email": "admin@local.dev",
            "is_staff": True,
        },
    )
    if created or not user.check_password(DEMO_PASSWORD):
        user.set_password(DEMO_PASSWORD)
        user.save(update_fields=["password"])

    UserPreference.objects.get_or_create(user=user)
    return user


def get_or_create_preferences(user):
    if not getattr(user, "is_authenticated", False):
        return SimpleNamespace(language=settings.LANGUAGE_CODE, currency="USD")
    preference, _ = UserPreference.objects.get_or_create(user=user)
    return preference


def get_effective_preferences(request):
    user = getattr(request, "user", None)
    if getattr(user, "is_authenticated", False):
        return get_or_create_preferences(user)

    session = getattr(request, "session", None)
    session_currency = None
    if session is not None:
        session_currency = session.get(SESSION_CURRENCY_KEY)

    return SimpleNamespace(
        language=settings.LANGUAGE_CODE,
        currency=normalize_target_currency(session_currency),
    )


def set_selected_currency(request, currency):
    normalized_currency = normalize_target_currency(currency)
    user = getattr(request, "user", None)

    if getattr(user, "is_authenticated", False):
        preference = get_or_create_preferences(user)
        if preference.currency != normalized_currency:
            preference.currency = normalized_currency
            preference.save()
        request.user_preference = preference
    else:
        session = getattr(request, "session", None)
        if session is not None:
            session[SESSION_CURRENCY_KEY] = normalized_currency

    request.selected_currency = normalized_currency
    return normalized_currency

def remove_watchlist_stock(user, company_id):
    if not getattr(user, "is_authenticated", False):
        return
    UserWatchlist.objects.filter(user=user, company_id=company_id).delete()


def get_user_watchlist(user):
    if not getattr(user, "is_authenticated", False):
        return UserWatchlist.objects.none()
    return UserWatchlist.objects.filter(user=user).select_related("company")

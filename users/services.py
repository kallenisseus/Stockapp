from types import SimpleNamespace

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction

from search.models import Company

from .models import UserPreference, UserWatchlist

DEFAULT_WATCHLIST_SIZE = 10
DEMO_USERNAME = "Admin"
DEMO_PASSWORD = "Admin"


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


@transaction.atomic
def ensure_watchlist_size(user, target_size=DEFAULT_WATCHLIST_SIZE):
    if not getattr(user, "is_authenticated", False):
        return

    existing_ids = set(
        UserWatchlist.objects.filter(user=user).values_list("company_id", flat=True)
    )
    if len(existing_ids) >= target_size:
        return

    missing = target_size - len(existing_ids)
    candidates = (
        Company.objects.exclude(id__in=existing_ids).order_by("?")[:missing]
    )
    UserWatchlist.objects.bulk_create(
        [UserWatchlist(user=user, company=company) for company in candidates],
        ignore_conflicts=True,
    )


@transaction.atomic
def replace_watchlist_with_random(user, target_size=DEFAULT_WATCHLIST_SIZE):
    if not getattr(user, "is_authenticated", False):
        return

    UserWatchlist.objects.filter(user=user).delete()
    selected = Company.objects.order_by("?")[:target_size]
    UserWatchlist.objects.bulk_create(
        [UserWatchlist(user=user, company=company) for company in selected],
        ignore_conflicts=True,
    )


def remove_watchlist_stock(user, company_id):
    if not getattr(user, "is_authenticated", False):
        return
    UserWatchlist.objects.filter(user=user, company_id=company_id).delete()


def get_user_watchlist(user):
    if not getattr(user, "is_authenticated", False):
        return UserWatchlist.objects.none()
    return UserWatchlist.objects.filter(user=user).select_related("company")

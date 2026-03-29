from django.conf import settings
from django.db import models

from search.models import Company
from stockapp.currency import SUPPORTED_CURRENCIES


LANGUAGE_CHOICES = [
    ("en", "English"),
    ("sv", "Svenska"),
]


CURRENCY_CHOICES = [(currency, currency) for currency in SUPPORTED_CURRENCIES]


class UserPreference(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="preferences",
    )
    language = models.CharField(max_length=8, choices=LANGUAGE_CHOICES, default="en")
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES, default="USD")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user.username} preferences"


class UserWatchlist(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="watchlist_items",
    )
    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        related_name="watchlisted_by",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user", "company")
        ordering = ("created_at",)

    def __str__(self):
        return f"{self.user.username}: {self.company.ticker}"

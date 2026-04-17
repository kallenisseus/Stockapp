from django.contrib import admin

from .models import (
    PaperPortfolio,
    PaperPosition,
    PaperTransaction,
    UserPreference,
    UserWatchlist,
)


@admin.register(UserPreference)
class UserPreferenceAdmin(admin.ModelAdmin):
    list_display = ("user", "language", "currency", "updated_at")
    search_fields = ("user__username", "user__email")


@admin.register(UserWatchlist)
class UserWatchlistAdmin(admin.ModelAdmin):
    list_display = ("user", "company", "created_at")
    search_fields = ("user__username", "company__ticker", "company__name")


@admin.register(PaperPortfolio)
class PaperPortfolioAdmin(admin.ModelAdmin):
    list_display = ("user", "currency", "total_budget", "available_cash", "updated_at")
    search_fields = ("user__username", "user__email")


@admin.register(PaperPosition)
class PaperPositionAdmin(admin.ModelAdmin):
    list_display = ("portfolio", "company", "quantity", "average_cost", "realized_pnl", "updated_at")
    search_fields = ("portfolio__user__username", "company__ticker", "company__name")


@admin.register(PaperTransaction)
class PaperTransactionAdmin(admin.ModelAdmin):
    list_display = (
        "portfolio",
        "company",
        "transaction_type",
        "quantity",
        "price_per_share",
        "total_amount",
        "cash_delta",
        "executed_at",
    )
    search_fields = ("portfolio__user__username", "company__ticker", "company__name", "notes")
    list_filter = ("transaction_type", "portfolio_currency", "source_currency")

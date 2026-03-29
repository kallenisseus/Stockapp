from django.contrib import admin

from .models import UserPreference, UserWatchlist


@admin.register(UserPreference)
class UserPreferenceAdmin(admin.ModelAdmin):
    list_display = ("user", "language", "currency", "updated_at")
    search_fields = ("user__username", "user__email")


@admin.register(UserWatchlist)
class UserWatchlistAdmin(admin.ModelAdmin):
    list_display = ("user", "company", "created_at")
    search_fields = ("user__username", "company__ticker", "company__name")

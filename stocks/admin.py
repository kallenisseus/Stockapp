from django.contrib import admin

from .models import StockAISummary, StoredMetricSnapshot, StoredPriceBar, StoredPriceSyncMarker


@admin.register(StoredPriceBar)
class StoredPriceBarAdmin(admin.ModelAdmin):
    list_display = ("company", "granularity", "bar_date", "close", "volume", "source_currency")
    list_filter = ("granularity", "source_currency")
    search_fields = ("company__ticker", "company__name")
    ordering = ("company__ticker", "-bar_date")


@admin.register(StoredMetricSnapshot)
class StoredMetricSnapshotAdmin(admin.ModelAdmin):
    list_display = (
        "company",
        "snapshot_kind",
        "snapshot_date",
        "trailing_pe",
        "market_cap",
        "dividend_yield",
        "source_currency",
    )
    list_filter = ("snapshot_kind", "source_currency")
    search_fields = ("company__ticker", "company__name")
    ordering = ("company__ticker", "-snapshot_date")


@admin.register(StoredPriceSyncMarker)
class StoredPriceSyncMarkerAdmin(admin.ModelAdmin):
    list_display = ("company", "source_currency", "last_bar_date", "last_synced_at")
    list_filter = ("source_currency",)
    search_fields = ("company__ticker", "company__name")
    ordering = ("company__ticker",)


@admin.register(StockAISummary)
class StockAISummaryAdmin(admin.ModelAdmin):
    list_display = ("company", "currency", "refreshed_at", "updated_at")
    list_filter = ("currency",)
    search_fields = ("company__ticker", "company__name")
    ordering = ("company__ticker", "currency")

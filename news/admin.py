from django.contrib import admin

from .models import CompanyIntelligenceItem, GlobalIntelligenceItem


@admin.register(CompanyIntelligenceItem)
class CompanyIntelligenceItemAdmin(admin.ModelAdmin):
    list_display = ("company", "category", "item_date", "title", "source", "last_seen_at")
    list_filter = ("category", "source")
    search_fields = ("company__ticker", "company__name", "title", "url")
    ordering = ("company__ticker", "category", "-item_date", "-id")


@admin.register(GlobalIntelligenceItem)
class GlobalIntelligenceItemAdmin(admin.ModelAdmin):
    list_display = ("category", "item_date", "title", "source", "last_seen_at")
    list_filter = ("category", "source")
    search_fields = ("title", "url", "summary", "impact_summary")
    ordering = ("-item_date", "-id")

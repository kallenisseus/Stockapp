from django.contrib import admin

from .models import CompanyAnalysisSummary, CompanyAnalysisSummaryVersion, UserStockDecisionContext


@admin.register(UserStockDecisionContext)
class UserStockDecisionContextAdmin(admin.ModelAdmin):
    list_display = ("user", "company", "last_decision_type", "thesis_state", "last_context_refresh_at")
    search_fields = ("user__username", "company__ticker", "company__name")
    list_filter = ("thesis_state", "last_decision_type")
    readonly_fields = ("created_at", "updated_at", "baseline_generated_at", "last_context_refresh_at")


@admin.register(CompanyAnalysisSummary)
class CompanyAnalysisSummaryAdmin(admin.ModelAdmin):
    list_display = ("company", "summary_version", "rolling_thesis_state", "rolling_cutoff_date", "updated_at")
    search_fields = ("company__ticker", "company__name")
    list_filter = ("rolling_thesis_state",)
    readonly_fields = ("created_at", "updated_at")


@admin.register(CompanyAnalysisSummaryVersion)
class CompanyAnalysisSummaryVersionAdmin(admin.ModelAdmin):
    list_display = ("summary", "version_number", "version_kind", "cutoff_start_date", "cutoff_end_date", "created_at")
    search_fields = ("summary__company__ticker", "summary__company__name")
    list_filter = ("version_kind",)
    readonly_fields = ("created_at",)

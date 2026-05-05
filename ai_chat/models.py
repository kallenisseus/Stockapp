from decimal import Decimal

from django.conf import settings
from django.db import models

from search.models import Company


class UserStockDecisionContext(models.Model):
    """Persistent per-user stock memory used by home prediction and future AI decisions."""

    DECISION_BUY = "buy"
    DECISION_SELL = "sell"
    DECISION_HOLD = "hold"
    DECISION_TRIM = "trim"
    DECISION_WATCH = "watch"
    DECISION_NONE = "none"
    DECISION_CHOICES = (
        (DECISION_BUY, "Buy"),
        (DECISION_SELL, "Sell"),
        (DECISION_HOLD, "Hold"),
        (DECISION_TRIM, "Trim"),
        (DECISION_WATCH, "Watch"),
        (DECISION_NONE, "No action"),
    )

    THESIS_IMPROVING = "improving"
    THESIS_STABLE = "stable"
    THESIS_WEAKENING = "weakening"
    THESIS_UNCERTAIN = "uncertain"
    THESIS_CHOICES = (
        (THESIS_IMPROVING, "Improving"),
        (THESIS_STABLE, "Stable"),
        (THESIS_WEAKENING, "Weakening"),
        (THESIS_UNCERTAIN, "Uncertain"),
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="stock_decision_contexts",
    )
    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        related_name="user_decision_contexts",
    )
    baseline_thesis = models.TextField(blank=True)
    latest_ai_summary = models.TextField(blank=True)
    latest_company_news_summary = models.TextField(blank=True)
    latest_insider_trades_summaries = models.JSONField(default=list, blank=True)
    latest_global_news_summaries = models.JSONField(default=list, blank=True)
    latest_decision_supporting_news = models.JSONField(default=list, blank=True)
    latest_report_summary = models.TextField(blank=True)
    last_decision_type = models.CharField(max_length=16, choices=DECISION_CHOICES, blank=True)
    last_decision_reason = models.TextField(blank=True)
    thesis_state = models.CharField(
        max_length=16,
        choices=THESIS_CHOICES,
        default=THESIS_UNCERTAIN,
    )
    thesis_evolution_summary = models.TextField(blank=True)
    context_score_adjustment = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    is_baseline_ready = models.BooleanField(default=False)
    baseline_generated_at = models.DateTimeField(null=True, blank=True)
    last_context_refresh_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("user_id", "company__ticker")
        constraints = [
            models.UniqueConstraint(
                fields=("user", "company"),
                name="unique_user_stock_decision_context",
            ),
        ]
        indexes = [
            models.Index(fields=("user", "company", "updated_at", "id")),
            models.Index(fields=("company", "updated_at", "id")),
            models.Index(fields=("user", "last_context_refresh_at", "id")),
        ]

    def __str__(self):
        return f"{self.user_id}:{self.company.ticker} decision context"


class CompanyAnalysisSummary(models.Model):
    """Current shared company-analysis memory (baseline memo + rolling thesis)."""

    THESIS_STRENGTHENING = "strengthening"
    THESIS_STABLE = "stable"
    THESIS_WEAKENING = "weakening"
    THESIS_MIXED = "mixed"
    THESIS_UNCERTAIN = "uncertain"
    THESIS_STATE_CHOICES = (
        (THESIS_STRENGTHENING, "Strengthening"),
        (THESIS_STABLE, "Stable"),
        (THESIS_WEAKENING, "Weakening"),
        (THESIS_MIXED, "Mixed"),
        (THESIS_UNCERTAIN, "Uncertain"),
    )

    company = models.OneToOneField(
        Company,
        on_delete=models.CASCADE,
        related_name="analysis_summary",
    )

    baseline_generated_at = models.DateTimeField(null=True, blank=True)
    baseline_cutoff_date = models.DateField(null=True, blank=True)
    baseline_company_overview = models.TextField(blank=True)
    baseline_business_model = models.TextField(blank=True)
    baseline_business_keywords = models.JSONField(default=list, blank=True)
    baseline_geography_keywords = models.JSONField(default=list, blank=True)
    baseline_risk_keywords = models.JSONField(default=list, blank=True)
    baseline_what_moves_stock = models.JSONField(default=list, blank=True)
    baseline_key_risk_reward_drivers = models.JSONField(default=list, blank=True)
    baseline_sector_sensitivity = models.TextField(blank=True)
    baseline_investment_profile = models.JSONField(default=dict, blank=True)

    rolling_generated_at = models.DateTimeField(null=True, blank=True)
    rolling_cutoff_date = models.DateField(null=True, blank=True)
    rolling_thesis_summary = models.TextField(blank=True)
    rolling_thesis_state = models.CharField(
        max_length=16,
        choices=THESIS_STATE_CHOICES,
        default=THESIS_UNCERTAIN,
    )

    latest_material_company_events = models.JSONField(default=list, blank=True)
    latest_material_macro_events = models.JSONField(default=list, blank=True)
    latest_causal_analysis = models.JSONField(default=list, blank=True)
    rolling_what_changed = models.JSONField(default=list, blank=True)
    rolling_new_catalysts = models.JSONField(default=list, blank=True)
    rolling_new_risks = models.JSONField(default=list, blank=True)
    rolling_most_relevant_evidence = models.JSONField(default=list, blank=True)

    summary_version = models.PositiveIntegerField(default=0)
    source_window_start = models.DateField(null=True, blank=True)
    source_window_end = models.DateField(null=True, blank=True)
    model_name = models.CharField(max_length=120, blank=True)
    last_raw_response_hash = models.CharField(max_length=64, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("company__ticker",)
        indexes = [
            models.Index(fields=("rolling_cutoff_date", "id")),
            models.Index(fields=("updated_at", "id")),
        ]

    def __str__(self):
        return f"{self.company.ticker} analysis summary v{self.summary_version}"


class CompanyScenarioSummary(models.Model):
    """Shared AI-generated bull/base/bear scenario memory for one company."""

    company = models.OneToOneField(
        Company,
        on_delete=models.CASCADE,
        related_name="scenario_summary",
    )
    generated_at = models.DateTimeField(null=True, blank=True)
    source_window_start = models.DateField(null=True, blank=True)
    source_window_end = models.DateField(null=True, blank=True)
    bull_case = models.JSONField(default=dict, blank=True)
    base_case = models.JSONField(default=dict, blank=True)
    bear_case = models.JSONField(default=dict, blank=True)
    key_variables = models.JSONField(default=list, blank=True)
    watch_triggers = models.JSONField(default=list, blank=True)
    model_name = models.CharField(max_length=120, blank=True)
    raw_response = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("company__ticker",)
        indexes = [
            models.Index(fields=("generated_at", "id")),
            models.Index(fields=("updated_at", "id")),
        ]

    def __str__(self):
        return f"{self.company.ticker} scenario summary"


class CompanyAnalysisSummaryVersion(models.Model):
    """Append-only audit/version history for company analysis summary updates."""

    KIND_INITIAL_BASELINE = "initial_baseline"
    KIND_INCREMENTAL_UPDATE = "incremental_update"
    KIND_FULL_REBUILD = "full_rebuild"
    VERSION_KIND_CHOICES = (
        (KIND_INITIAL_BASELINE, "Initial baseline"),
        (KIND_INCREMENTAL_UPDATE, "Incremental update"),
        (KIND_FULL_REBUILD, "Full rebuild"),
    )

    summary = models.ForeignKey(
        CompanyAnalysisSummary,
        on_delete=models.CASCADE,
        related_name="versions",
    )
    version_number = models.PositiveIntegerField()
    version_kind = models.CharField(max_length=24, choices=VERSION_KIND_CHOICES)
    cutoff_start_date = models.DateField(null=True, blank=True)
    cutoff_end_date = models.DateField(null=True, blank=True)
    baseline_snapshot = models.JSONField(default=dict, blank=True)
    rolling_snapshot = models.JSONField(default=dict, blank=True)
    evidence_snapshot = models.JSONField(default=dict, blank=True)
    raw_llm_response = models.TextField(blank=True)
    parsed_payload = models.JSONField(default=dict, blank=True)
    model_name = models.CharField(max_length=120, blank=True)
    latency_ms = models.PositiveIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("summary_id", "-version_number", "-id")
        constraints = [
            models.UniqueConstraint(
                fields=("summary", "version_number"),
                name="unique_company_analysis_version_per_summary",
            ),
        ]
        indexes = [
            models.Index(fields=("summary", "version_number", "id")),
            models.Index(fields=("version_kind", "created_at", "id")),
        ]

    def __str__(self):
        return f"{self.summary.company.ticker} analysis version {self.version_number}"

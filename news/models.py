from django.db import models
from django.utils import timezone

from search.models import Company


class CompanyIntelligenceItem(models.Model):
    CATEGORY_REPORTS = "reports"
    CATEGORY_NEWS = "news"
    CATEGORY_INSIDER = "insider"
    CATEGORY_CHOICES = (
        (CATEGORY_REPORTS, "Reports Filings"),
        (CATEGORY_NEWS, "News"),
        (CATEGORY_INSIDER, "Insider Trades"),
    )

    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        related_name="intelligence_items",
    )
    category = models.CharField(max_length=16, choices=CATEGORY_CHOICES)
    title = models.CharField(max_length=512)
    url = models.URLField(max_length=1000)
    source = models.CharField(max_length=80, blank=True)
    form_label = models.CharField(max_length=80, blank=True)
    item_date = models.DateField(null=True, blank=True)
    ai_summary = models.TextField(blank=True)
    ai_why_it_matters = models.TextField(blank=True)
    ai_direction = models.CharField(max_length=16, blank=True)
    ai_horizon_relevance = models.CharField(max_length=16, blank=True)
    ai_summary_generated_at = models.DateTimeField(null=True, blank=True)
    report_excerpt = models.TextField(blank=True)
    report_summary = models.JSONField(default=dict, blank=True)
    report_summary_schema_version = models.PositiveSmallIntegerField(default=0)
    report_summary_generated_at = models.DateTimeField(null=True, blank=True)
    first_seen_at = models.DateTimeField(default=timezone.now)
    last_seen_at = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("company_id", "category", "-item_date", "-id")
        constraints = [
            models.UniqueConstraint(
                fields=("company", "category", "url"),
                name="unique_company_intelligence_item",
            ),
        ]
        indexes = [
            models.Index(fields=("company", "category", "item_date", "id")),
            models.Index(fields=("company", "category")),
        ]

    def __str__(self):
        return f"{self.company.ticker} {self.category} {self.title[:60]}"


class GlobalIntelligenceItem(models.Model):
    """Persisted global/macroeconomic intelligence entries used on home and AI prediction."""

    CATEGORY_MACRO = "macro"
    CATEGORY_SECTOR = "sector"
    CATEGORY_MARKET = "market"
    CATEGORY_CHOICES = (
        (CATEGORY_MACRO, "Macro"),
        (CATEGORY_SECTOR, "Sector"),
        (CATEGORY_MARKET, "Market"),
    )

    category = models.CharField(max_length=16, choices=CATEGORY_CHOICES)
    title = models.CharField(max_length=512)
    url = models.URLField(max_length=1000)
    source = models.CharField(max_length=80, blank=True)
    summary = models.TextField(blank=True)
    impact_summary = models.TextField(blank=True)
    item_date = models.DateField(null=True, blank=True)
    first_seen_at = models.DateTimeField(default=timezone.now)
    last_seen_at = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-item_date", "-id")
        constraints = [
            models.UniqueConstraint(
                fields=("category", "url"),
                name="unique_global_intelligence_item",
            ),
        ]
        indexes = [
            models.Index(fields=("category", "item_date", "id")),
            models.Index(fields=("item_date", "id")),
        ]

    def __str__(self):
        return f"{self.category} {self.title[:60]}"

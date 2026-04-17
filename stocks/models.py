from django.db import models

from search.models import Company


class StoredPriceBar(models.Model):
    GRANULARITY_DAILY = "daily"
    GRANULARITY_WEEKLY = "weekly"
    GRANULARITY_CHOICES = (
        (GRANULARITY_DAILY, "Daily"),
        (GRANULARITY_WEEKLY, "Weekly"),
    )

    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        related_name="stored_price_bars",
    )
    granularity = models.CharField(max_length=8, choices=GRANULARITY_CHOICES)
    bar_date = models.DateField()
    source_currency = models.CharField(max_length=8, default="USD")
    open = models.FloatField()
    high = models.FloatField()
    low = models.FloatField()
    close = models.FloatField()
    volume = models.BigIntegerField(null=True, blank=True)
    fetched_at = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("company_id", "granularity", "bar_date")
        constraints = [
            models.UniqueConstraint(
                fields=("company", "granularity", "bar_date"),
                name="unique_price_bar_per_company_date",
            ),
        ]
        indexes = [
            models.Index(fields=("company", "granularity", "bar_date")),
        ]

    def __str__(self):
        return f"{self.company.ticker} {self.granularity} {self.bar_date}"


class StoredPriceSyncMarker(models.Model):
    company = models.OneToOneField(
        Company,
        on_delete=models.CASCADE,
        related_name="stored_price_sync_marker",
    )
    source_currency = models.CharField(max_length=8, default="USD")
    last_bar_date = models.DateField(null=True, blank=True)
    last_synced_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("company_id",)
        verbose_name = "Stored price sync marker"
        verbose_name_plural = "Stored price sync markers"

    def __str__(self):
        last_bar = self.last_bar_date.isoformat() if self.last_bar_date else "-"
        return f"{self.company.ticker} sync marker ({last_bar})"


class StoredMetricSnapshot(models.Model):
    SNAPSHOT_DAILY = "daily"
    SNAPSHOT_WEEKLY = "weekly"
    SNAPSHOT_KIND_CHOICES = (
        (SNAPSHOT_DAILY, "Daily"),
        (SNAPSHOT_WEEKLY, "Weekly"),
    )

    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        related_name="stored_metric_snapshots",
    )
    snapshot_kind = models.CharField(max_length=8, choices=SNAPSHOT_KIND_CHOICES)
    snapshot_date = models.DateField()
    source_currency = models.CharField(max_length=8, default="USD")
    trailing_pe = models.FloatField(null=True, blank=True)
    forward_pe = models.FloatField(null=True, blank=True)
    price_to_book = models.FloatField(null=True, blank=True)
    market_cap = models.FloatField(null=True, blank=True)
    enterprise_value = models.FloatField(null=True, blank=True)
    dividend_yield = models.FloatField(null=True, blank=True)
    beta = models.FloatField(null=True, blank=True)
    fifty_two_week_high = models.FloatField(null=True, blank=True)
    fifty_two_week_low = models.FloatField(null=True, blank=True)
    regular_market_volume = models.BigIntegerField(null=True, blank=True)
    fetched_at = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("company_id", "snapshot_kind", "snapshot_date")
        constraints = [
            models.UniqueConstraint(
                fields=("company", "snapshot_kind", "snapshot_date"),
                name="unique_metric_snapshot_per_company_date",
            ),
        ]
        indexes = [
            models.Index(fields=("company", "snapshot_kind", "snapshot_date")),
        ]

    def __str__(self):
        return f"{self.company.ticker} {self.snapshot_kind} {self.snapshot_date}"


class StockAISummary(models.Model):
    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        related_name="ai_summaries",
    )
    currency = models.CharField(max_length=3, default="USD")
    summary_payload = models.JSONField(default=dict, blank=True)
    summary_text = models.TextField(blank=True)
    refreshed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("company_id", "currency")
        constraints = [
            models.UniqueConstraint(
                fields=("company", "currency"),
                name="unique_stock_ai_summary_per_currency",
            ),
        ]
        indexes = [
            models.Index(fields=("company", "currency")),
            models.Index(fields=("refreshed_at",)),
        ]

    def __str__(self):
        return f"{self.company.ticker} summary ({self.currency})"

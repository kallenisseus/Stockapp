"""Database writes for generated company intelligence item summary fields."""

import logging
import time

from django.utils import timezone

from news.models import CompanyIntelligenceItem

from .service import build_intelligence_item_summary_payload

logger = logging.getLogger(__name__)

DEFAULT_MAX_ITEM_SUMMARIES_PER_RUN = 4
DEFAULT_ITEM_SUMMARY_TIME_BUDGET_SECONDS = 20.0


def _needs_summary(row, *, force):
    return (
        force
        or not row.ai_summary_generated_at
        or not row.ai_summary
        or not row.ai_why_it_matters
        or not row.ai_direction
        or not row.ai_horizon_relevance
    )


def ensure_intelligence_item_summaries(
    company,
    *,
    categories=None,
    force=False,
    max_items=DEFAULT_MAX_ITEM_SUMMARIES_PER_RUN,
    time_budget_seconds=DEFAULT_ITEM_SUMMARY_TIME_BUDGET_SECONDS,
):
    """Fill missing generated summary fields on stored company intelligence rows."""
    queryset = CompanyIntelligenceItem.objects.filter(company=company)
    if categories:
        queryset = queryset.filter(category__in=list(categories))

    logger.info(
        "Company intelligence item summary pass start for %s (force=%s, max_items=%s, budget=%.1fs)",
        company.ticker,
        force,
        max_items,
        float(time_budget_seconds or 0.0),
    )
    started_at = time.monotonic()
    updated = 0
    for row in queryset.order_by("-item_date", "-id"):
        if max_items is not None and updated >= max_items:
            logger.info("Company intelligence item summary pass hit max_items for %s after %s item(s)", company.ticker, updated)
            break
        elapsed = time.monotonic() - started_at
        if time_budget_seconds is not None and elapsed >= float(time_budget_seconds):
            logger.warning(
                "Company intelligence item summary pass hit time budget for %s after %.2fs",
                company.ticker,
                elapsed,
            )
            break
        if not _needs_summary(row, force=force):
            continue
        try:
            payload = build_intelligence_item_summary_payload(row)
        except Exception as exc:
            logger.warning("Company intelligence item summary AI failed for %s: %s", row.url, exc)
            continue
        row.ai_summary = payload["summary"]
        row.ai_why_it_matters = payload["why_it_matters"]
        row.ai_direction = payload["direction"]
        row.ai_horizon_relevance = payload["horizon_relevance_5_20d"]
        row.ai_summary_generated_at = timezone.now()
        row.save(
            update_fields=[
                "ai_summary",
                "ai_why_it_matters",
                "ai_direction",
                "ai_horizon_relevance",
                "ai_summary_generated_at",
                "updated_at",
            ]
        )
        updated += 1
    logger.info(
        "Company intelligence item summary pass done for %s with %s updated row(s) in %.2fs",
        company.ticker,
        updated,
        time.monotonic() - started_at,
    )
    return updated

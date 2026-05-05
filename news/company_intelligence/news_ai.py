"""AI summaries for newly ingested company-news rows."""

import logging

from django.utils import timezone

from ai_chat.services.intelligence_item_ai.service import build_intelligence_item_summary_payload
from news.models import CompanyIntelligenceItem

logger = logging.getLogger(__name__)


def _has_item_summary(row):
    return all(
        [
            row.ai_summary_generated_at,
            row.ai_summary,
            row.ai_why_it_matters,
            row.ai_direction,
            row.ai_horizon_relevance,
        ]
    )


def summarize_news_rows(rows, *, force=False, max_items=None):
    """Generate reusable AI fields for new company-news rows."""
    updated = 0
    for row in rows:
        if row.category != CompanyIntelligenceItem.CATEGORY_NEWS:
            continue
        if max_items is not None and updated >= max_items:
            break
        if not force and _has_item_summary(row):
            continue
        try:
            payload = build_intelligence_item_summary_payload(row)
        except Exception as exc:
            logger.warning("Company news summary AI failed for %s: %s", row.url, exc)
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
    return updated

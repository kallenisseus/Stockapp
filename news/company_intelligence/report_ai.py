"""AI extraction and summaries for newly ingested report rows."""

import logging

from django.utils import timezone

from ai_chat.services.report_summary_ai.prompts import CURRENT_REPORT_SUMMARY_SCHEMA_VERSION
from ai_chat.services.report_summary_ai.service import build_report_summary_payload
from news.models import CompanyIntelligenceItem

logger = logging.getLogger(__name__)


def _has_current_report_summary(row):
    return (
        row.report_summary_generated_at
        and bool(row.report_summary)
        and row.report_summary_schema_version == CURRENT_REPORT_SUMMARY_SCHEMA_VERSION
    )


def summarize_report_rows(rows, *, force=False, max_reports=None):
    """Extract report text and save structured report summaries for new rows."""
    updated = 0
    for row in rows:
        if row.category != CompanyIntelligenceItem.CATEGORY_REPORTS:
            continue
        if max_reports is not None and updated >= max_reports:
            break
        if not force and _has_current_report_summary(row):
            continue
        try:
            payload = build_report_summary_payload(row)
        except Exception as exc:
            logger.warning("Report summary AI failed for %s: %s", row.url, exc)
            continue
        row.report_excerpt = payload["excerpt"]
        row.report_summary = payload["summary"]
        row.report_summary_schema_version = CURRENT_REPORT_SUMMARY_SCHEMA_VERSION
        row.report_summary_generated_at = timezone.now()
        row.save(
            update_fields=[
                "report_excerpt",
                "report_summary",
                "report_summary_schema_version",
                "report_summary_generated_at",
                "updated_at",
            ]
        )
        updated += 1
    return updated

"""Database writes for Report Summary AI."""

import logging
import time

from django.utils import timezone

from news.models import CompanyIntelligenceItem

from .prompts import CURRENT_REPORT_SUMMARY_SCHEMA_VERSION
from .service import build_report_summary_payload

logger = logging.getLogger(__name__)

DEFAULT_MAX_REPORT_SUMMARIES_PER_RUN = 2
DEFAULT_REPORT_SUMMARY_TIME_BUDGET_SECONDS = 30.0


def normalize_url(url):
    """Lazy wrapper to avoid importing the news package during app discovery."""
    from news.company_intelligence.common import normalize_url as _normalize_url

    return _normalize_url(url)


def ensure_report_summaries(
    company,
    report_items=None,
    *,
    force=False,
    max_reports=DEFAULT_MAX_REPORT_SUMMARIES_PER_RUN,
    time_budget_seconds=DEFAULT_REPORT_SUMMARY_TIME_BUDGET_SECONDS,
):
    """Fill missing report summaries on stored report intelligence rows.

    Existing summaries are reused by default. `force=True` is reserved for an
    explicit rebuild, not for normal prediction-time fresh-news checks.
    """
    queryset = CompanyIntelligenceItem.objects.filter(
        company=company,
        category=CompanyIntelligenceItem.CATEGORY_REPORTS,
    )
    if report_items:
        urls = [normalize_url((item or {}).get("url")) for item in report_items]
        urls = [url for url in urls if url]
        if urls:
            queryset = queryset.filter(url__in=urls)

    logger.info(
        "Report summary pass start for %s (force=%s, max_reports=%s, budget=%.1fs)",
        company.ticker,
        force,
        max_reports,
        float(time_budget_seconds or 0.0),
    )
    started_at = time.monotonic()
    updated = 0
    for row in queryset.order_by("-item_date", "-id"):
        if max_reports is not None and updated >= max_reports:
            logger.info("Report summary pass hit max_reports for %s after %s item(s)", company.ticker, updated)
            break
        elapsed = time.monotonic() - started_at
        if time_budget_seconds is not None and elapsed >= float(time_budget_seconds):
            logger.warning(
                "Report summary pass hit time budget for %s after %.2fs; skipping remaining reports",
                company.ticker,
                elapsed,
            )
            break
        needs_refresh = (
            force
            or row.report_summary_generated_at is None
            or not bool(row.report_summary)
            or row.report_summary_schema_version != CURRENT_REPORT_SUMMARY_SCHEMA_VERSION
        )
        if not needs_refresh:
            continue
        try:
            logger.info("Report summary row start for %s %s", company.ticker, row.url)
            payload = build_report_summary_payload(row)
        except Exception as exc:
            logger.warning("Could not build report summary for %s: %s", row.url, exc)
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
        logger.info("Report summary row saved for %s %s", company.ticker, row.url)
    logger.info("Report summary pass done for %s with %s updated row(s) in %.2fs", company.ticker, updated, time.monotonic() - started_at)
    return updated

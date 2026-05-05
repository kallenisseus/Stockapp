"""Persistence helpers for Stock Scenario AI."""

from ai_chat.models import CompanyScenarioSummary


def serialize_company_scenario_summary(summary):
    """Serialize bull/base/bear scenario memory for prediction context."""
    if not summary:
        return {}
    return {
        "ticker": summary.company.ticker,
        "generated_at": summary.generated_at.isoformat() if summary.generated_at else None,
        "source_window": {
            "start": summary.source_window_start.isoformat() if summary.source_window_start else None,
            "end": summary.source_window_end.isoformat() if summary.source_window_end else None,
        },
        "bull_case": summary.bull_case or {},
        "base_case": summary.base_case or {},
        "bear_case": summary.bear_case or {},
        "key_variables": summary.key_variables or [],
        "watch_triggers": summary.watch_triggers or [],
        "model_name": summary.model_name,
        "updated_at": summary.updated_at.isoformat() if summary.updated_at else None,
    }


def save_company_scenario_summary(company, context, payload, *, raw_response="", model_name=""):
    """Create/update one company's scenario memory."""
    from datetime import date

    from django.utils import timezone

    def parse_date(value):
        if isinstance(value, date):
            return value
        text = str(value or "").strip()
        if not text:
            return None
        try:
            return date.fromisoformat(text[:10])
        except ValueError:
            return None

    source_window = context.get("source_window", {}) if isinstance(context, dict) else {}
    summary, _created = CompanyScenarioSummary.objects.update_or_create(
        company=company,
        defaults={
            "generated_at": timezone.now(),
            "source_window_start": parse_date(source_window.get("start")),
            "source_window_end": parse_date(source_window.get("end")),
            "bull_case": payload.get("bull_case") or {},
            "base_case": payload.get("base_case") or {},
            "bear_case": payload.get("bear_case") or {},
            "key_variables": payload.get("key_variables") or [],
            "watch_triggers": payload.get("watch_triggers") or [],
            "model_name": model_name or "",
            "raw_response": raw_response or "",
        },
    )
    return summary

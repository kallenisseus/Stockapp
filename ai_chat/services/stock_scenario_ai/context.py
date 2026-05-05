"""Build context for Stock Scenario AI."""

from django.db.models import Max
from django.utils import timezone

from ai_chat.services.stock_overview_ai.service import get_company_analysis_summary_for_prediction
from ai_chat.services.stock_overview_ai.store import serialize_company_analysis_summary
from news.models import CompanyIntelligenceItem, GlobalIntelligenceItem
from stocks.services.ai_context import build_stock_ai_context

MAX_COMPANY_ITEMS = 8
MAX_GLOBAL_ITEMS = 4


def _iso(value):
    return value.isoformat() if value else None


def _overview_from_serialized_summary(serialized_summary):
    baseline = serialized_summary.get("baseline", {}) if isinstance(serialized_summary, dict) else {}
    return {
        "company_overview": baseline.get("company_overview", ""),
        "business_model": baseline.get("business_model", ""),
        "investment_profile": baseline.get("investment_profile", {}),
        "business_keywords": baseline.get("business_keywords", []),
        "geography_keywords": baseline.get("geography_keywords", []),
        "risk_keywords": baseline.get("risk_keywords", []),
        "what_usually_moves_the_stock": baseline.get("what_usually_moves_the_stock", []),
        "key_risk_reward_drivers": baseline.get("key_risk_reward_drivers", []),
        "sector_sensitivity": baseline.get("sector_sensitivity", ""),
    }


def _latest_company_items(company):
    rows = list(
        CompanyIntelligenceItem.objects.filter(company=company)
        .order_by("-item_date", "-id")[:MAX_COMPANY_ITEMS]
    )
    out = []
    for row in rows:
        out.append(
            {
                "category": row.category,
                "date": _iso(row.item_date),
                "title": row.title,
                "summary": row.ai_summary,
                "why_it_matters": row.ai_why_it_matters,
                "direction": row.ai_direction,
                "horizon_relevance_5_20d": row.ai_horizon_relevance,
                "report_summary": row.report_summary if row.category == CompanyIntelligenceItem.CATEGORY_REPORTS else {},
            }
        )
    return out


def _latest_global_items():
    rows = list(GlobalIntelligenceItem.objects.order_by("-item_date", "-id")[:MAX_GLOBAL_ITEMS])
    return [
        {
            "category": row.category,
            "date": _iso(row.item_date),
            "title": row.title,
            "summary": row.summary,
            "impact_summary": row.impact_summary,
        }
        for row in rows
    ]


def latest_scenario_evidence_updated_at(company):
    """Return newest timestamp that should invalidate scenario memory."""
    latest_item = CompanyIntelligenceItem.objects.filter(company=company).aggregate(latest=Max("updated_at"))["latest"]
    try:
        summary_updated = company.analysis_summary.updated_at
    except Exception:
        summary_updated = None
    candidates = [value for value in [latest_item, summary_updated] if value]
    return max(candidates) if candidates else None


def build_company_scenario_context(company, target_currency):
    """Build compact evidence packet used to generate stock scenarios."""
    stock_context = build_stock_ai_context(company, target_currency, fast_mode=True)
    overview = {}
    rolling = {}
    try:
        summary = get_company_analysis_summary_for_prediction(company, target_currency)
        serialized = serialize_company_analysis_summary(summary)
        overview = _overview_from_serialized_summary(serialized)
        rolling = serialized.get("rolling", {})
    except Exception:
        pass

    company_items = _latest_company_items(company)
    dates = [
        row.item_date
        for row in CompanyIntelligenceItem.objects.filter(company=company).only("item_date")
        if row.item_date
    ]
    source_start = min(dates) if dates else None
    source_end = max(dates) if dates else timezone.now().date()

    return {
        "generated_at": timezone.now().isoformat(),
        "company": {
            "ticker": company.ticker,
            "name": company.name,
            "sector": company.sector,
            "market": company.market,
            "country": company.country,
        },
        "stock_overview": overview,
        "rolling_thesis": rolling,
        "market_context": {
            "latest_price": stock_context.get("latest_price"),
            "performance": stock_context.get("performance", {}),
            "valuation": stock_context.get("valuation", {}),
            "risk": stock_context.get("risk", {}),
        },
        "company_items": company_items,
        "global_items": _latest_global_items(),
        "source_window": {
            "start": _iso(source_start),
            "end": _iso(source_end),
        },
    }

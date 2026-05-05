"""Persistence helpers for company-analysis summary versions."""

from ai_chat.models import CompanyAnalysisSummaryVersion

from .normalization import _iso_date

def _baseline_snapshot_from_summary(summary):
    return {
        "baseline_generated_at": summary.baseline_generated_at.isoformat() if summary.baseline_generated_at else None,
        "baseline_cutoff_date": _iso_date(summary.baseline_cutoff_date),
        "baseline_company_overview": summary.baseline_company_overview,
        "baseline_business_model": summary.baseline_business_model,
        "baseline_business_keywords": summary.baseline_business_keywords,
        "baseline_geography_keywords": summary.baseline_geography_keywords,
        "baseline_risk_keywords": summary.baseline_risk_keywords,
        "baseline_what_moves_stock": summary.baseline_what_moves_stock,
        "baseline_key_risk_reward_drivers": summary.baseline_key_risk_reward_drivers,
        "baseline_sector_sensitivity": summary.baseline_sector_sensitivity,
        "baseline_investment_profile": summary.baseline_investment_profile,
    }

def _rolling_snapshot_from_summary(summary):
    return {
        "rolling_generated_at": summary.rolling_generated_at.isoformat() if summary.rolling_generated_at else None,
        "rolling_cutoff_date": _iso_date(summary.rolling_cutoff_date),
        "rolling_thesis_summary": summary.rolling_thesis_summary,
        "rolling_thesis_state": summary.rolling_thesis_state,
        "rolling_what_changed": summary.rolling_what_changed,
        "rolling_new_catalysts": summary.rolling_new_catalysts,
        "rolling_new_risks": summary.rolling_new_risks,
        "rolling_most_relevant_evidence": summary.rolling_most_relevant_evidence,
        "latest_material_company_events": summary.latest_material_company_events,
        "latest_material_macro_events": summary.latest_material_macro_events,
        "latest_causal_analysis": summary.latest_causal_analysis,
    }

def _create_version_row(
    *,
    summary,
    version_kind,
    cutoff_start_date,
    cutoff_end_date,
    evidence_snapshot,
    parsed_payload,
    raw_llm_response,
    model_name,
    latency_ms,
):
    CompanyAnalysisSummaryVersion.objects.create(
        summary=summary,
        version_number=summary.summary_version,
        version_kind=version_kind,
        cutoff_start_date=cutoff_start_date,
        cutoff_end_date=cutoff_end_date,
        baseline_snapshot=_baseline_snapshot_from_summary(summary),
        rolling_snapshot=_rolling_snapshot_from_summary(summary),
        evidence_snapshot=evidence_snapshot,
        raw_llm_response=raw_llm_response or "",
        parsed_payload=parsed_payload or {},
        model_name=model_name or "",
        latency_ms=latency_ms,
    )

"""Serialization helpers for company-analysis summaries."""

from .normalization import _iso_date

def serialize_company_analysis_summary(summary):
    """Serialize a compact company-analysis memory payload for prediction context."""
    return {
        "ticker": summary.company.ticker,
        "summary_version": summary.summary_version,
        "baseline": {
            "generated_at": summary.baseline_generated_at.isoformat() if summary.baseline_generated_at else None,
            "cutoff_date": _iso_date(summary.baseline_cutoff_date),
            "company_overview": summary.baseline_company_overview,
            "business_model": summary.baseline_business_model,
            "business_keywords": summary.baseline_business_keywords,
            "geography_keywords": summary.baseline_geography_keywords,
            "risk_keywords": summary.baseline_risk_keywords,
            "what_usually_moves_the_stock": summary.baseline_what_moves_stock,
            "key_risk_reward_drivers": summary.baseline_key_risk_reward_drivers,
            "sector_sensitivity": summary.baseline_sector_sensitivity,
            "investment_profile": summary.baseline_investment_profile,
        },
        "rolling": {
            "generated_at": summary.rolling_generated_at.isoformat() if summary.rolling_generated_at else None,
            "cutoff_date": _iso_date(summary.rolling_cutoff_date),
            "thesis_summary": summary.rolling_thesis_summary,
            "thesis_state": summary.rolling_thesis_state,
            "what_changed": summary.rolling_what_changed,
            "new_catalysts": summary.rolling_new_catalysts,
            "new_risks": summary.rolling_new_risks,
            "most_relevant_evidence": summary.rolling_most_relevant_evidence,
            "latest_material_company_events": summary.latest_material_company_events,
            "latest_material_macro_events": summary.latest_material_macro_events,
            "latest_causal_analysis": summary.latest_causal_analysis,
        },
        "source_window": {
            "start": _iso_date(summary.source_window_start),
            "end": _iso_date(summary.source_window_end),
        },
        "model_name": summary.model_name,
        "updated_at": summary.updated_at.isoformat() if summary.updated_at else None,
    }


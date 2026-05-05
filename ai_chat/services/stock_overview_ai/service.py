"""Public company-analysis service functions."""

import logging

from django.db import transaction
from django.utils import timezone

from ai_chat.models import CompanyAnalysisSummary, CompanyAnalysisSummaryVersion
from ai_chat.services.ai_common.openai_client import OpenAIChatError

from . import llm as llm_module
from .constants import INCREMENTAL_ANALYSIS_SCHEMA, INITIAL_ANALYSIS_SCHEMA
from .context import get_company_analysis_context
from .normalization import (
    _normalize_causal_rows,
    _normalize_incremental_payload,
    _normalize_initial_payload,
    _parse_date,
    _sha256,
)
from .store import _create_version_row
from .prompts import _build_incremental_analysis_prompt, _build_initial_analysis_prompt, _system_prompt
from .store import serialize_company_analysis_summary

logger = logging.getLogger(__name__)

def build_initial_company_analysis(
    company,
    target_currency,
    *,
    model_name="",
    force_rebuild=False,
    refresh_company_intelligence=True,
    allow_profile_network=True,
):
    """Create or rebuild baseline memo + rolling thesis for a company analysis summary."""
    summary = CompanyAnalysisSummary.objects.filter(company=company).first()
    context = get_company_analysis_context(
        company,
        target_currency,
        since_date=None,
        refresh_company_intelligence=refresh_company_intelligence,
        allow_profile_network=allow_profile_network,
    )

    try:
        llm_result = llm_module._run_structured_llm(
            system_prompt=_system_prompt(),
            user_prompt=_build_initial_analysis_prompt(context),
            schema_name="company_analysis_initial",
            schema=INITIAL_ANALYSIS_SCHEMA,
        )
    except Exception as exc:
        message = f"Company analysis failed for {company.ticker}: {exc}"
        logger.warning(message)
        raise OpenAIChatError(message) from exc

    normalized = _normalize_initial_payload(llm_result["parsed_payload"], context)
    raw_response = llm_result["raw_response"]
    parsed_payload = llm_result["parsed_payload"]
    model_name = llm_result["model"]
    latency_ms = llm_result["latency_ms"]

    now = timezone.now()
    version_kind = (
        CompanyAnalysisSummaryVersion.KIND_FULL_REBUILD
        if summary and force_rebuild
        else CompanyAnalysisSummaryVersion.KIND_INITIAL_BASELINE
    )
    with transaction.atomic():
        if summary is None:
            summary = CompanyAnalysisSummary.objects.create(company=company)

        summary.baseline_generated_at = now
        summary.baseline_cutoff_date = normalized["baseline_cutoff_date"]
        summary.baseline_company_overview = normalized["baseline_company_overview"]
        summary.baseline_business_model = normalized["baseline_business_model"]
        summary.baseline_business_keywords = normalized["baseline_business_keywords"]
        summary.baseline_geography_keywords = normalized["baseline_geography_keywords"]
        summary.baseline_risk_keywords = normalized["baseline_risk_keywords"]
        summary.baseline_what_moves_stock = normalized["baseline_what_moves_stock"]
        summary.baseline_key_risk_reward_drivers = normalized["baseline_key_risk_reward_drivers"]
        summary.baseline_sector_sensitivity = normalized["baseline_sector_sensitivity"]
        summary.baseline_investment_profile = normalized["baseline_investment_profile"]
        summary.rolling_generated_at = now
        summary.rolling_cutoff_date = normalized["rolling_cutoff_date"]
        summary.rolling_thesis_summary = normalized["rolling_thesis_summary"]
        summary.rolling_thesis_state = normalized["rolling_thesis_state"]
        summary.rolling_what_changed = normalized["rolling_what_changed"]
        summary.rolling_new_catalysts = normalized["rolling_new_catalysts"]
        summary.rolling_new_risks = normalized["rolling_new_risks"]
        summary.rolling_most_relevant_evidence = normalized["rolling_most_relevant_evidence"]
        summary.latest_material_company_events = normalized["latest_material_company_events"]
        summary.latest_material_macro_events = normalized["latest_material_macro_events"]
        summary.latest_causal_analysis = normalized["latest_causal_analysis"]
        summary.source_window_start = _parse_date((context.get("source_window") or {}).get("start"))
        summary.source_window_end = _parse_date((context.get("source_window") or {}).get("end"))
        summary.model_name = model_name or ""
        summary.last_raw_response_hash = _sha256(raw_response)
        summary.summary_version = (summary.summary_version or 0) + 1
        summary.save()

        _create_version_row(
            summary=summary,
            version_kind=version_kind,
            cutoff_start_date=summary.source_window_start,
            cutoff_end_date=summary.rolling_cutoff_date or summary.source_window_end,
            evidence_snapshot=context,
            parsed_payload=parsed_payload,
            raw_llm_response=raw_response,
            model_name=model_name,
            latency_ms=latency_ms,
        )

    return summary

def update_company_analysis_since_cutoff(company, target_currency):
    """Incrementally refresh rolling thesis using only evidence after saved cutoff date."""
    summary = CompanyAnalysisSummary.objects.filter(company=company).first()
    if summary is None:
        return build_initial_company_analysis(company, target_currency)

    previous_cutoff = summary.rolling_cutoff_date or summary.baseline_cutoff_date
    context = get_company_analysis_context(company, target_currency, since_date=previous_cutoff)
    if not context.get("has_new_evidence"):
        return summary

    try:
        llm_result = llm_module._run_structured_llm(
            system_prompt=_system_prompt(),
            user_prompt=_build_incremental_analysis_prompt(
                serialize_company_analysis_summary(summary),
                context,
            ),
            schema_name="company_analysis_incremental",
            schema=INCREMENTAL_ANALYSIS_SCHEMA,
        )
        parsed_payload = llm_result["parsed_payload"]
        raw_response = llm_result["raw_response"]
        model_name = llm_result["model"]
        latency_ms = llm_result["latency_ms"]
    except Exception as exc:
        message = f"Company analysis failed for {company.ticker}: {exc}"
        logger.warning(message)
        raise OpenAIChatError(message) from exc

    normalized = _normalize_incremental_payload(parsed_payload, summary, context)

    merged_company_events = (context.get("company_events") or [])[:8]
    merged_macro_events = (context.get("macro_events") or [])[:6]
    merged_causal = (summary.latest_causal_analysis or []) + normalized["causal_analysis_additions"]
    merged_causal = _normalize_causal_rows(merged_causal, max_items=10)

    with transaction.atomic():
        summary.rolling_generated_at = timezone.now()
        summary.rolling_cutoff_date = normalized["rolling_cutoff_date"] or summary.rolling_cutoff_date
        summary.rolling_thesis_summary = normalized["rolling_thesis_summary"] or summary.rolling_thesis_summary
        summary.rolling_thesis_state = normalized["rolling_thesis_state"] or summary.rolling_thesis_state
        summary.rolling_what_changed = normalized["rolling_what_changed"] or summary.rolling_what_changed
        summary.rolling_new_catalysts = normalized["rolling_new_catalysts"] or summary.rolling_new_catalysts
        summary.rolling_new_risks = normalized["rolling_new_risks"] or summary.rolling_new_risks
        summary.rolling_most_relevant_evidence = (
            normalized["rolling_most_relevant_evidence"] or summary.rolling_most_relevant_evidence
        )
        summary.latest_material_company_events = merged_company_events
        summary.latest_material_macro_events = merged_macro_events
        summary.latest_causal_analysis = merged_causal
        summary.source_window_start = _parse_date((context.get("source_window") or {}).get("start")) or summary.source_window_start
        summary.source_window_end = _parse_date((context.get("source_window") or {}).get("end")) or summary.source_window_end
        summary.model_name = model_name or summary.model_name
        summary.last_raw_response_hash = _sha256(raw_response) or summary.last_raw_response_hash
        summary.summary_version = (summary.summary_version or 0) + 1
        summary.save()

        _create_version_row(
            summary=summary,
            version_kind=CompanyAnalysisSummaryVersion.KIND_INCREMENTAL_UPDATE,
            cutoff_start_date=normalized["previous_cutoff_date"] or previous_cutoff,
            cutoff_end_date=summary.rolling_cutoff_date or summary.source_window_end,
            evidence_snapshot=context,
            parsed_payload=parsed_payload,
            raw_llm_response=raw_response,
            model_name=model_name,
            latency_ms=latency_ms,
        )

    return summary

def get_company_analysis_summary_for_prediction(company, target_currency):
    """Return a summary suitable for hot-path prediction without per-click LLM refresh work."""
    summary = CompanyAnalysisSummary.objects.filter(company=company).first()
    if summary is not None:
        return summary
    raise OpenAIChatError(f"Company analysis failed for {company.ticker}: no stored company overview exists.")

def ensure_company_analysis_summary(company, target_currency, force_rebuild=False):
    """Return up-to-date company analysis summary, creating/rebuilding only when needed."""
    summary = CompanyAnalysisSummary.objects.filter(company=company).first()
    if summary is None:
        return build_initial_company_analysis(company, target_currency)
    if force_rebuild:
        return build_initial_company_analysis(company, target_currency, force_rebuild=True)
    return update_company_analysis_since_cutoff(company, target_currency)


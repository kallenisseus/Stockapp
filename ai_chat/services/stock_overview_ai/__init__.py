"""Stock Overview AI public API.

This AI builds reusable stock memory:
- static baseline overview
- rolling thesis updates
- latest company/macro/causal evidence snapshots
"""

from news.company_intelligence import fetch_company_intelligence  # re-export for patch compatibility

from . import context, llm as llm_module, service as service_module
from .constants import INITIAL_ANALYSIS_SCHEMA, INCREMENTAL_ANALYSIS_SCHEMA
from .llm import _response_format
from .store import serialize_company_analysis_summary

_REAL_RUN_STRUCTURED_LLM = llm_module._run_structured_llm


def _run_structured_llm(*, system_prompt, user_prompt, schema_name, schema):
    """Execute the structured LLM call used by stock-overview generation."""
    return _REAL_RUN_STRUCTURED_LLM(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        schema_name=schema_name,
        schema=schema,
    )


def _sync_overrides():
    """Keep package-level patch points aligned for tests and management calls."""
    context.fetch_company_intelligence = fetch_company_intelligence
    llm_module._run_structured_llm = _run_structured_llm


def build_initial_company_analysis(*args, **kwargs):
    """Create/rebuild stock overview memory for a company."""
    _sync_overrides()
    return service_module.build_initial_company_analysis(*args, **kwargs)


def get_company_analysis_context(*args, **kwargs):
    """Build stock-overview evidence context."""
    _sync_overrides()
    return context.get_company_analysis_context(*args, **kwargs)


def update_company_analysis_since_cutoff(*args, **kwargs):
    """Refresh rolling stock overview memory from new evidence."""
    _sync_overrides()
    return service_module.update_company_analysis_since_cutoff(*args, **kwargs)


def get_company_analysis_summary_for_prediction(*args, **kwargs):
    """Return stored stock overview memory for prediction."""
    _sync_overrides()
    return service_module.get_company_analysis_summary_for_prediction(*args, **kwargs)


def ensure_company_analysis_summary(*args, **kwargs):
    """Ensure stock overview memory exists and is updated."""
    _sync_overrides()
    return service_module.ensure_company_analysis_summary(*args, **kwargs)


__all__ = [
    "_response_format",
    "_run_structured_llm",
    "INITIAL_ANALYSIS_SCHEMA",
    "INCREMENTAL_ANALYSIS_SCHEMA",
    "build_initial_company_analysis",
    "ensure_company_analysis_summary",
    "fetch_company_intelligence",
    "get_company_analysis_context",
    "get_company_analysis_summary_for_prediction",
    "serialize_company_analysis_summary",
    "update_company_analysis_since_cutoff",
]


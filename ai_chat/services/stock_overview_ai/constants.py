"""Constants and JSON schemas for company-analysis memory."""

from datetime import timedelta

from ai_chat.models import CompanyAnalysisSummary

INITIAL_COMPANY_NEWS_LIMIT = 5
INITIAL_REPORTS_LIMIT = 2
INITIAL_INSIDER_CLUSTER_LIMIT = 2
INITIAL_MACRO_LIMIT = 3
INITIAL_CAUSAL_WINDOW_LIMIT = 5

INCREMENTAL_COMPANY_NEWS_LIMIT = 3
INCREMENTAL_REPORTS_LIMIT = 2
INCREMENTAL_INSIDER_CLUSTER_LIMIT = 2
INCREMENTAL_MACRO_LIMIT = 2
INCREMENTAL_CAUSAL_WINDOW_LIMIT = 3

MAX_CANDIDATE_INSIDER_ROWS = 24
MAX_CANDIDATE_GLOBAL_ROWS = 40
INSIDER_CLUSTER_WINDOW_DAYS = 7

THESIS_STATES = {
    CompanyAnalysisSummary.THESIS_STRENGTHENING,
    CompanyAnalysisSummary.THESIS_STABLE,
    CompanyAnalysisSummary.THESIS_WEAKENING,
    CompanyAnalysisSummary.THESIS_MIXED,
    CompanyAnalysisSummary.THESIS_UNCERTAIN,
}
EVENT_DIRECTIONS = {"positive", "negative", "mixed", "neutral", "uncertain"}
HORIZON_RELEVANCE = {"high", "medium", "low", "uncertain"}
EVENT_TYPES = {"news", "report", "filing", "insider", "macro", "other"}
CAUSAL_CONFIDENCE = {"high", "medium", "low"}
COMPANY_INTELLIGENCE_REFRESH_TTL = timedelta(hours=6)
COMPANY_INTELLIGENCE_REFRESH_LOCK_SECONDS = 120

EVENT_ROW_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "date": {"type": "string"},
        "title": {"type": "string"},
        "type": {"type": "string"},
        "why_it_matters": {"type": "string"},
        "direction": {"type": "string"},
        "horizon_relevance_5_20d": {"type": "string"},
    },
    "required": [
        "date",
        "title",
        "type",
        "why_it_matters",
        "direction",
        "horizon_relevance_5_20d",
    ],
}

INVESTMENT_PROFILE_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "company_type": {"type": "string"},
        "size_bucket": {"type": "string"},
        "style": {"type": "string"},
        "sector_theme": {"type": "array", "items": {"type": "string"}},
        "cyclicality": {"type": "string"},
        "risk_profile": {"type": "string"},
    },
    "required": [
        "company_type",
        "size_bucket",
        "style",
        "sector_theme",
        "cyclicality",
        "risk_profile",
    ],
}

CAUSAL_WINDOW_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "window_start": {"type": "string"},
        "window_end": {"type": "string"},
        "what_happened": {"type": "string"},
        "why_it_likely_happened": {"type": "string"},
        "supporting_evidence": {"type": "array", "items": {"type": "string"}},
        "confidence": {"type": "string"},
    },
    "required": [
        "window_start",
        "window_end",
        "what_happened",
        "why_it_likely_happened",
        "supporting_evidence",
        "confidence",
    ],
}

INITIAL_ANALYSIS_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "baseline_memo": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "company_overview": {"type": "string"},
                "business_model": {"type": "string"},
                "business_keywords": {"type": "array", "items": {"type": "string"}},
                "geography_keywords": {"type": "array", "items": {"type": "string"}},
                "risk_keywords": {"type": "array", "items": {"type": "string"}},
                "what_usually_moves_the_stock": {"type": "array", "items": {"type": "string"}},
                "key_risk_reward_drivers": {"type": "array", "items": {"type": "string"}},
                "sector_sensitivity": {"type": "string"},
                "investment_profile": INVESTMENT_PROFILE_SCHEMA,
                "cutoff_date": {"type": "string"},
            },
            "required": [
                "company_overview",
                "business_model",
                "business_keywords",
                "geography_keywords",
                "risk_keywords",
                "what_usually_moves_the_stock",
                "key_risk_reward_drivers",
                "sector_sensitivity",
                "investment_profile",
                "cutoff_date",
            ],
        },
        "recent_company_events": {"type": "array", "items": EVENT_ROW_SCHEMA},
        "recent_macro_events": {"type": "array", "items": EVENT_ROW_SCHEMA},
        "causal_analysis": {"type": "array", "items": CAUSAL_WINDOW_SCHEMA},
        "rolling_thesis": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "summary": {"type": "string"},
                "state": {"type": "string"},
                "new_catalysts": {"type": "array", "items": {"type": "string"}},
                "new_risks": {"type": "array", "items": {"type": "string"}},
                "most_relevant_evidence": {"type": "array", "items": {"type": "string"}},
                "cutoff_date": {"type": "string"},
            },
            "required": [
                "summary",
                "state",
                "new_catalysts",
                "new_risks",
                "most_relevant_evidence",
                "cutoff_date",
            ],
        },
    },
    "required": [
        "baseline_memo",
        "recent_company_events",
        "recent_macro_events",
        "causal_analysis",
        "rolling_thesis",
    ],
}

INCREMENTAL_ANALYSIS_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "previous_cutoff_date": {"type": "string"},
        "new_cutoff_date": {"type": "string"},
        "rolling_thesis": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "summary": {"type": "string"},
                "state": {"type": "string"},
                "what_changed": {"type": "array", "items": {"type": "string"}},
                "new_catalysts": {"type": "array", "items": {"type": "string"}},
                "new_risks": {"type": "array", "items": {"type": "string"}},
                "most_relevant_evidence": {"type": "array", "items": EVENT_ROW_SCHEMA},
            },
            "required": [
                "summary",
                "state",
                "what_changed",
                "new_catalysts",
                "new_risks",
                "most_relevant_evidence",
            ],
        },
        "causal_analysis_additions": {"type": "array", "items": CAUSAL_WINDOW_SCHEMA},
    },
    "required": [
        "previous_cutoff_date",
        "new_cutoff_date",
        "rolling_thesis",
        "causal_analysis_additions",
    ],
}


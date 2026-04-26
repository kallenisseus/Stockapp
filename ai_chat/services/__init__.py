"""Public AI service entrypoints.

This package uses lazy attribute loading so low-level modules like
`ai_chat.services.ai_common.openai_client` can be imported without pulling the whole AI
stack into memory and triggering circular imports.
"""

__all__ = [
    "build_home_ai_answer",
    "build_home_prediction_answer",
    "build_stock_ai_answer",
    "ensure_company_analysis_summary",
    "get_company_analysis_context",
    "serialize_company_analysis_summary",
]


def __getattr__(name):
    if name in {
        "ensure_company_analysis_summary",
        "get_company_analysis_context",
        "serialize_company_analysis_summary",
    }:
        from . import stock_overview_ai

        return getattr(stock_overview_ai, name)
    if name == "build_home_ai_answer":
        from .home_ai.service import build_home_ai_answer

        return build_home_ai_answer
    if name == "build_home_prediction_answer":
        from .prediction_ai.service import build_home_prediction_answer

        return build_home_prediction_answer
    if name == "build_stock_ai_answer":
        from .stock_ai.service import build_stock_ai_answer

        return build_stock_ai_answer
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

"""Compatibility import for report summary ingestion.

Real implementation: ai_chat.services.report_summary_ai
"""

from ai_chat.services.report_summary_ai.service import build_report_summary_payload
from ai_chat.services.report_summary_ai.store import ensure_report_summaries

__all__ = ["build_report_summary_payload", "ensure_report_summaries"]

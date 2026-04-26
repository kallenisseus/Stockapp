"""Prompt and schema contract for Report Summary AI."""

REPORT_SUMMARY_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "summary": {"type": "string"},
        "reported_period": {"type": "string"},
        "revenue_growth": {"type": "string"},
        "ebit_margin": {"type": "string"},
        "guidance_change": {"type": "string"},
        "key_segment_highlights": {"type": "array", "items": {"type": "string"}},
        "risks_softness": {"type": "array", "items": {"type": "string"}},
        "capital_return_debt_cash_comments": {"type": "string"},
        "management_tone": {"type": "string"},
        "why_it_matters_5_20d": {"type": "array", "items": {"type": "string"}},
    },
    "required": [
        "summary",
        "reported_period",
        "revenue_growth",
        "ebit_margin",
        "guidance_change",
        "key_segment_highlights",
        "risks_softness",
        "capital_return_debt_cash_comments",
        "management_tone",
        "why_it_matters_5_20d",
    ],
}


def response_format(schema_name, schema):
    """Return OpenAI strict JSON-schema response format."""
    return {
        "type": "json_schema",
        "json_schema": {
            "name": schema_name,
            "schema": schema,
            "strict": True,
        },
    }


def build_report_summary_prompt(row, extracted_text):
    """Build the report-summary extraction prompt."""
    return (
        "Summarize this company filing/report into compact trading-relevant structured fields.\n"
        "Use only the provided report text.\n"
        "Keep each field concise and factual.\n"
        "For why_it_matters_5_20d, write 3-5 short bullets focused on the next 5-20 trading days.\n\n"
        f"Title: {row.title}\n"
        f"Form/source: {row.form_label or row.source or 'report'}\n"
        f"Date: {row.item_date.isoformat() if row.item_date else 'unknown'}\n\n"
        f"Report text excerpt:\n{extracted_text}"
    )


def report_summary_system_prompt():
    """System prompt for report extraction."""
    return "You are extracting report substance for a stock-analysis backend. Return strict JSON only."

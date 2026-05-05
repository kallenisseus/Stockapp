"""Prompt and schema contract for one stored company intelligence item."""

ITEM_SUMMARY_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "summary": {"type": "string"},
        "why_it_matters": {"type": "string"},
        "direction": {"type": "string"},
        "horizon_relevance_5_20d": {"type": "string"},
    },
    "required": [
        "summary",
        "why_it_matters",
        "direction",
        "horizon_relevance_5_20d",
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


def item_summary_system_prompt():
    """System prompt for compact intelligence-item extraction."""
    return "You summarize one stored company intelligence item for a stock-analysis backend. Return strict JSON only."


def build_item_summary_prompt(row):
    """Build a compact summary prompt for one stored company intelligence row."""
    report_summary = row.report_summary if isinstance(row.report_summary, dict) else {}
    report_lines = []
    if report_summary:
        report_lines = [
            f"Stored report summary: {report_summary.get('summary') or ''}",
            f"Period: {report_summary.get('period') or ''}",
            f"Revenue: {report_summary.get('revenue') or ''}",
            f"Revenue/growth: {report_summary.get('revenue_growth') or ''}",
            f"EBIT: {report_summary.get('ebit') or ''}",
            f"EBIT/margin: {report_summary.get('ebit_margin') or ''}",
            f"Guidance: {report_summary.get('guidance') or ''}",
            "Red flags: " + "; ".join(str(item) for item in (report_summary.get("red_flags") or [])[:5]),
            "Why it matters bullets: "
            + "; ".join(str(item) for item in (report_summary.get("why_it_matters_5_20d") or [])[:5]),
        ]

    return (
        "Create reusable structured fields for this stored company intelligence item.\n"
        "Use only the item metadata and stored report summary below.\n"
        "summary: one compact factual sentence.\n"
        "why_it_matters: one sentence focused on the next 5-20 trading days.\n"
        "direction: one of positive, negative, mixed, neutral, uncertain.\n"
        "horizon_relevance_5_20d: one of high, medium, low, uncertain.\n\n"
        f"Company: {row.company.name} ({row.company.ticker})\n"
        f"Category: {row.category}\n"
        f"Title: {row.title}\n"
        f"Source: {row.source or row.form_label or 'unknown'}\n"
        f"Date: {row.item_date.isoformat() if row.item_date else 'unknown'}\n"
        f"URL: {row.url}\n"
        + ("\n".join(report_lines) if report_lines else "")
    )

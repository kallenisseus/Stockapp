"""Prompt and schema contract for Report Summary AI."""

CURRENT_REPORT_SUMMARY_SCHEMA_VERSION = 2

SPECIAL_SITUATION_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "type": {"type": "string"},
        "summary": {"type": "string"},
        "why_it_matters": {"type": "string"},
        "key_terms": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "name": {"type": "string"},
                    "value": {"type": "string"},
                },
                "required": ["name", "value"],
            },
        },
        "risk_or_opportunity": {"type": "string"},
    },
    "required": ["type", "summary", "why_it_matters", "key_terms", "risk_or_opportunity"],
}

REPORT_SUMMARY_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "summary": {"type": "string"},
        "period": {"type": "string"},
        "revenue": {"type": "string"},
        "revenue_growth": {"type": "string"},
        "gross_margin": {"type": "string"},
        "ebit": {"type": "string"},
        "ebit_margin": {"type": "string"},
        "net_income": {"type": "string"},
        "eps": {"type": "string"},
        "cash": {"type": "string"},
        "debt": {"type": "string"},
        "free_cash_flow": {"type": "string"},
        "guidance": {"type": "string"},
        "capex": {"type": "string"},
        "order_backlog": {"type": "string"},
        "customer_concentration": {"type": "string"},
        "management_tone": {"type": "string"},
        "red_flags": {"type": "array", "items": {"type": "string"}},
        "why_it_matters_5_20d": {"type": "array", "items": {"type": "string"}},
        "why_it_matters_long_term": {"type": "array", "items": {"type": "string"}},
        "special_situations": {"type": "array", "items": SPECIAL_SITUATION_SCHEMA},
    },
    "required": [
        "summary",
        "period",
        "revenue",
        "revenue_growth",
        "gross_margin",
        "ebit",
        "ebit_margin",
        "net_income",
        "eps",
        "cash",
        "debt",
        "free_cash_flow",
        "guidance",
        "capex",
        "order_backlog",
        "customer_concentration",
        "management_tone",
        "red_flags",
        "why_it_matters_5_20d",
        "why_it_matters_long_term",
        "special_situations",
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
        "Extract a structured fundamental snapshot from this company report, filing, or prospectus.\n"
        "Use only the provided report text. If a field is not present, return an empty string or empty array.\n"
        "Keep values factual and compact. Preserve units/currency exactly when visible.\n"
        "special_situations is only for concrete events such as ipo, rights_issue, buyback, dividend_change, "
        "major_acquisition, major_contract, guidance_update, regulatory_event, litigation, management_change, "
        "insider_cluster, or capital_markets_day. Return [] if none applies.\n\n"
        f"Title: {row.title}\n"
        f"Form/source: {row.form_label or row.source or 'report'}\n"
        f"Date: {row.item_date.isoformat() if row.item_date else 'unknown'}\n\n"
        f"Report text excerpt:\n{extracted_text}"
    )


def report_summary_system_prompt():
    """System prompt for report extraction."""
    return "You extract report substance for a stock-analysis backend. Return strict JSON only."

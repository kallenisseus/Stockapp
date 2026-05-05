"""Prompt and schema for bull/base/bear stock scenario memory."""

CASE_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "summary": {"type": "string"},
        "drivers": {"type": "array", "items": {"type": "string"}},
        "valuation_view": {"type": "string"},
    },
    "required": ["summary", "drivers", "valuation_view"],
}

SCENARIO_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "bull_case": CASE_SCHEMA,
        "base_case": CASE_SCHEMA,
        "bear_case": CASE_SCHEMA,
        "key_variables": {"type": "array", "items": {"type": "string"}},
        "watch_triggers": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["bull_case", "base_case", "bear_case", "key_variables", "watch_triggers"],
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


def scenario_system_prompt():
    """System prompt for scenario memory generation."""
    return (
        "You generate reusable bull/base/bear stock scenario memory for a paper-portfolio product. "
        "Use only provided context, keep it concise, and return strict JSON only."
    )


def build_scenario_prompt(context):
    """Build scenario-generation prompt."""
    import json

    return (
        "Create bull/base/bear scenarios for this stock.\n"
        "The output is saved as reusable memory, so focus on durable thesis variables, not today's trade.\n"
        "Each case should explain what must go right/wrong and how valuation could be viewed.\n"
        "Use concrete evidence from reports/news/overview when available.\n\n"
        f"Context JSON:\n{json.dumps(context, ensure_ascii=False)}"
    )

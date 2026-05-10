"""Prompt and schema for bull/base/bear stock scenario memory."""

from ai_chat.services.ai_common.prompts import load_markdown_prompt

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
    return load_markdown_prompt(__file__, "prompt_text", "system.md")


def build_scenario_prompt(context):
    """Build scenario-generation prompt."""
    import json

    return (
        f"{load_markdown_prompt(__file__, 'prompt_text', 'scenario_task.md')}\n\n"
        f"Context JSON:\n{json.dumps(context, ensure_ascii=False)}"
    )

"""Prompts for company-analysis memory generation."""

import json

from ai_chat.services.ai_common.prompts import load_markdown_prompt


def _build_initial_analysis_prompt(context):
    return (
        f"{load_markdown_prompt(__file__, 'prompt_text', 'initial_analysis.md')}\n\n"
        f"Context JSON:\n{json.dumps(context, ensure_ascii=False)}"
    )


def _build_incremental_analysis_prompt(summary_payload, context):
    return (
        f"{load_markdown_prompt(__file__, 'prompt_text', 'incremental_analysis.md')}\n\n"
        f"Existing summary JSON:\n{json.dumps(summary_payload, ensure_ascii=False)}\n\n"
        f"Post-cutoff context JSON:\n{json.dumps(context, ensure_ascii=False)}"
    )


def _system_prompt():
    return load_markdown_prompt(__file__, "prompt_text", "system.md")

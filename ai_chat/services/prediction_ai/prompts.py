"""Prediction prompts loaded from editable markdown files."""

from ai_chat.services.ai_common.prompts import load_markdown_prompt


def prediction_system_prompt():
    """System prompt for portfolio prediction decisions."""
    return load_markdown_prompt(__file__, "prompt_text", "system.md")


def prediction_user_task_prompt():
    """Task prompt appended as user message for prediction calls."""
    return load_markdown_prompt(__file__, "prompt_text", "user_task.md")

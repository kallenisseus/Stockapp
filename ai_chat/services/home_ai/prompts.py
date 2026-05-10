"""Prompt text for Home page AI."""

from ai_chat.services.ai_common.prompts import load_markdown_prompt


def home_system_prompt():
    """System prompt for general homepage/watchlist chat."""
    return load_markdown_prompt(__file__, "prompt_text", "system.md")

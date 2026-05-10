"""Shared helpers for loading editable markdown prompts."""

from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=64)
def load_markdown_prompt(module_file, *relative_parts):
    """Load a markdown prompt next to the calling module."""
    prompt_path = Path(module_file).resolve().parent.joinpath(*relative_parts)
    return prompt_path.read_text(encoding="utf-8").strip()

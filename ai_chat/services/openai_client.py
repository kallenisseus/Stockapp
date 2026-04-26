"""Compatibility import for the shared OpenAI client.

Real implementation: ai_chat.services.ai_common.openai_client
"""

from ai_chat.services.ai_common.openai_client import OpenAIChatError, openai_chat_completion

__all__ = ["OpenAIChatError", "openai_chat_completion"]

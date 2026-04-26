"""Context gathering for Stock page AI."""

from stocks.services.ai_context import build_stock_ai_context


def build_stock_context(company, target_currency):
    """Gather the stock-specific context packet shown to the LLM."""
    return build_stock_ai_context(company, target_currency)


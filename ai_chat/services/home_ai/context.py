"""Context gathering for Home page AI."""

from stocks.services.ai_context import build_home_ai_context


def build_home_context(companies, target_currency):
    """Gather the homepage/watchlist context packet shown to the LLM."""
    return build_home_ai_context(companies, target_currency)


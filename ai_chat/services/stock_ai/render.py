"""Response rendering for Stock page AI."""

SIMULATION_DISCLAIMER = "This is ai generated, do your own research."
AI_UNAVAILABLE_MESSAGE = "AI is temporarily unavailable. Please try again shortly."


def build_stock_response(*, answer, context, mode, model=None):
    """Build the stock-page AI response payload."""
    return {
        "answer": answer,
        "context": context,
        "disclaimer": SIMULATION_DISCLAIMER,
        "mode": mode,
        "model": model,
    }


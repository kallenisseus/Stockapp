"""Response rendering for Home page AI."""

SIMULATION_DISCLAIMER = "This is ai generated, do your own research."
AI_UNAVAILABLE_MESSAGE = "AI is temporarily unavailable. Please try again shortly."


def build_home_response(*, answer, context, mode, model=None):
    """Build the home-page AI response payload."""
    return {
        "answer": answer,
        "context": context,
        "disclaimer": SIMULATION_DISCLAIMER,
        "mode": mode,
        "model": model,
    }


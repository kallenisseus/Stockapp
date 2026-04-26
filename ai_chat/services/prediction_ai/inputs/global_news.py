"""Prediction input: relevant macro/global news."""

from .company_news import top_company_events

MAX_GLOBAL_EVENTS = 2


def shape_global_news(rows):
    """Return compact global-news rows for one stock packet."""
    events = top_company_events(rows, limit=MAX_GLOBAL_EVENTS)
    return [
        {
            "date": row.get("date"),
            "headline": row.get("title"),
            "why_it_matters": row.get("why_it_matters"),
            "price_on_date": row.get("price_on_date"),
            "direction": row.get("direction"),
            "price_reaction_1d": row.get("price_reaction_1d"),
        }
        for row in events
    ]


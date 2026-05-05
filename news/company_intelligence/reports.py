"""Report and filing link collection for company intelligence."""

from .common import dedupe_items, sort_items


def report_items_from_sources(*, site_updates, sec_items):
    """Return report/filing items from company website and SEC sources."""
    return sort_items(
        dedupe_items(
            (site_updates.get("reports") or [])
            + (sec_items.get("reports") or [])
        )
    )

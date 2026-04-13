"""
Compatibility facade for stored price and metric history logic.

New code should prefer `stocks.history_store`.
"""

from stocks.history_store import (
    aggregate_weekly_price_rows,
    build_metric_history_payload,
    build_metric_history_sections,
    get_company_price_source_currency,
    get_company_metric_history,
    get_company_price_history,
    get_price_sync_marker,
    normalize_history_frame,
    persist_metric_snapshot,
    replace_company_price_history,
    roll_up_metric_history,
    serialize_price_bars,
    sync_company_metric_snapshot,
    sync_company_price_history,
)

__all__ = [
    "aggregate_weekly_price_rows",
    "build_metric_history_payload",
    "build_metric_history_sections",
    "get_company_price_source_currency",
    "get_company_metric_history",
    "get_company_price_history",
    "get_price_sync_marker",
    "normalize_history_frame",
    "persist_metric_snapshot",
    "replace_company_price_history",
    "roll_up_metric_history",
    "serialize_price_bars",
    "sync_company_metric_snapshot",
    "sync_company_price_history",
]

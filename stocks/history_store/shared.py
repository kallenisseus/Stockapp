from datetime import timedelta

from django.utils import timezone
import pandas as pd

from .constants import (
    METRIC_HISTORY_YEARS,
    PRICE_DAILY_LOOKBACK_DAYS,
    PRICE_HISTORY_YEARS,
)


def today():
    return timezone.localdate()


def coerce_date(value):
    if hasattr(value, "date"):
        return value.date()
    if hasattr(value, "isoformat") and not isinstance(value, str):
        return value
    return pd.Timestamp(value).date()


def coerce_float(value):
    if value is None or pd.isna(value):
        return None
    return float(value)


def coerce_int(value):
    if value is None or pd.isna(value):
        return None
    return int(value)


def price_boundaries(reference_date=None):
    reference_date = reference_date or today()
    oldest_allowed = reference_date - timedelta(days=PRICE_HISTORY_YEARS * 366)
    daily_cutoff = reference_date - timedelta(days=PRICE_DAILY_LOOKBACK_DAYS)
    daily_storage_start = daily_cutoff - timedelta(days=daily_cutoff.weekday())
    return {
        "reference_date": reference_date,
        "oldest_allowed": oldest_allowed,
        "daily_cutoff": daily_cutoff,
        "daily_storage_start": daily_storage_start,
    }


def metric_oldest_allowed(reference_date=None):
    reference_date = reference_date or today()
    return reference_date - timedelta(days=METRIC_HISTORY_YEARS * 366)

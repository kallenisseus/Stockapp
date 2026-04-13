import math

import pandas as pd

TARGET_TICK_COUNT = 7


def parse_stockholm_dates(dataset):
    if not dataset:
        return pd.Series(dtype="datetime64[ns, Europe/Stockholm]")

    parsed = pd.to_datetime(
        [point["date"] for point in dataset],
        errors="coerce",
        utc=True,
    )
    return pd.Series(parsed).dt.tz_convert("Europe/Stockholm")


def select_evenly_spaced_ticks(ticks, target_count=TARGET_TICK_COUNT, require_target_count=False):
    if len(ticks) <= target_count:
        return ticks

    if require_target_count:
        last_index = len(ticks) - 1
        selected_positions = []
        seen_positions = set()

        for step in range(target_count):
            position = round((step * last_index) / (target_count - 1))
            if position in seen_positions:
                continue
            seen_positions.add(position)
            selected_positions.append(position)

        return [ticks[position] for position in selected_positions]

    interval = max(1, math.ceil(len(ticks) / target_count))
    return ticks[::interval]


def build_period_anchors(valid_dates, period):
    first_value = valid_dates[0]
    last_value = valid_dates[-1]
    timezone = first_value.tz

    if period == "1d":
        if (
            first_value.minute == 0 and
            first_value.second == 0 and
            first_value.microsecond == 0
        ):
            start = first_value.floor("h")
        else:
            start = first_value.ceil("h")
        end = last_value.floor("h")
        if start > end:
            anchors = [start]
        else:
            anchors = list(pd.date_range(start=start, end=end, freq="h", tz=timezone))
        return select_evenly_spaced_ticks(anchors, require_target_count=True)
    if period in {"1w", "1mo"}:
        anchors = list(valid_dates.normalize().unique().sort_values())
    elif period == "1y":
        anchors = list(
            pd.date_range(
                start=first_value.normalize(),
                end=last_value.normalize(),
                freq="MS",
                tz=timezone,
            )
        )
    elif period == "5y":
        anchors = list(
            pd.date_range(
                start=first_value.normalize(),
                end=last_value.normalize(),
                freq="YS",
                tz=timezone,
            )
        )
    else:
        anchors = [value.normalize() for value in valid_dates]

    if not anchors:
        anchors = [first_value.normalize()]

    return select_evenly_spaced_ticks(anchors)


def format_tick_anchor(anchor, period):
    if period == "1d":
        return anchor.strftime("%H:%M")
    if period in {"1w", "1mo"}:
        return anchor.strftime("%d %b")
    if period == "1y":
        return anchor.strftime("%b")
    if period == "5y":
        return anchor.strftime("%Y")
    return anchor.strftime("%Y-%m-%d")


def build_tick_positions(dataset, period):
    dates = parse_stockholm_dates(dataset)
    if dates.empty:
        return []

    valid_points = [
        (int(index), value)
        for index, value in dates.items()
        if not pd.isna(value)
    ]
    if not valid_points:
        return []

    valid_dates = pd.DatetimeIndex([value for _, value in valid_points])
    anchors = build_period_anchors(valid_dates, period)

    tick_positions = []
    seen_indices = set()

    for anchor in anchors:
        position = valid_dates.searchsorted(anchor, side="left")
        if position >= len(valid_points):
            continue

        data_index = valid_points[position][0]
        if data_index in seen_indices:
            continue

        seen_indices.add(data_index)
        tick_positions.append(
            {
                "index": data_index,
                "label": format_tick_anchor(anchor, period),
            }
        )

    return tick_positions

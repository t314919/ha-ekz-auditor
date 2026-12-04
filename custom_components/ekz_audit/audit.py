"""Pure comparison logic for EKZ consumption and Recorder observations."""

from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from math import fsum, isfinite
from zoneinfo import ZoneInfo

ZURICH = ZoneInfo("Europe/Zurich")
QUARTER = timedelta(minutes=15)
HOUR = timedelta(hours=1)
TOLERANCE = 0.05  # kWh, absolute
HOURLY_TOLERANCE = 0.01  # kWh, absolute


def slots(day: date, step: timedelta) -> list[datetime]:
    start = datetime.combine(day, time.min, ZURICH).astimezone(UTC)
    end = datetime.combine(day + timedelta(days=1), time.min, ZURICH).astimezone(UTC)
    return [start + step * index for index in range((end - start) // step)]


def energy(value: object) -> bool:
    return type(value) in (float, int) and isfinite(value) and value >= 0


def _series_values(series, expected: set[datetime]) -> dict[datetime, float]:
    observations = defaultdict(list)
    for value in series.values:
        stamp = datetime.strptime(value.timestamp, "%Y%m%d%H%M%S").replace(tzinfo=UTC)
        if stamp in expected:
            observations[stamp].append(value)
    return {
        stamp: readings[0].value
        for stamp, readings in observations.items()
        if len(readings) == 1 and readings[0].status == "VALID" and energy(readings[0].value)
    }


def readings(data, expected: list[datetime], level: str) -> dict[datetime, float]:
    """Use the explicit total, or sum aligned tariff components with coverage."""
    if data.level != level:
        return {}
    grid = set(expected)
    if data.series_total is not None:
        return _series_values(data.series_total, grid)

    series = [item for item in (data.series_ht, data.series_nt) if item is not None]
    if len(series) != 2:
        return {}
    left, right = (_series_values(item, grid) for item in series)
    left_inactive, right_inactive = (
        {stamp for stamp in grid if stamp.strftime("%Y%m%d%H%M%S") in item.inactive_timestamps}
        for item in series
    )
    return {
        stamp: left.get(stamp, 0) + right.get(stamp, 0)
        for stamp in (left.keys() | right.keys())
        if (stamp in left or stamp in left_inactive) and (stamp in right or stamp in right_inactive)
    }


def _iso_time(value: str) -> datetime:
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() is None:
        raise ValueError("Recorder timestamp requires an offset")
    return stamp.astimezone(UTC)


def recorder_hours(rows: list[dict], expected: list[datetime]) -> dict[datetime, float]:
    """Derive changes using consecutive, unambiguous cumulative hourly rows."""
    values = defaultdict(list)
    for row in rows:
        try:
            start, end = _iso_time(row["start"]), _iso_time(row["end"])
            values[start].append(row.get("sum") if end - start == HOUR else None)
        except TypeError, ValueError, KeyError:
            continue
    changes = {}
    for stamp in expected:
        previous, current = values[stamp - HOUR], values[stamp]
        if len(previous) == len(current) == 1 and energy(previous[0]) and energy(current[0]):
            change = current[0] - previous[0]
            if energy(change):
                changes[stamp] = change
    return changes


def compare(day, daily, quarter, rows=None) -> dict:
    quarter_grid = slots(day, QUARTER)
    hours = slots(day, HOUR)
    meter = readings(daily, quarter_grid[:1], "DAY").get(quarter_grid[0])
    profile = readings(quarter, quarter_grid, "QUARTER_HOUR")
    missing = len(quarter_grid) - len(profile)
    profile_total = fsum(profile.values()) if not missing else None
    difference = meter - profile_total if meter is not None and profile_total is not None else None
    status = "incomplete"
    if difference is not None:
        status = "match" if abs(difference) <= TOLERANCE else "mismatch"

    stats = "not_configured"
    recorded_total = recorded_difference = mismatched_hours = None
    if rows is not None:
        recorded = recorder_hours(rows, hours)
        stats = "incomplete"
        if len(recorded) == len(hours):
            recorded_total = fsum(recorded.values())
            if profile_total is not None:
                recorded_difference = recorded_total - profile_total
                mismatched_hours = sum(
                    abs(recorded[hour] - fsum(profile[hour + i * QUARTER] for i in range(4)))
                    > HOURLY_TOLERANCE
                    for hour in hours
                )
                stats = (
                    "mismatch"
                    if mismatched_hours or abs(recorded_difference) > TOLERANCE
                    else "match"
                )
            elif meter is not None:
                # Upstream can import a daily fallback. This checks only the total.
                recorded_difference = recorded_total - meter
                stats = (
                    "daily_total_match"
                    if abs(recorded_difference) <= TOLERANCE
                    else "daily_total_mismatch"
                )
    return {
        "audit_status": status,
        "statistics_status": stats,
        "daily_meter": meter,
        "load_profile": profile_total,
        "meter_difference": difference,
        "recorded_energy": recorded_total,
        "statistics_difference": recorded_difference,
        "mismatched_hours": mismatched_hours,
        "missing_intervals": missing,
        "expected_intervals": len(quarter_grid),
    }

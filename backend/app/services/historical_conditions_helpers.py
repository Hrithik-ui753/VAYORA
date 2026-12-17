"""Pure helpers for historical weather and cumulative conditions analysis.

These helpers keep time alignment, coverage, deduplication and heuristic trend
rules deterministic and easy to test. Missing values stay None; they are never
replaced with zero.
"""

from __future__ import annotations

import math
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from typing import Any

from app.models.air_quality import ALL_WEATHER_FIELDS, WEATHER_UNITS
from app.utils.datetime_utils import INDIA_TZ, ensure_utc, floor_hour, to_iso

WINDOW_SPECS: tuple[tuple[str, int], ...] = (
    ("24h", 1),
    ("3d", 3),
    ("7d", 7),
    ("14d", 14),
    ("30d", 30),
)

HOT_DAY_MAX_C = 35.0
HOT_NIGHT_MIN_C = 25.0
HOT_DAY_MIN_HOURS = 18
MODERATE_FORECAST_MAX_C = 30.0
TREND_STABLE_PERCENT = 10.0
TREND_STABLE_TEMP_C = 1.0
SUDDEN_CHANGE_PERCENT = 25.0
SUDDEN_CHANGE_AQI_POINTS = 20.0
SUDDEN_CHANGE_PM_PERCENT = 50.0
SUDDEN_CHANGE_PM_UGM3 = 10.0
ELEVATED_CPCB_AQI = 101.0
PERSISTENT_MIN_RUN = 3

_CARDINALS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
_LEVEL_ORDER = {"unknown": 0, "low": 1, "moderate": 2, "high": 3}


def _round(value: Any, digits: int = 2) -> float | None:
    if value is None:
        return None
    return round(float(value), digits)


def _mean(values: list[float]) -> float | None:
    if not values:
        return None
    return sum(values) / len(values)


def _cardinal(degrees: float | None) -> str | None:
    if degrees is None:
        return None
    return _CARDINALS[int(((float(degrees) % 360.0) + 22.5) // 45.0) % 8]


def _max_level(levels: list[str]) -> str:
    known = [level for level in levels if level in _LEVEL_ORDER and level != "unknown"]
    if not known:
        return "unknown"
    return max(known, key=lambda level: _LEVEL_ORDER[level])


def _slot_offset(timestamps: list[datetime]) -> tuple[int, int]:
    if not timestamps:
        return (0, 0)
    counts = Counter((ensure_utc(item).minute, ensure_utc(item).second) for item in timestamps)
    return counts.most_common(1)[0][0]


def _build_grid(
    start: datetime, end: datetime, minute: int, second: int
) -> list[datetime]:
    start_utc = ensure_utc(start)
    end_utc = ensure_utc(end)
    first = floor_hour(start_utc).replace(minute=minute, second=second, microsecond=0)
    if first < start_utc:
        first += timedelta(hours=1)
    times: list[datetime] = []
    current = first
    while current < end_utc:
        times.append(current)
        current += timedelta(hours=1)
    return times


def _bucket_start(timestamp: datetime, minute: int, second: int) -> datetime:
    value = ensure_utc(timestamp)
    bucket = floor_hour(value).replace(minute=minute, second=second, microsecond=0)
    if bucket > value:
        bucket -= timedelta(hours=1)
    return bucket


def _observation_bucket(
    observed_at: datetime, expected: list[datetime], minute: int, second: int
) -> datetime | None:
    if not expected:
        return None
    bucket = _bucket_start(observed_at, minute, second)
    if bucket < expected[0]:
        return expected[0]
    if bucket > expected[-1]:
        return expected[-1]
    return bucket


def _missing_intervals(
    expected: list[datetime], present: set[datetime]
) -> list[dict[str, Any]]:
    missing = [item for item in expected if item not in present]
    if not missing:
        return []
    intervals: list[dict[str, Any]] = []
    run_start = missing[0]
    previous = missing[0]
    for item in missing[1:]:
        if item == previous + timedelta(hours=1):
            previous = item
            continue
        intervals.append(
            {
                "start": to_iso(run_start),
                "end": to_iso(previous + timedelta(hours=1)),
                "hours": int((previous - run_start).total_seconds() // 3600) + 1,
            }
        )
        run_start = item
        previous = item
    intervals.append(
        {
            "start": to_iso(run_start),
            "end": to_iso(previous + timedelta(hours=1)),
            "hours": int((previous - run_start).total_seconds() // 3600) + 1,
        }
    )
    return intervals


def _coverage(
    expected: list[datetime], present: set[datetime]
) -> tuple[int, int, float | None]:
    expected_count = len(expected)
    covered = sum(1 for item in expected if item in present)
    ratio = round(covered / expected_count, 4) if expected_count else None
    return expected_count, covered, ratio


def _collect_all(fetch_page, *, max_pages: int = 1000) -> tuple[list[Any], bool]:
    items: list[Any] = []
    cursor = None
    pages = 0
    seen: set[str] = set()
    truncated = False
    while True:
        page = fetch_page(cursor)
        items.extend(page.items)
        pages += 1
        next_cursor = page.next_cursor
        if next_cursor is None:
            break
        if next_cursor in seen:
            truncated = True
            break
        if pages >= max_pages:
            truncated = True
            break
        seen.add(next_cursor)
        cursor = next_cursor
    return items, truncated


def _dedupe_snapshots(
    snapshots: list[Any], minute: int, second: int
) -> tuple[dict[datetime, Any], dict[str, int]]:
    by_bucket: dict[datetime, Any] = {}
    excluded = 0
    duplicates = 0
    for snapshot in snapshots:
        bucket = _bucket_start(snapshot.forecast_at, minute, second)
        if snapshot.forecast_run_at > snapshot.forecast_at:
            excluded += 1
            continue
        existing = by_bucket.get(bucket)
        if existing is None:
            by_bucket[bucket] = snapshot
        else:
            duplicates += 1
            if snapshot.forecast_run_at > existing.forecast_run_at:
                by_bucket[bucket] = snapshot
    return by_bucket, {
        "raw_snapshot_count": len(snapshots),
        "deduped_target_hours": len(by_bucket),
        "excluded_runs_after_target": excluded,
        "duplicate_target_hour_runs": duplicates,
    }


def _trend_direction(
    earlier: float | None,
    recent: float | None,
    *,
    stable_percent: float = TREND_STABLE_PERCENT,
    stable_absolute: float | None = None,
    higher_is_worse: bool = True,
) -> tuple[str, float | None, float | None]:
    if earlier is None or recent is None:
        return "insufficient_data", None, None
    change = recent - earlier
    percent = (change / earlier * 100.0) if earlier != 0 else None
    if stable_absolute is not None and abs(change) < stable_absolute:
        return "stable", _round(change), _round(percent) if percent is not None else None
    if percent is None:
        if abs(change) < 1e-9:
            return "stable", 0.0, 0.0
        direction = "deteriorating" if (change > 0) == higher_is_worse else "improving"
        return direction, _round(change), None
    if abs(percent) < stable_percent:
        return "stable", _round(change), _round(percent)
    if change > 0:
        direction = "deteriorating" if higher_is_worse else "improving"
    else:
        direction = "improving" if higher_is_worse else "deteriorating"
    return direction, _round(change), _round(percent)


def _temperature_trend(
    earlier: float | None, recent: float | None
) -> tuple[str, float | None, float | None]:
    if earlier is None or recent is None:
        return "insufficient_data", None, None
    change = recent - earlier
    percent = (change / earlier * 100.0) if earlier != 0 else None
    if abs(change) < TREND_STABLE_TEMP_C:
        return "stable", _round(change), _round(percent) if percent is not None else None
    return (
        "warming" if change > 0 else "cooling",
        _round(change),
        _round(percent) if percent is not None else None,
    )


def _subindex(record: Any, name: str) -> float | None:
    target = name.strip().upper().replace(" ", "")
    for key, value in (record.pollutant_subindices or {}).items():
        normalized = str(key).strip().upper().replace("_", ".").replace(" ", "")
        if normalized == target:
            return float(value)
        if target == "PM2.5" and normalized in ("PM25", "PM2.5"):
            return float(value)
    return None


def _observed_trend(
    records: list[Any],
    getter,
    *,
    label: str,
    scale: str,
    stable_absolute: float = 5.0,
) -> dict[str, Any]:
    points: list[tuple[datetime, float]] = []
    for record in sorted(records, key=lambda item: item.observed_at):
        value = getter(record)
        if value is not None:
            points.append((record.observed_at, float(value)))
    if len(points) < 2:
        return {
            "available": False,
            "direction": "insufficient_data",
            "sample_count": len(points),
            "label": label,
            "scale": scale,
            "note": "At least two observed values are needed to estimate a trend.",
        }
    mid = len(points) // 2
    earlier = [value for _, value in points[:mid]]
    recent = [value for _, value in points[mid:]]
    earlier_mean = _round(_mean(earlier))
    recent_mean = _round(_mean(recent))
    direction, change, percent = _trend_direction(
        earlier_mean,
        recent_mean,
        stable_percent=TREND_STABLE_PERCENT,
        stable_absolute=stable_absolute,
        higher_is_worse=True,
    )
    return {
        "available": True,
        "direction": direction,
        "sample_count": len(points),
        "earlier_mean": earlier_mean,
        "recent_mean": recent_mean,
        "change": change,
        "percent_change": percent,
        "first_value": _round(points[0][1]),
        "last_value": _round(points[-1][1]),
        "first_at": to_iso(points[0][0]),
        "last_at": to_iso(points[-1][0]),
        "label": label,
        "scale": scale,
        "experimental": True,
        "note": (
            "Trend direction is a transparent heuristic comparing the earlier and recent halves "
            "of the window; it is not a forecast or a health assessment."
        ),
    }


def _snapshot_trend(
    snapshots: list[Any],
    field: str,
    *,
    label: str,
    scale: str,
    stable_absolute: float = 2.0,
) -> dict[str, Any]:
    points: list[tuple[datetime, float]] = []
    for snapshot in sorted(snapshots, key=lambda item: item.forecast_at):
        value = getattr(snapshot, field, None)
        if value is not None:
            points.append((snapshot.forecast_at, float(value)))
    if len(points) < 2:
        return {
            "available": False,
            "direction": "insufficient_data",
            "sample_count": len(points),
            "label": label,
            "scale": scale,
            "note": "At least two modelled forecast values are needed to estimate a trend.",
        }
    mid = len(points) // 2
    earlier = [value for _, value in points[:mid]]
    recent = [value for _, value in points[mid:]]
    earlier_mean = _round(_mean(earlier))
    recent_mean = _round(_mean(recent))
    direction, change, percent = _trend_direction(
        earlier_mean,
        recent_mean,
        stable_percent=TREND_STABLE_PERCENT,
        stable_absolute=stable_absolute,
        higher_is_worse=True,
    )
    return {
        "available": True,
        "direction": direction,
        "sample_count": len(points),
        "earlier_mean": earlier_mean,
        "recent_mean": recent_mean,
        "change": change,
        "percent_change": percent,
        "first_value": _round(points[0][1]),
        "last_value": _round(points[-1][1]),
        "first_at": to_iso(points[0][0]),
        "last_at": to_iso(points[-1][0]),
        "label": label,
        "scale": scale,
        "experimental": True,
        "note": (
            "Trend direction is a transparent heuristic comparing the earlier and recent halves "
            "of the window using historical forecast snapshots (modelled), not observed readings."
        ),
    }


def _persistent_runs(records: list[Any], threshold: float) -> dict[str, Any]:
    ordered = sorted(records, key=lambda item: item.observed_at)
    runs: list[list[Any]] = []
    current: list[Any] = []
    for record in ordered:
        if record.cpcb_aqi >= threshold:
            current.append(record)
        elif current:
            runs.append(current)
            current = []
    if current:
        runs.append(current)
    summaries = [
        {
            "start": to_iso(run[0].observed_at),
            "end": to_iso(run[-1].observed_at),
            "count": len(run),
            "max_cpcb_aqi": max(item.cpcb_aqi for item in run),
        }
        for run in runs
    ]
    longest = max((len(run) for run in runs), default=0)
    return {
        "available": bool(ordered),
        "threshold_cpcb_aqi": threshold,
        "threshold_note": (
            "CPCB AQI category threshold: Moderate or above (101-200 on the Indian CPCB scale)."
        ),
        "run_count": len(runs),
        "longest_run_count": longest,
        "runs": summaries,
        "scale": "Indian CPCB AQI (0-500 scale)",
        "note": (
            "Persistent patterns count consecutive observed records at or above the threshold. "
            "Missing observations are not filled or interpolated."
        ),
    }


def _sudden_changes(
    points: list[tuple[datetime, float | None]],
    *,
    percent_threshold: float,
    absolute_threshold: float,
) -> dict[str, Any]:
    ordered = sorted((timestamp, float(value)) for timestamp, value in points if value is not None)
    events: list[dict[str, Any]] = []
    for (first_at, first_value), (second_at, second_value) in zip(ordered, ordered[1:]):
        change = second_value - first_value
        percent = (change / first_value * 100.0) if first_value != 0 else None
        if abs(change) >= absolute_threshold and (
            percent is None or abs(percent) >= percent_threshold
        ):
            events.append(
                {
                    "from_at": to_iso(first_at),
                    "to_at": to_iso(second_at),
                    "from_value": _round(first_value),
                    "to_value": _round(second_value),
                    "change": _round(change),
                    "percent_change": _round(percent) if percent is not None else None,
                }
            )
    return {
        "available": bool(ordered),
        "event_count": len(events),
        "events": events[:10],
        "truncated": len(events) > 10,
        "percent_threshold": percent_threshold,
        "absolute_threshold": absolute_threshold,
        "note": (
            "Sudden-change detection is a transparent heuristic on consecutive available values; "
            "missing values are not interpolated."
        ),
    }


def _direction_summary(directions: list[float | None]) -> dict[str, Any]:
    valid = [float(item) for item in directions if item is not None]
    if not valid:
        return {
            "available": False,
            "sample_count": 0,
            "dominant_direction_deg": None,
            "dominant_direction_cardinal": None,
            "transport_toward_deg": None,
            "transport_toward_cardinal": None,
            "direction_consistency": None,
            "note": "Wind direction is not available in the stored data; no transport direction is inferred.",
        }
    sin_sum = sum(math.sin(math.radians(item)) for item in valid)
    cos_sum = sum(math.cos(math.radians(item)) for item in valid)
    mean_deg = round(math.degrees(math.atan2(sin_sum, cos_sum)) % 360.0, 1)
    toward = round((mean_deg + 180.0) % 360.0, 1)
    consistency = round(math.hypot(sin_sum, cos_sum) / len(valid), 3)
    return {
        "available": True,
        "sample_count": len(valid),
        "dominant_direction_deg": mean_deg,
        "dominant_direction_cardinal": _cardinal(mean_deg),
        "transport_toward_deg": toward,
        "transport_toward_cardinal": _cardinal(toward),
        "direction_consistency": consistency,
        "note": (
            "Meteorological wind direction is the direction the wind comes from. Transport direction "
            "is the opposite direction. This is a modelled forecast-history summary, not an observed "
            "measurement and not proof of pollution cause."
        ),
    }


def _weather_summary(slots: list[Any], expected_count: int) -> dict[str, Any]:
    variables: dict[str, Any] = {}
    for field in ALL_WEATHER_FIELDS:
        values = [
            float(getattr(slot, field))
            for slot in slots
            if getattr(slot, field, None) is not None
        ]
        present = len(values)
        entry: dict[str, Any] = {
            "present_hours": present,
            "missing_hours": max(0, expected_count - present),
            "coverage_ratio": round(present / expected_count, 4) if expected_count else None,
            "unit": WEATHER_UNITS.get(field),
            "mean": None,
            "min": None,
            "max": None,
        }
        if field == "wind_direction_10m":
            entry["direction"] = _direction_summary(values)
        elif values:
            entry["mean"] = _round(_mean(values))
            entry["min"] = _round(min(values))
            entry["max"] = _round(max(values))
            if field == "precipitation":
                entry["total"] = _round(sum(values))
        variables[field] = entry
    hours_with_any = sum(
        1
        for slot in slots
        if any(getattr(slot, field, None) is not None for field in ALL_WEATHER_FIELDS)
    )
    return {
        "hours_expected": expected_count,
        "hours_with_any_weather": hours_with_any,
        "variables": variables,
        "precipitation_total_mm": variables["precipitation"].get("total"),
        "precipitation_complete": (
            variables["precipitation"]["present_hours"] == expected_count and expected_count > 0
        ),
        "wind_direction": variables["wind_direction_10m"]["direction"],
    }


def _rainfall_summary(
    snapshots_by_bucket: dict[datetime, Any], expected_times: list[datetime]
) -> dict[str, Any]:
    values: list[float] = []
    sources: set[str] = set()
    is_mock = False
    for timestamp in expected_times:
        snapshot = snapshots_by_bucket.get(timestamp)
        if snapshot is None:
            continue
        sources.add(snapshot.source)
        is_mock = is_mock or snapshot.is_mock
        if snapshot.precipitation is not None:
            values.append(float(snapshot.precipitation))
    expected = len(expected_times)
    present = len(values)
    if present == 0:
        return {
            "available": False,
            "accumulation_mm": None,
            "available_hours": 0,
            "expected_hours": expected,
            "missing_hours": expected,
            "complete": False,
            "coverage_ratio": 0.0 if expected else None,
            "sources": sorted(sources),
            "is_mock": is_mock,
            "warnings": [
                "No precipitation values are available in historical forecast snapshots for this "
                "window; missing hours are not treated as zero."
            ],
            "note": "Rainfall accumulation uses precipitation from historical forecast snapshots (modelled), not observed rainfall.",
        }
    complete = present == expected and expected > 0
    warnings: list[str] = []
    if not complete:
        warnings.append(
            f"{expected - present} of {expected} hour(s) have no precipitation value; accumulation "
            "sums available hours only and missing hours are not treated as zero."
        )
    return {
        "available": True,
        "accumulation_mm": _round(sum(values)),
        "available_hours": present,
        "expected_hours": expected,
        "missing_hours": max(0, expected - present),
        "complete": complete,
        "coverage_ratio": round(present / expected, 4) if expected else None,
        "sources": sorted(sources),
        "is_mock": is_mock,
        "warnings": warnings,
        "note": "Rainfall accumulation uses precipitation from historical forecast snapshots (modelled), not observed rainfall.",
    }


def _wind_cloud_summary(
    snapshots_by_bucket: dict[datetime, Any], expected_times: list[datetime]
) -> dict[str, Any]:
    wind_speeds: list[float] = []
    cloud_covers: list[float] = []
    directions: list[float] = []
    sources: set[str] = set()
    is_mock = False
    for timestamp in expected_times:
        snapshot = snapshots_by_bucket.get(timestamp)
        if snapshot is None:
            continue
        sources.add(snapshot.source)
        is_mock = is_mock or snapshot.is_mock
        if snapshot.wind_speed_10m is not None:
            wind_speeds.append(float(snapshot.wind_speed_10m))
        if snapshot.cloud_cover is not None:
            cloud_covers.append(float(snapshot.cloud_cover))
        if snapshot.wind_direction_10m is not None:
            directions.append(float(snapshot.wind_direction_10m))
    expected = len(expected_times)
    available = bool(wind_speeds or cloud_covers or directions)
    return {
        "available": available,
        "expected_hours": expected,
        "wind_speed_available_hours": len(wind_speeds),
        "wind_speed_mean_kmh": _round(_mean(wind_speeds)) if wind_speeds else None,
        "wind_speed_max_kmh": _round(max(wind_speeds)) if wind_speeds else None,
        "cloud_cover_available_hours": len(cloud_covers),
        "cloud_cover_mean_percent": _round(_mean(cloud_covers)) if cloud_covers else None,
        "cloud_cover_max_percent": _round(max(cloud_covers)) if cloud_covers else None,
        "wind_direction": _direction_summary(directions),
        "sources": sorted(sources),
        "is_mock": is_mock,
        "warnings": [] if available else [
            "No historical forecast wind or cloud values are available for this window."
        ],
        "note": "Wind and cloud history uses historical forecast snapshots (modelled regional weather), not observed measurements.",
    }


def _daily_temperature_extremes(
    points: list[tuple[datetime, float | None]],
) -> list[dict[str, Any]]:
    by_date: dict[date, list[float]] = {}
    for timestamp, temperature in points:
        if temperature is None:
            continue
        day = ensure_utc(timestamp).astimezone(INDIA_TZ).date()
        by_date.setdefault(day, []).append(float(temperature))
    result: list[dict[str, Any]] = []
    for day in sorted(by_date):
        temperatures = by_date[day]
        result.append(
            {
                "date": day.isoformat(),
                "hours_with_temperature": len(temperatures),
                "complete": len(temperatures) >= HOT_DAY_MIN_HOURS,
                "max_temperature_c": _round(max(temperatures)),
                "min_temperature_c": _round(min(temperatures)),
            }
        )
    return result


def _consecutive_streaks(days: list[dict[str, Any]], kind: str) -> dict[str, Any]:
    threshold = HOT_DAY_MAX_C if kind == "day" else HOT_NIGHT_MIN_C
    current_streak = 0
    longest = 0
    hot_count = 0
    last_complete_streak = 0
    for day in days:
        if not day["complete"]:
            # An incomplete day breaks a streak and does not bridge two complete days.
            current_streak = 0
            continue
        value = day["max_temperature_c"] if kind == "day" else day["min_temperature_c"]
        if value is not None and value >= threshold:
            current_streak += 1
            hot_count += 1
            longest = max(longest, current_streak)
            last_complete_streak = current_streak
        else:
            current_streak = 0
            last_complete_streak = 0
    return {
        "kind": kind,
        "threshold_c": threshold,
        "rule": (
            "daily maximum temperature >= threshold"
            if kind == "day"
            else "daily minimum temperature >= threshold"
        ),
        "complete_days_evaluated": sum(1 for day in days if day["complete"]),
        "incomplete_days": [day["date"] for day in days if not day["complete"]],
        "hot_count": hot_count,
        "current_streak": last_complete_streak,
        "longest_streak": longest,
        "days": days,
    }


def _previous_night_bounds(current: datetime) -> tuple[datetime, datetime]:
    local_now = ensure_utc(current).astimezone(INDIA_TZ)
    six_today = local_now.replace(hour=6, minute=0, second=0, microsecond=0)
    if local_now >= six_today:
        night_end_local = six_today
    else:
        night_end_local = six_today - timedelta(days=1)
    night_start_local = night_end_local - timedelta(hours=12)
    return night_start_local.astimezone(timezone.utc), night_end_local.astimezone(timezone.utc)

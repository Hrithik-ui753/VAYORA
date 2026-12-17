"""Tests for centralized forecast-horizon slot alignment."""

from __future__ import annotations

from datetime import timedelta

from app.services.ranking_engine import RankingEngine
from app.utils.datetime_utils import (
    INDIA_TZ,
    aligned_horizon_bounds,
    aligned_horizon_start,
    floor_hour,
    parse_open_meteo_local,
)
from tests.conftest import FIXED_NOW, make_ground, make_series


def test_aligned_start_for_utc_hour_slots():
    slots = [FIXED_NOW + timedelta(hours=offset) for offset in range(-2, 4)]
    assert aligned_horizon_start(FIXED_NOW, slots) == FIXED_NOW
    assert aligned_horizon_start(FIXED_NOW + timedelta(minutes=45), slots) == FIXED_NOW
    start, end = aligned_horizon_bounds(FIXED_NOW, slots, 24)
    assert start == FIXED_NOW
    assert end == FIXED_NOW + timedelta(hours=24)


def test_aligned_start_for_half_hour_utc_slots():
    slots = [
        FIXED_NOW - timedelta(minutes=30) + timedelta(hours=offset) for offset in range(4)
    ]
    # Current time 06:00 UTC; the latest :30 boundary at or before it is 05:30.
    assert aligned_horizon_start(FIXED_NOW, slots) == FIXED_NOW - timedelta(minutes=30)
    # After the :30 boundary, 06:30 is in the future, so 05:30 is still the start.
    assert aligned_horizon_start(
        FIXED_NOW + timedelta(minutes=10), slots
    ) == FIXED_NOW - timedelta(minutes=30)
    # At 06:30 exactly the new slot is included.
    assert aligned_horizon_start(
        FIXED_NOW + timedelta(minutes=30), slots
    ) == FIXED_NOW + timedelta(minutes=30)
    start, end = aligned_horizon_bounds(FIXED_NOW, slots, 24)
    assert start == FIXED_NOW - timedelta(minutes=30)
    assert end == FIXED_NOW + timedelta(hours=24) - timedelta(minutes=30)


def test_asia_kolkata_local_hour_timestamps_land_on_utc_half_hours():
    parsed = parse_open_meteo_local("2026-12-16T11:00", INDIA_TZ)
    assert parsed == FIXED_NOW - timedelta(minutes=30)
    assert parsed.minute == 30
    start = aligned_horizon_start(FIXED_NOW, [parsed, parsed + timedelta(hours=1)])
    assert start == FIXED_NOW - timedelta(minutes=30)


def test_day_boundaries_with_half_hour_and_hour_slots():
    midnight = FIXED_NOW.replace(day=17, hour=0, minute=10, second=0, microsecond=0)
    half_hour_slots = [
        FIXED_NOW.replace(day=16, hour=23, minute=30) + timedelta(hours=index)
        for index in range(3)
    ]
    start, end = aligned_horizon_bounds(midnight, half_hour_slots, 2)
    assert start == FIXED_NOW.replace(day=16, hour=23, minute=30)
    assert end == FIXED_NOW.replace(day=17, hour=1, minute=30)

    late = FIXED_NOW.replace(day=16, hour=23, minute=45)
    hour_slots = [FIXED_NOW.replace(day=16, hour=23) + timedelta(hours=index) for index in range(3)]
    start, end = aligned_horizon_bounds(late, hour_slots, 2)
    assert start == FIXED_NOW.replace(day=16, hour=23)
    assert end == FIXED_NOW.replace(day=17, hour=1)


def test_empty_slot_list_falls_back_to_utc_floor_hour():
    late = FIXED_NOW + timedelta(minutes=40)
    assert aligned_horizon_start(late, []) == floor_hour(late)
    start, end = aligned_horizon_bounds(late, [], 6)
    assert start == FIXED_NOW
    assert end == FIXED_NOW + timedelta(hours=6)


def test_ranking_uses_half_hour_slot_boundaries(settings):
    ground = make_ground("g1")
    # 05:30 UTC slots; the current local-hour slot starts before 06:00 UTC.
    series = make_series(
        ground,
        start=FIXED_NOW - timedelta(minutes=30),
        hours=48,
        pm2_5=lambda index: 10.0 if index == 0 else 90.0,
    )
    assert all(slot.forecast_at.minute == 30 for slot in series.slots)
    engine = RankingEngine(settings, now_fn=lambda: FIXED_NOW)
    result = engine.compare_grounds(
        [ground], {"g1": series}, {"g1": None}, now=FIXED_NOW, horizon_hours=24
    )
    score = result.grounds[0]
    assert score.available is True
    # All 24 hourly slots in the aligned horizon are used, including 05:30.
    assert any("24 of 24 hourly slots" in item for item in score.source_information)
    assert score.forecast_score is not None
    assert "PM2.5" in score.pollutants_considered


def test_air_quality_and_practice_windows_share_aligned_boundaries(settings):
    from app.container import build_container
    from app.repositories.memory_repository import InMemoryRepository

    repo = InMemoryRepository()
    container = build_container(
        settings,
        repository=repo,
        forecast_provider=None,
        observed_provider=None,
        publisher=None,
        now_fn=lambda: FIXED_NOW,
    )
    ground = make_ground("g1")
    repo.put_ground(ground)
    series = make_series(
        ground,
        start=FIXED_NOW - timedelta(minutes=30),
        hours=48,
        pm2_5=lambda index: 10.0 if 6 <= index < 9 else 90.0,
    )
    repo.put_forecast_series(series)

    air = container.intelligence_service.get_air_quality(ground, hours=24, now=FIXED_NOW)
    slots = air["forecast"]["slots"]
    assert len(slots) == 24
    first = slots[0]["forecast_at"]
    last = slots[-1]["forecast_at"]
    from app.utils.datetime_utils import parse_iso

    assert parse_iso(first) == FIXED_NOW - timedelta(minutes=30)
    assert parse_iso(last) == FIXED_NOW + timedelta(hours=23, minutes=-30)
    assert air["forecast"]["slot_count"] == 24

    windows = container.intelligence_service.practice_windows(
        ground, horizon_hours=24, window_hours=3, limit=5, now=FIXED_NOW
    )
    assert windows.available is True
    assert len(windows.hourly_ranking) == 24
    assert min(item.forecast_at for item in windows.hourly_ranking) == parse_iso(first)
    assert max(item.forecast_at for item in windows.hourly_ranking) == parse_iso(last)


def test_air_quality_empty_forecast_uses_floor_hour_without_inventing_slots(settings):
    from app.container import build_container
    from app.repositories.memory_repository import InMemoryRepository

    repo = InMemoryRepository()
    container = build_container(
        settings,
        repository=repo,
        forecast_provider=None,
        observed_provider=None,
        publisher=None,
        now_fn=lambda: FIXED_NOW,
    )
    ground = make_ground("g1")
    repo.put_ground(ground)
    empty = make_series(
        ground,
        hours=1,
        pm2_5=[None],
        pm10=[None],
        ozone=[None],
        nitrogen_dioxide=[None],
    )
    assert empty.slots == []
    repo.put_forecast_series(empty)

    air = container.intelligence_service.get_air_quality(ground, hours=24, now=FIXED_NOW)
    assert air["forecast"]["available"] is False
    assert air["forecast"]["slots"] == []

    windows = container.intelligence_service.practice_windows(ground, now=FIXED_NOW)
    assert windows.available is False
    assert windows.best_windows == []

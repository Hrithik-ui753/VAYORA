"""Tests for the practice window predictor."""

from __future__ import annotations

from datetime import timedelta

import pytest

from app.models.air_quality import ValidationStatus
from app.services.practice_window_engine import PracticeWindowEngine
from tests.conftest import FIXED_NOW, make_ground, make_series


def _engine(settings) -> PracticeWindowEngine:
    return PracticeWindowEngine(settings, now_fn=lambda: FIXED_NOW)


def test_best_window_picks_the_cleaner_contiguous_block(settings):
    ground = make_ground("g")
    # Low PM2.5 from index 6 to 8 inclusive (12:00-15:00 UTC), high elsewhere.
    series = make_series(ground, pm2_5=lambda index: 10.0 if 6 <= index < 9 else 90.0)

    result = _engine(settings).predict(ground, series, now=FIXED_NOW)

    assert result.available is True
    assert result.horizon_hours == 24
    assert result.window_hours == 3
    assert result.generated_at == FIXED_NOW
    assert len(result.best_windows) == 5
    best = result.best_windows[0]
    expected_start = FIXED_NOW + timedelta(hours=6)
    assert best.rank == 1
    assert best.start == expected_start
    assert best.end == expected_start + timedelta(hours=3)
    assert best.hourly_slot_count == 3
    assert 0.0 <= best.score <= 100.0
    assert best.score > result.best_windows[1].score
    assert result.hourly_ranking[0].forecast_at == expected_start
    assert result.hourly_ranking[0].rank == 1
    assert result.hourly_ranking[0].score == max(item.score for item in result.hourly_ranking)
    assert [window.rank for window in result.best_windows] == [1, 2, 3, 4, 5]
    assert all(window.start < window.end for window in result.best_windows)
    assert best.pollutants_considered == ["PM2.5", "PM10", "O3", "NO2"]


def test_window_explanation_is_transparent(settings):
    ground = make_ground("g")
    series = make_series(ground, pm2_5=lambda index: 10.0 if 6 <= index < 9 else 90.0)
    result = _engine(settings).predict(ground, series, now=FIXED_NOW)
    best = result.best_windows[0]

    assert "Rank 1 3-hour window" in best.explanation
    assert "scored" in best.explanation
    assert "versus the 24-hour average" in best.explanation
    assert "least favourable component" in best.explanation
    assert "most favourable" in best.explanation
    assert "not a medical safety claim" in best.explanation.lower()
    assert "data confidence" in best.explanation.lower()
    assert best.confidence.confidence_level in ("high", "medium", "low", "very_low")
    assert "not a medical safety claim" in result.explanation.lower()
    assert "do not claim that a time window is medically safe" in " ".join(result.limitations).lower()


def test_horizon_limits_hourly_ranking_and_windows(settings):
    ground = make_ground("g")
    series = make_series(ground, hours=48)
    engine = _engine(settings)

    result_24 = engine.predict(ground, series, horizon_hours=24, window_hours=3, now=FIXED_NOW)
    result_48 = engine.predict(ground, series, horizon_hours=48, window_hours=3, now=FIXED_NOW)

    assert len(result_24.hourly_ranking) == 24
    assert len(result_48.hourly_ranking) == 48
    assert all(FIXED_NOW <= item.forecast_at < FIXED_NOW + timedelta(hours=24) for item in result_24.hourly_ranking)
    assert all(FIXED_NOW <= item.forecast_at < FIXED_NOW + timedelta(hours=48) for item in result_48.hourly_ranking)
    assert max(item.forecast_at for item in result_24.hourly_ranking) == FIXED_NOW + timedelta(hours=23)
    # Latest 3-hour window in a 48-hour horizon starts at hour 45 and ends at hour 48.
    all_starts_48 = engine.predict(ground, series, horizon_hours=48, window_hours=3, limit=50, now=FIXED_NOW)
    assert max(window.start for window in all_starts_48.best_windows) == FIXED_NOW + timedelta(hours=45)
    assert max(window.end for window in all_starts_48.best_windows) == FIXED_NOW + timedelta(hours=48)
    # 22 possible 3-hour starts for 24h, 46 for 48h.
    assert result_24.hourly_ranking[0].forecast_at == FIXED_NOW


def test_missing_pollutant_marks_slot_and_window_low_confidence(settings):
    ground = make_ground("g")
    complete = make_series(ground, pm2_5=lambda index: 10.0 if 6 <= index < 9 else 90.0)
    missing = make_series(
        ground,
        pm2_5=lambda index: 10.0 if 6 <= index < 9 else 90.0,
        ozone=lambda index: None if 6 <= index < 9 else 50.0,
    )
    engine = _engine(settings)
    complete_result = engine.predict(ground, complete, now=FIXED_NOW)
    missing_result = engine.predict(ground, missing, now=FIXED_NOW)
    best = missing_result.best_windows[0]

    assert best.start == FIXED_NOW + timedelta(hours=6)
    assert "O3" not in best.pollutants_considered
    assert any("missing" in warning.lower() for warning in best.warnings)
    assert any("low-confidence" in item.lower() for item in best.confidence.limitations)
    assert best.confidence.confidence_score < complete_result.best_windows[0].confidence.confidence_score
    assert missing_result.confidence.confidence_score < complete_result.confidence.confidence_score
    flagged_slots = [slot for slot in missing_result.hourly_ranking if not slot.is_low_confidence]
    assert len(flagged_slots) == len(missing_result.hourly_ranking) - 3
    assert all("O3" in slot.pollutants_missing for slot in missing_result.hourly_ranking if slot.is_low_confidence)


def test_incomplete_final_window_is_not_returned(settings):
    ground = make_ground("g")
    series = make_series(ground, hours=2)  # only two hours in a 24-hour horizon

    result = _engine(settings).predict(ground, series, horizon_hours=24, window_hours=3, now=FIXED_NOW)

    assert result.available is False
    assert result.best_windows == []
    assert len(result.hourly_ranking) == 2
    assert result.confidence.confidence_level in ("low", "very_low")
    assert any("no complete contiguous 3-hour window" in item.lower() for item in result.limitations)


def test_no_forecast_returns_unavailable_without_invented_windows(settings):
    ground = make_ground("g")
    result = _engine(settings).predict(ground, None, horizon_hours=24, window_hours=3, now=FIXED_NOW)

    assert result.available is False
    assert result.best_windows == []
    assert result.hourly_ranking == []
    assert result.confidence.confidence_level == "unknown"
    assert result.confidence.confidence_score == 0.0
    assert any("no stored forecast" in item.lower() for item in result.limitations)
    assert "no score was invented" in result.explanation.lower()


def test_stale_forecast_is_flagged_and_reduces_confidence(settings):
    ground = make_ground("g")
    fresh = make_series(ground, fetched_at=FIXED_NOW)
    stale = make_series(ground, fetched_at=FIXED_NOW - timedelta(hours=8))
    engine = _engine(settings)

    fresh_result = engine.predict(ground, fresh, now=FIXED_NOW)
    stale_result = engine.predict(ground, stale, now=FIXED_NOW)

    assert stale_result.available is True
    assert stale_result.best_windows[0].confidence.confidence_score < fresh_result.best_windows[0].confidence.confidence_score
    assert stale_result.confidence.factors["freshness"] == 0.0
    assert any("stale" in item.lower() for item in stale_result.limitations)
    assert all(slot.validation_status == ValidationStatus.STALE.value for slot in stale_result.hourly_ranking)
    assert any("stale" in warning.lower() for warning in stale_result.best_windows[0].warnings)
    assert all(slot.is_low_confidence for slot in stale_result.hourly_ranking)


def test_mock_forecast_is_explicitly_marked(settings):
    ground = make_ground("g")
    mock = make_series(ground, is_mock=True)
    live = make_series(ground, is_mock=False)
    engine = _engine(settings)

    mock_result = engine.predict(ground, mock, now=FIXED_NOW)
    live_result = engine.predict(ground, live, now=FIXED_NOW)

    assert mock_result.available is True
    assert any("mock" in item.lower() for item in mock_result.limitations)
    assert any("mock" in warning.lower() for warning in mock_result.best_windows[0].warnings)
    assert mock_result.confidence.confidence_score < live_result.confidence.confidence_score
    assert "MOCK" in mock_result.confidence.data_source


def test_limit_and_single_hour_windows(settings):
    ground = make_ground("g")
    series = make_series(ground, hours=48)
    engine = _engine(settings)
    result = engine.predict(ground, series, horizon_hours=24, window_hours=1, limit=2, now=FIXED_NOW)
    assert len(result.best_windows) == 2
    assert [window.rank for window in result.best_windows] == [1, 2]
    assert all(window.hourly_slot_count == 1 for window in result.best_windows)
    assert all(window.end == window.start + timedelta(hours=1) for window in result.best_windows)
    assert len(result.hourly_ranking) == 24


@pytest.mark.parametrize(
    "kwargs",
    [
        {"horizon_hours": 0},
        {"horizon_hours": 49},
        {"horizon_hours": 24, "window_hours": 0},
        {"horizon_hours": 24, "window_hours": 25},
        {"horizon_hours": 24, "window_hours": 3, "limit": 0},
    ],
)
def test_invalid_window_parameters_raise(settings, kwargs):
    ground = make_ground("g")
    series = make_series(ground)
    with pytest.raises(ValueError):
        _engine(settings).predict(ground, series, now=FIXED_NOW, **kwargs)


def test_window_does_not_cross_horizon_boundary(settings):
    ground = make_ground("g")
    series = make_series(ground, hours=48)
    result = _engine(settings).predict(ground, series, horizon_hours=12, window_hours=4, limit=10, now=FIXED_NOW)
    assert result.available is True
    assert all(window.end <= FIXED_NOW + timedelta(hours=12) for window in result.best_windows)
    assert all(window.start >= FIXED_NOW for window in result.best_windows)
    assert max(window.start for window in result.best_windows) == FIXED_NOW + timedelta(hours=8)


def test_live_open_meteo_ist_hour_slots_are_aligned(settings):
    """Open-Meteo returns Asia/Kolkata hour stamps, which are at :30 UTC."""
    ground = make_ground("g")
    # Starting at 05:30 UTC produces local timestamps 11:00, 12:00, ... (IST hours).
    series = make_series(
        ground,
        start=FIXED_NOW - timedelta(minutes=30),
        hours=48,
        pm2_5=lambda index: 10.0 if 6 <= index < 9 else 90.0,
    )
    assert all(slot.forecast_at.minute == 30 for slot in series.slots)

    result = _engine(settings).predict(ground, series, horizon_hours=24, window_hours=3, now=FIXED_NOW)

    assert result.available is True
    assert len(result.hourly_ranking) == 24
    # The current local hour (11:00 IST == 05:30 UTC) is included.
    assert min(item.forecast_at for item in result.hourly_ranking) == FIXED_NOW - timedelta(minutes=30)
    assert max(item.forecast_at for item in result.hourly_ranking) == FIXED_NOW + timedelta(hours=23, minutes=-30)
    best = result.best_windows[0]
    assert best.start == FIXED_NOW - timedelta(minutes=30) + timedelta(hours=6)
    assert best.end == best.start + timedelta(hours=3)
    assert all(window.hourly_slot_count == 3 for window in result.best_windows)


def test_returned_windows_are_non_overlapping_alternatives(settings):
    ground = make_ground("g")
    series = make_series(ground, hours=24, pm2_5=lambda index: 10.0 if 6 <= index < 9 else 90.0)

    result = _engine(settings).predict(
        ground, series, horizon_hours=24, window_hours=3, limit=5, now=FIXED_NOW
    )

    assert len(result.best_windows) == 5
    assert [window.rank for window in result.best_windows] == [1, 2, 3, 4, 5]
    ordered = sorted(result.best_windows, key=lambda window: window.start)
    for first, second in zip(ordered, ordered[1:]):
        assert first.end <= second.start
    assert result.best_windows[0].start == FIXED_NOW + timedelta(hours=6)
    assert "non-overlapping" in result.explanation.lower()


def test_returned_practice_windows_are_non_overlapping(settings):
    ground = make_ground("g")
    series = make_series(ground, hours=48)
    result = _engine(settings).predict(ground, series, limit=10, now=FIXED_NOW)
    windows = result.best_windows
    for index, first in enumerate(windows):
        for second in windows[index + 1:]:
            assert not (first.start < second.end and second.start < first.end)

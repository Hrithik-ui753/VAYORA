"""Tests for the trust and confidence engine."""

from __future__ import annotations

from datetime import timedelta

import pytest

from app.models.air_quality import ValidationStatus
from app.services.confidence_engine import ConfidenceEngine, ConfidenceInputs
from app.services.data_validator import apply_staleness
from app.services.ranking_engine import RankingEngine
from tests.conftest import FIXED_NOW, make_ground, make_observed, make_series


def _score(settings, *, forecast=None, observed=None):
    ground = make_ground("g")
    result = RankingEngine(settings, now_fn=lambda: FIXED_NOW).compare_grounds(
        [ground],
        {"g": forecast},
        {"g": observed},
        now=FIXED_NOW,
    )
    return result.grounds[0]


def test_confidence_is_separate_from_score_and_adds_observed_data(settings):
    ground = make_ground("g")
    forecast = make_series(ground, **dict(pm2_5=30.0, pm10=60.0, ozone=60.0, nitrogen_dioxide=20.0))
    observed = make_observed(ground, aqi=100.0, distance_km=1.0)

    both = _score(settings, forecast=forecast, observed=observed)
    forecast_only = _score(settings, forecast=forecast, observed=None)

    assert both.confidence.confidence_score > forecast_only.confidence.confidence_score
    assert both.confidence.confidence_level == "high"
    assert forecast_only.confidence.confidence_level == "medium"
    assert both.confidence.station_distance_km == 1.0
    assert forecast_only.confidence.station_distance_km is None
    assert both.confidence.last_updated is not None
    assert "CPCB/OGD observed AQI" in both.confidence.data_source
    assert "Open-Meteo" in forecast_only.confidence.data_source


def test_mock_forecast_has_lower_confidence_than_live_forecast(settings):
    ground = make_ground("g")
    live = make_series(ground, is_mock=False)
    mock = make_series(ground, is_mock=True)
    live_score = _score(settings, forecast=live)
    mock_score = _score(settings, forecast=mock)
    assert mock_score.confidence.confidence_score < live_score.confidence.confidence_score
    assert "MOCK" in mock_score.confidence.data_source
    assert any("mock" in item.lower() for item in mock_score.confidence.limitations)


def test_stale_forecast_lowers_freshness_factor_and_confidence(settings):
    ground = make_ground("g")
    fresh = make_series(ground, fetched_at=FIXED_NOW)
    stale = make_series(ground, fetched_at=FIXED_NOW - timedelta(hours=10))
    fresh_score = _score(settings, forecast=fresh)
    stale_score = _score(settings, forecast=stale)

    assert fresh_score.confidence.factors["freshness"] == 100.0
    assert stale_score.confidence.factors["freshness"] == 0.0
    assert stale_score.confidence.confidence_score < fresh_score.confidence.confidence_score
    assert stale_score.confidence.last_updated == FIXED_NOW - timedelta(hours=10)


def test_partial_forecast_coverage_lowers_confidence(settings):
    ground = make_ground("g")
    full = make_series(ground, hours=48)
    partial = make_series(ground, hours=12)
    missing_value = make_series(ground, hours=48, ozone=[None if index % 2 == 0 else 50.0 for index in range(48)])

    full_score = _score(settings, forecast=full)
    partial_score = _score(settings, forecast=partial)
    missing_score = _score(settings, forecast=missing_value)

    assert partial_score.confidence.confidence_score < full_score.confidence.confidence_score
    assert partial_score.confidence.factors["forecast_coverage"] < 100.0
    assert missing_score.confidence.confidence_score < full_score.confidence.confidence_score
    assert missing_score.confidence.factors["missing_data"] < 100.0


def test_farther_station_reduces_confidence(settings):
    ground = make_ground("g")
    forecast = make_series(ground)
    near = _score(settings, forecast=forecast, observed=make_observed(ground, distance_km=0.5))
    medium = _score(settings, forecast=forecast, observed=make_observed(ground, distance_km=12.0))
    far = _score(settings, forecast=forecast, observed=make_observed(ground, distance_km=24.0))

    assert near.confidence.confidence_score > medium.confidence.confidence_score > far.confidence.confidence_score
    assert far.confidence.station_distance_km == 24.0
    assert far.confidence.confidence_level != "high"


def test_stale_observed_is_excluded_and_confidence_becomes_medium(settings):
    ground = make_ground("g")
    forecast = make_series(ground)
    old_observed = make_observed(ground, observed_at=FIXED_NOW - timedelta(hours=9))
    score = _score(settings, forecast=forecast, observed=old_observed)
    assert score.forecast_only is True
    assert score.confidence.station_distance_km is None
    assert score.confidence.confidence_level == "medium"
    assert any("stale" in item.lower() for item in score.confidence.limitations)


def test_missing_data_unknown_confidence(settings):
    ground = make_ground("g")
    score = _score(settings, forecast=None, observed=None)
    assert score.confidence.confidence_level == "unknown"
    assert score.confidence.confidence_score == 0.0
    assert score.confidence.data_source == "No usable data source"
    assert score.confidence.last_updated is None


def test_confidence_engine_reweights_when_proximity_is_missing(settings):
    engine = ConfidenceEngine(settings)
    base = dict(
        sources=["Open-Meteo forecast"],
        source_reliability=55.0,
        freshness_score=100.0,
        forecast_coverage=100.0,
        forecast_completeness=100.0,
        observed_used=False,
        last_updated=FIXED_NOW,
    )
    without_proximity = engine.build(ConfidenceInputs(**base, proximity_score=None))
    with_perfect_proximity = engine.build(ConfidenceInputs(**base, proximity_score=100.0))
    with_zero_proximity = engine.build(ConfidenceInputs(**base, proximity_score=0.0))

    assert with_perfect_proximity.confidence_score > without_proximity.confidence_score
    assert without_proximity.confidence_score > with_zero_proximity.confidence_score
    assert without_proximity.factors["station_proximity"] is None


def test_confidence_levels_follow_product_thresholds(settings):
    engine = ConfidenceEngine(settings)
    high = engine.build(
        ConfidenceInputs(
            sources=["test"], source_reliability=95, freshness_score=100, proximity_score=100,
            forecast_coverage=100, forecast_completeness=100, observed_used=True,
        )
    )
    low = engine.build(
        ConfidenceInputs(
            sources=["test"], source_reliability=20, freshness_score=20, proximity_score=20,
            forecast_coverage=20, forecast_completeness=30, observed_used=False,
        )
    )
    very_low = engine.build(
        ConfidenceInputs(
            sources=["test"], source_reliability=0, freshness_score=0, proximity_score=0,
            forecast_coverage=0, forecast_completeness=0, observed_used=False,
        )
    )
    assert high.confidence_level == "high"
    assert low.confidence_level in ("low", "very_low")
    assert very_low.confidence_level == "very_low"


def test_apply_staleness_boundary_minutes():
    fresh_edge = FIXED_NOW - timedelta(minutes=360)
    status, warnings = apply_staleness(ValidationStatus.VALID, fresh_edge, FIXED_NOW, 360, label="Test")
    assert status == ValidationStatus.VALID  # exactly at limit is not stale; freshness is zero
    assert warnings == []
    status, warnings = apply_staleness(
        ValidationStatus.VALID, fresh_edge - timedelta(seconds=1), FIXED_NOW, 360, label="Test"
    )
    assert status == ValidationStatus.STALE
    assert warnings

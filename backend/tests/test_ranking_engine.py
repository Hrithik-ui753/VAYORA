"""Tests for the Clear Air Intelligence Engine: ground comparison and scoring."""

from __future__ import annotations

from datetime import timedelta

import pytest

from app.models.air_quality import ValidationStatus
from tests.conftest import FIXED_NOW, make_ground, make_observed, make_series


def _compare(settings, grounds, forecasts, observed):
    from app.services.ranking_engine import RankingEngine

    engine = RankingEngine(settings, now_fn=lambda: FIXED_NOW)
    return engine.compare_grounds(grounds, forecasts, observed, now=FIXED_NOW)


def test_cleaner_ground_ranks_first(settings):
    clean = make_ground("clean", ground_name="Clean Ground")
    polluted = make_ground("polluted", ground_name="Polluted Ground")
    forecasts = {
        "clean": make_series(clean, pm2_5=10.0, pm10=20.0, ozone=30.0, nitrogen_dioxide=5.0),
        "polluted": make_series(polluted, pm2_5=110.0, pm10=220.0, ozone=180.0, nitrogen_dioxide=90.0),
    }
    observed = {"clean": make_observed(clean, aqi=50.0), "polluted": make_observed(polluted, aqi=400.0)}

    result = _compare(settings, [polluted, clean], forecasts, observed)

    assert result.ranking == ["clean", "polluted"]
    by_id = {item.ground_id: item for item in result.grounds}
    assert by_id["clean"].rank == 1
    assert by_id["polluted"].rank == 2
    assert by_id["clean"].score > by_id["polluted"].score
    assert 0.0 <= by_id["polluted"].score <= 100.0
    assert by_id["clean"].forecast_only is False
    assert by_id["clean"].observed_scale == "Indian CPCB AQI (0-500 scale)"
    assert result.forecast_only is False
    assert by_id["clean"].pollutants_considered == ["PM2.5", "PM10", "O3", "NO2"]
    assert "not a medical safety rating" in by_id["clean"].explanation.lower()
    assert "Rank 1 of 2" in by_id["clean"].explanation


def test_observed_aqi_breaks_a_forecast_tie(settings):
    first = make_ground("first", ground_name="First")
    second = make_ground("second", ground_name="Second")
    same_forecast = dict(pm2_5=30.0, pm10=60.0, ozone=60.0, nitrogen_dioxide=20.0)
    forecasts = {"first": make_series(first, **same_forecast), "second": make_series(second, **same_forecast)}
    observed = {"first": make_observed(first, aqi=300.0), "second": make_observed(second, aqi=60.0)}

    result = _compare(settings, [first, second], forecasts, observed)
    assert result.ranking == ["second", "first"]


def test_missing_observed_aqi_recalculates_and_normalizes_weights(settings):
    ground = make_ground("forecast-only")
    forecast = make_series(ground, pm2_5=30.0, pm10=60.0, ozone=60.0, nitrogen_dioxide=20.0)

    result = _compare(settings, [ground], {"forecast-only": forecast}, {"forecast-only": None})
    score = result.grounds[0]

    assert score.available is True
    assert score.forecast_only is True
    assert score.observed_aqi is None
    assert score.observed_scale is None
    assert score.observed_aqi is not None or score.component_scores["observed"] is None
    assert result.forecast_only is True
    assert score.weights_used["observed"] == 0.0
    # Observed AQI and station proximity are both unavailable, so only forecast and
    # freshness remain: forecast 0.30 / 0.45 = 0.6667; freshness 0.15 / 0.45 = 0.3333.
    assert score.weights_used["forecast"] == pytest.approx(0.6667, abs=1e-4)
    assert score.weights_used["freshness"] == pytest.approx(0.3333, abs=1e-4)
    assert score.weights_used["station_proximity"] == 0.0
    assert score.component_scores["station_proximity"] is None
    assert sum(score.weights_used.values()) == pytest.approx(1.0, abs=1e-3)
    assert "forecast-only" in score.explanation.lower()
    assert any("forecast-only" in limitation.lower() for limitation in score.limitations)
    assert "Observed" not in score.source_information[0]
    assert score.observed_aqi is None  # never fabricated


def test_no_observed_and_no_forecast_is_unranked_without_invented_score(settings):
    ground = make_ground("empty")

    result = _compare(settings, [ground], {"empty": None}, {"empty": None})
    score = result.grounds[0]

    assert score.available is False
    assert score.score is None
    assert score.rank is None
    assert result.ranking == []
    assert score.confidence.confidence_level == "unknown"
    assert score.weights_used == {key: 0.0 for key in score.weights_used}
    assert "not ranked" in score.explanation.lower()
    assert "no score was invented" in score.explanation.lower()


def test_stale_observed_reading_is_not_used_and_result_becomes_forecast_only(settings):
    ground = make_ground("stale-obs")
    forecast = make_series(ground, pm2_5=30.0, pm10=60.0, ozone=60.0, nitrogen_dioxide=20.0)
    old_observed = make_observed(ground, aqi=45.0, observed_at=FIXED_NOW - timedelta(hours=8))

    result = _compare(settings, [ground], {"stale-obs": forecast}, {"stale-obs": old_observed})
    score = result.grounds[0]

    assert score.available is True
    assert score.forecast_only is True
    assert score.observed_aqi is None
    assert score.component_scores["observed"] is None
    assert score.data_freshness["observed_status"] == "stale"
    assert any("stale" in item.lower() and "not used" in item.lower() for item in score.limitations)
    assert any("stale" in item.lower() for item in score.source_information)


def test_observed_only_ground_can_be_scored_when_forecast_is_missing(settings):
    ground = make_ground("obs-only")
    observed = make_observed(ground, aqi=80.0)

    result = _compare(settings, [ground], {"obs-only": None}, {"obs-only": observed})
    score = result.grounds[0]

    assert score.available is True
    assert score.forecast_only is False
    assert score.forecast_score is None
    assert score.component_scores["forecast"] is None
    assert score.weights_used["forecast"] == 0.0
    assert sum(score.weights_used.values()) == pytest.approx(1.0)
    assert "no usable forecast" in score.explanation.lower()


def test_closer_station_scores_higher_when_everything_else_is_equal(settings):
    near = make_ground("near")
    far = make_ground("far")
    same_forecast = dict(pm2_5=30.0, pm10=60.0, ozone=60.0, nitrogen_dioxide=20.0)
    forecasts = {"near": make_series(near, **same_forecast), "far": make_series(far, **same_forecast)}
    observed = {
        "near": make_observed(near, aqi=100.0, distance_km=0.5),
        "far": make_observed(far, aqi=100.0, distance_km=22.0),
    }

    result = _compare(settings, [far, near], forecasts, observed)
    by_id = {item.ground_id: item for item in result.grounds}
    assert result.ranking == ["near", "far"]
    assert by_id["near"].score > by_id["far"].score
    assert by_id["near"].station_distance_km == 0.5
    assert by_id["near"].component_scores["station_proximity"] > by_id["far"].component_scores["station_proximity"]


def test_stale_forecast_is_penalized_but_still_reported(settings):
    ground = make_ground("g")
    fresh = make_series(ground, fetched_at=FIXED_NOW)
    stale = make_series(ground, fetched_at=FIXED_NOW - timedelta(hours=8))

    from app.services.ranking_engine import RankingEngine

    engine = RankingEngine(settings, now_fn=lambda: FIXED_NOW)
    observed = make_observed(ground, aqi=100.0)
    fresh_score = engine.compare_grounds([ground], {"g": fresh}, {"g": observed}, now=FIXED_NOW).grounds[0]
    stale_score = engine.compare_grounds([ground], {"g": stale}, {"g": observed}, now=FIXED_NOW).grounds[0]

    assert stale_score.available is True
    assert stale_score.score < fresh_score.score
    assert fresh_score.data_freshness["forecast_status"] == "current"
    assert stale_score.data_freshness["forecast_status"] == "stale"
    # Combined freshness is weighted by the observed (0.40) and forecast (0.30) weights:
    # 0.40 * 100 (fresh observed) / 0.70 = 57.14 when the forecast is stale.
    assert fresh_score.component_scores["freshness"] == 100.0
    assert stale_score.component_scores["freshness"] == pytest.approx(57.14, abs=0.01)
    assert any("stale" in item.lower() for item in stale_score.limitations)
    assert stale_score.confidence.confidence_score < fresh_score.confidence.confidence_score


def test_forecast_outside_next_24_hours_is_not_used(settings):
    ground = make_ground("late")
    late_forecast = make_series(ground, start=FIXED_NOW + timedelta(hours=30), hours=12)
    result = _compare(settings, [ground], {"late": late_forecast}, {"late": None})
    score = result.grounds[0]
    assert score.available is False
    assert score.score is None
    assert score.forecast_score is None
    assert any("no usable hourly slots" in item.lower() for item in score.limitations)


def test_short_forecast_coverage_reduces_score_and_confidence(settings):
    ground = make_ground("short")
    full = make_series(ground, hours=48)
    short = make_series(ground, hours=12)

    from app.services.ranking_engine import RankingEngine

    engine = RankingEngine(settings, now_fn=lambda: FIXED_NOW)
    full_score = engine.compare_grounds([ground], {"short": full}, {"short": None}, now=FIXED_NOW).grounds[0]
    short_score = engine.compare_grounds([ground], {"short": short}, {"short": None}, now=FIXED_NOW).grounds[0]

    assert short_score.score <= full_score.score
    assert short_score.confidence.confidence_score < full_score.confidence.confidence_score
    assert any("covers 12 of 24" in item.lower() for item in short_score.limitations)


def test_mock_data_is_flagged_and_lowers_confidence(settings):
    ground = make_ground("mock")
    live = make_series(ground, **dict(pm2_5=30.0, pm10=60.0, ozone=60.0, nitrogen_dioxide=20.0))
    mock = make_series(
        ground,
        pm2_5=30.0,
        pm10=60.0,
        ozone=60.0,
        nitrogen_dioxide=20.0,
        is_mock=True,
    )

    from app.services.ranking_engine import RankingEngine

    engine = RankingEngine(settings, now_fn=lambda: FIXED_NOW)
    live_score = engine.compare_grounds([ground], {"mock": live}, {"mock": None}, now=FIXED_NOW).grounds[0]
    mock_score = engine.compare_grounds([ground], {"mock": mock}, {"mock": None}, now=FIXED_NOW).grounds[0]

    assert mock_score.confidence.confidence_score < live_score.confidence.confidence_score
    assert any("mock" in item.lower() for item in mock_score.limitations)
    assert any("mock" in item.lower() for item in mock_score.source_information)
    assert "mock" in mock_score.confidence.data_source.lower()


def test_invalid_observed_record_is_not_used_for_scoring(settings):
    ground = make_ground("invalid-obs")
    forecast = make_series(ground, pm2_5=30.0, pm10=60.0, ozone=60.0, nitrogen_dioxide=20.0)
    observed = make_observed(ground, aqi=40.0).model_copy(
        update={"validation_status": ValidationStatus.INVALID}
    )

    result = _compare(settings, [ground], {"invalid-obs": forecast}, {"invalid-obs": observed})
    score = result.grounds[0]

    assert score.available is True
    assert score.forecast_only is True
    assert score.observed_aqi is None
    assert score.component_scores["observed"] is None
    assert score.data_freshness["observed_status"] == "invalid"
    assert any("failed validation" in item.lower() for item in score.limitations)
    assert "forecast-only" in score.explanation.lower()


def test_ranking_is_deterministic_with_tie_break_on_name(settings):
    b = make_ground("b", ground_name="Bravo")
    a = make_ground("a", ground_name="Alpha")
    same = dict(pm2_5=30.0, pm10=60.0, ozone=60.0, nitrogen_dioxide=20.0)
    result = _compare(
        settings,
        [b, a],
        {"a": make_series(a, **same), "b": make_series(b, **same)},
        {"a": None, "b": None},
    )
    # Equal scores and equal names? Names differ, so Alpha precedes Bravo.
    assert result.ranking == ["a", "b"]
    assert result.grounds[0].score == pytest.approx(result.grounds[1].score)

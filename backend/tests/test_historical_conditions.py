"""Tests for historical weather and cumulative environmental intelligence."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.config import Settings
from app.repositories.memory_repository import InMemoryRepository
from app.services.historical_conditions_helpers import (
    _collect_all,
    _consecutive_streaks,
)
from app.services.historical_conditions_service import HistoricalConditionsService
from tests.conftest import FIXED_NOW, make_ground, make_observed, make_series

UTC = timezone.utc


def _settings() -> Settings:
    return Settings(
        _env_file=None,
        mock_mode=True,
        auto_seed_mock=False,
        storage_backend="memory",
        log_level="CRITICAL",
    )


def _service(repo: InMemoryRepository, now: datetime = FIXED_NOW) -> HistoricalConditionsService:
    return HistoricalConditionsService(
        repo, _settings(), microclimate_service=None, now_fn=lambda: now
    )


def _weather(**overrides):
    values = {
        "temperature_2m": 25.0,
        "relative_humidity_2m": 70.0,
        "dew_point_2m": 19.0,
        "wind_speed_10m": 8.0,
        "cloud_cover": 30.0,
        "precipitation": 0.0,
        "wind_direction_10m": 180.0,
    }
    values.update(overrides)
    return values


def _full_characteristics(**overrides):
    values = {
        "surface_type": "natural turf",
        "grass_type": "bermuda",
        "grass_density": "moderate",
        "ground_elevation_m": 920.0,
        "open_sky_exposure": "open",
        "building_density": "low",
        "tree_cover": "sparse",
        "shade_level": "none",
        "wind_exposure": "partially_sheltered",
        "irrigation_status": "not_irrigated",
        "last_irrigated_at": datetime(2026, 12, 15, 2, 0, tzinfo=UTC),
        "soil_type": "loam",
        "soil_drainage": "good",
    }
    values.update(overrides)
    return values


def _shifted(value, offset: int, size: int):
    if callable(value):
        return lambda index: value(offset + index)
    if isinstance(value, (list, tuple)):
        return list(value[offset : offset + size])
    return value


def _seed_history_series(
    repo: InMemoryRepository,
    ground,
    *,
    start: datetime,
    hours: int,
    fetched_at: datetime | None = None,
    weather: dict | None = None,
    pm2_5=20.0,
    pm10=40.0,
    is_mock: bool = False,
):
    """Seed a historical forecast run in <=48-hour chunks (validator max_slots is 48)."""
    run_at = fetched_at or (start - timedelta(hours=1))
    seeded = []
    offset = 0
    while offset < hours:
        chunk_hours = min(48, hours - offset)
        chunk_start = start + timedelta(hours=offset)
        chunk_weather = None
        if isinstance(weather, dict):
            chunk_weather = {
                field: _shifted(value, offset, chunk_hours)
                for field, value in weather.items()
            }
        series = make_series(
            ground,
            start=chunk_start,
            hours=chunk_hours,
            fetched_at=run_at,
            pm2_5=_shifted(pm2_5, offset, chunk_hours),
            pm10=_shifted(pm10, offset, chunk_hours),
            weather=chunk_weather,
            is_mock=is_mock,
        )
        repo.put_forecast_series(
            series, expires_at=1790000000, snapshot_expires_at=1790000000
        )
        seeded.append(series)
        offset += chunk_hours
    return seeded[0] if seeded else None


# --------------------------------------------------------------------------- coverage
def test_historical_coverage_distinguishes_observations_and_forecasts_across_windows():
    repo = InMemoryRepository(now_fn=lambda: FIXED_NOW)
    ground = make_ground("g1")
    repo.put_ground(ground)
    for offset in range(1, 7):
        observed_at = FIXED_NOW - timedelta(hours=offset)
        repo.put_observed(
            make_observed(
                ground,
                aqi=100.0 + offset,
                observed_at=observed_at,
                fetched_at=observed_at,
            )
        )
    for hours_ago in (2, 48, 120, 240, 480):
        start = FIXED_NOW - timedelta(hours=hours_ago)
        _seed_history_series(
            repo,
            ground,
            start=start,
            hours=1,
            weather=_weather(temperature_2m=20.0 + hours_ago % 5),
        )

    result = _service(repo).assess_ground(ground, now=FIXED_NOW)
    windows = result["historical_data"]["windows"]
    assert set(windows) == {"24h", "3d", "7d", "14d", "30d"}
    assert windows["24h"]["expected_hours"] == 24
    assert windows["3d"]["expected_hours"] == 72
    assert windows["7d"]["expected_hours"] == 168
    assert windows["14d"]["expected_hours"] == 336
    assert windows["30d"]["expected_hours"] == 720

    assert windows["24h"]["forecast_snapshots"]["covered_hours"] == 1
    assert windows["3d"]["forecast_snapshots"]["covered_hours"] == 2
    assert windows["7d"]["forecast_snapshots"]["covered_hours"] == 3
    assert windows["14d"]["forecast_snapshots"]["covered_hours"] == 4
    assert windows["30d"]["forecast_snapshots"]["covered_hours"] == 5

    obs = windows["24h"]["observations"]
    assert obs["record_count"] == 6
    assert obs["kind"] == "observed"
    assert obs["covered_hours"] == 6
    assert obs["oldest_observed_at"] is not None
    assert obs["latest_observed_at"] is not None
    assert obs["sources"] == ["test_cpcb_observed"]
    assert obs["source_types"] == ["observed"]
    assert obs["observed_variables"] == ["cpcb_aqi", "pollutant_subindices"]

    snapshots = windows["24h"]["forecast_snapshots"]
    assert snapshots["kind"] == "forecast_snapshot"
    assert snapshots["deduped_target_hour_count"] == 1
    assert snapshots["sources"] == ["test_open_meteo_forecast"]
    assert snapshots["source_types"] == ["modelled_forecast"]
    assert "not observed readings" in snapshots["note"].lower()
    assert sum(item["hours"] for item in snapshots["missing_intervals"]) == 23
    assert sum(item["hours"] for item in obs["missing_intervals"]) == 18

    weather = windows["24h"]["historical_forecast_weather"]
    assert weather["kind"] == "historical_forecast_weather"
    assert weather["observed_weather_available"] is False
    assert weather["hours_with_any_weather"] == 1
    assert weather["variables"]["temperature_2m"]["present_hours"] == 1
    assert weather["variables"]["precipitation"]["present_hours"] == 1
    assert weather["variables"]["wind_direction_10m"]["present_hours"] == 1
    assert sum(item["hours"] for item in weather["missing_intervals"]) == 23

    # All windows report coverage and provenance rather than inventing values.
    for label in ("24h", "3d", "7d", "14d", "30d"):
        window = windows[label]
        assert window["observations"]["coverage_ratio"] is not None
        assert window["forecast_snapshots"]["coverage_ratio"] is not None
        assert window["historical_forecast_weather"]["coverage_ratio"] is not None
    alignment = result["historical_data"]["time_alignment"]
    assert alignment["reference_time"] == "2026-12-16T06:00:00Z"
    assert alignment["slot_minute"] == 0


# --------------------------------------------------------------------------- missing data
def test_missing_data_stays_null_and_never_becomes_zero():
    repo = InMemoryRepository(now_fn=lambda: FIXED_NOW)
    ground = make_ground("empty")
    repo.put_ground(ground)
    result = _service(repo).assess_ground(ground, now=FIXED_NOW)

    for label in ("24h", "3d", "7d", "14d", "30d"):
        window = result["historical_data"]["windows"][label]
        assert window["observations"]["record_count"] == 0
        assert window["observations"]["covered_hours"] == 0
        assert window["observations"]["latest_observed_at"] is None
        assert window["forecast_snapshots"]["covered_hours"] == 0
        assert window["forecast_snapshots"]["latest_forecast_at"] is None
        assert window["historical_forecast_weather"]["hours_with_any_weather"] == 0
        assert (
            sum(
                item["hours"]
                for item in window["historical_forecast_weather"]["missing_intervals"]
            )
            == window["expected_hours"]
        )

    air = result["air_quality_trend"]
    assert air["current_observations"]["available"] is False
    assert air["current_observations"]["cpcb_aqi"] is None
    assert air["current_observations"]["pm2_5_subindex"] is None
    assert air["direction"] == "insufficient_data"
    assert air["wind_transport"]["available"] is False

    dew = result["dew_and_ground_moisture"]
    historical = dew["regional_atmospheric_dew_potential"]["historical_context"]
    assert historical["current_conditions"]["available"] is False
    assert historical["current_conditions"]["temperature_2m"] is None
    assert historical["previous_night"]["available"] is False
    assert historical["previous_night"]["min_temperature_c"] is None
    assert historical["recent_rainfall"]["24h"]["available"] is False
    assert historical["recent_rainfall"]["24h"]["accumulation_mm"] is None
    assert dew["ground_specific_dew_susceptibility"]["reported_irrigation"]["available"] is False
    assert dew["actual_ground_moisture"]["measured"] is False
    assert dew["actual_ground_moisture"]["value"] is None

    heat = result["heat_persistence"]
    assert heat["previous_24h"]["available"] is False
    assert heat["previous_24h"]["max_temperature_c"] is None
    assert heat["temperature_trends"]["3d"]["direction"] == "insufficient_data"
    assert heat["heat_persistence_level"] == "indeterminate"
    assert heat["official_heat_index"] is None
    assert heat["expected_practice_period"]["temperature_max_c"] is None

    practice = result["cricket_practice_impact"]
    for activity in ("batting", "bowling", "fielding", "general_practice"):
        assert practice[activity]["impact_level"] == "indeterminate"
        assert practice[activity]["experimental"] is True
        assert practice[activity]["heuristic"] is True
        assert practice[activity]["not_medical_or_safety_guarantee"] is True


def test_partial_precipitation_sum_is_marked_incomplete_not_zero_filled():
    repo = InMemoryRepository(now_fn=lambda: FIXED_NOW)
    ground = make_ground("rain-partial")
    repo.put_ground(ground)
    _seed_history_series(
        repo,
        ground,
        start=FIXED_NOW - timedelta(hours=4),
        hours=4,
        weather=_weather(precipitation=[1.0, None, 2.5, None]),
    )
    result = _service(repo).assess_ground(ground, now=FIXED_NOW)
    rain = result["dew_and_ground_moisture"]["regional_atmospheric_dew_potential"][
        "historical_context"
    ]["recent_rainfall"]["24h"]
    assert rain["available"] is True
    assert rain["accumulation_mm"] == 3.5
    assert rain["available_hours"] == 2
    assert rain["expected_hours"] == 24
    assert rain["missing_hours"] == 22
    assert rain["complete"] is False
    assert rain["coverage_ratio"] == round(2 / 24, 4)
    assert any("not treated as zero" in warning for warning in rain["warnings"])


# --------------------------------------------------------------------------- stale data
def test_stale_historical_records_are_flagged_without_discarding_them():
    repo = InMemoryRepository(now_fn=lambda: FIXED_NOW)
    ground = make_ground("stale")
    repo.put_ground(ground)
    old_at = FIXED_NOW - timedelta(hours=10)
    repo.put_observed(
        make_observed(ground, aqi=150.0, observed_at=old_at, fetched_at=old_at)
    )
    _seed_history_series(
        repo,
        ground,
        start=old_at,
        hours=1,
        fetched_at=FIXED_NOW - timedelta(hours=11),
        weather=_weather(),
    )
    result = _service(repo).assess_ground(ground, now=FIXED_NOW)
    window = result["historical_data"]["windows"]["24h"]
    assert window["observations"]["record_count"] == 1
    assert window["observations"]["is_stale"] is True
    assert window["observations"]["effective_status"] == "stale"
    assert any("stale" in warning.lower() for warning in window["observations"]["warnings"])
    assert window["forecast_snapshots"]["covered_hours"] == 1
    assert window["forecast_snapshots"]["is_stale"] is True
    assert any(
        "stale" in warning.lower() for warning in window["forecast_snapshots"]["warnings"]
    )
    assert result["air_quality_trend"]["current_observations"]["is_stale"] is True

    fresh_ground = make_ground("fresh")
    repo.put_ground(fresh_ground)
    fresh_at = FIXED_NOW - timedelta(hours=1)
    repo.put_observed(
        make_observed(fresh_ground, aqi=90.0, observed_at=fresh_at, fetched_at=fresh_at)
    )
    _seed_history_series(
        repo,
        fresh_ground,
        start=fresh_at,
        hours=1,
        fetched_at=fresh_at,
        weather=_weather(),
    )
    fresh = _service(repo).assess_ground(fresh_ground, now=FIXED_NOW)
    assert fresh["historical_data"]["windows"]["24h"]["observations"]["is_stale"] is False
    assert fresh["historical_data"]["windows"]["24h"]["forecast_snapshots"]["is_stale"] is False


# --------------------------------------------------------------------------- time alignment
def test_time_alignment_uses_slot_offset_and_deduplicates_snapshot_runs():
    repo = InMemoryRepository(now_fn=lambda: FIXED_NOW)
    ground = make_ground("aligned")
    repo.put_ground(ground)
    run1_start = FIXED_NOW - timedelta(hours=2, minutes=30)  # 03:30 UTC = 09:00 IST
    _seed_history_series(
        repo,
        ground,
        start=run1_start,
        hours=2,
        fetched_at=FIXED_NOW - timedelta(hours=6),
        pm2_5=10.0,
        weather=_weather(),
    )
    # Newer run for the second target only (04:30 UTC), issued at 04:00 UTC.
    _seed_history_series(
        repo,
        ground,
        start=run1_start + timedelta(hours=1),
        hours=1,
        fetched_at=FIXED_NOW - timedelta(hours=2),
        pm2_5=80.0,
        weather=_weather(),
    )
    # Run issued after its target is excluded from historical forecast selection.
    _seed_history_series(
        repo,
        ground,
        start=run1_start,
        hours=1,
        fetched_at=FIXED_NOW - timedelta(minutes=30),
        pm2_5=999.0,
        weather=_weather(),
    )
    boundary_obs = FIXED_NOW - timedelta(hours=24) + timedelta(minutes=15)
    repo.put_observed(
        make_observed(
            ground, aqi=120.0, observed_at=boundary_obs, fetched_at=boundary_obs
        )
    )

    result = _service(repo).assess_ground(ground, now=FIXED_NOW)
    alignment = result["historical_data"]["time_alignment"]
    assert alignment["slot_minute"] == 30
    assert alignment["slot_second"] == 0
    assert alignment["slot_offset_source"] == "forecast_snapshot_target_times"

    window = result["historical_data"]["windows"]["24h"]
    assert window["expected_hours"] == 24
    assert window["forecast_snapshots"]["raw_snapshot_count"] == 4
    assert window["forecast_snapshots"]["deduped_target_hour_count"] == 2
    assert window["forecast_snapshots"]["covered_hours"] == 2
    assert window["forecast_snapshots"]["excluded_runs_after_target"] == 1
    assert window["forecast_snapshots"]["oldest_forecast_at"] == "2026-12-16T03:30:00Z"
    assert window["forecast_snapshots"]["latest_forecast_at"] == "2026-12-16T04:30:00Z"

    trend = result["air_quality_trend"]["trends"]["24h"]["modelled_forecast_pm2_5"]
    assert trend["available"] is True
    assert trend["first_value"] == 10.0
    assert trend["last_value"] == 80.0
    assert trend["direction"] == "deteriorating"
    # The run issued after its target (999) is not selected.
    assert trend["last_value"] != 999.0

    # The observation near the window start is counted in the first aligned bucket.
    assert window["observations"]["record_count"] == 1
    assert window["observations"]["covered_hours"] == 1


# --------------------------------------------------------------------------- cumulative rainfall
def test_cumulative_rainfall_sums_available_hours_and_is_unavailable_without_field():
    repo = InMemoryRepository(now_fn=lambda: FIXED_NOW)
    ground = make_ground("rain-full")
    repo.put_ground(ground)
    start = FIXED_NOW - timedelta(hours=24)
    _seed_history_series(
        repo,
        ground,
        start=start,
        hours=24,
        fetched_at=FIXED_NOW - timedelta(hours=25),
        weather=_weather(precipitation=1.5),
    )
    result = _service(repo).assess_ground(ground, now=FIXED_NOW)
    rainfall = result["dew_and_ground_moisture"]["regional_atmospheric_dew_potential"][
        "historical_context"
    ]["recent_rainfall"]
    assert rainfall["24h"]["available"] is True
    assert rainfall["24h"]["accumulation_mm"] == 36.0
    assert rainfall["24h"]["complete"] is True
    assert rainfall["24h"]["missing_hours"] == 0
    assert rainfall["3d"]["accumulation_mm"] == 36.0
    assert rainfall["3d"]["complete"] is False
    assert rainfall["3d"]["missing_hours"] == 48
    assert rainfall["7d"]["accumulation_mm"] == 36.0
    assert rainfall["7d"]["complete"] is False

    dry = make_ground("no-precip")
    repo.put_ground(dry)
    weather_without_precip = _weather()
    weather_without_precip.pop("precipitation")
    _seed_history_series(
        repo,
        dry,
        start=start,
        hours=24,
        fetched_at=FIXED_NOW - timedelta(hours=25),
        weather=weather_without_precip,
    )
    result_dry = _service(repo).assess_ground(dry, now=FIXED_NOW)
    rain_dry = result_dry["dew_and_ground_moisture"]["regional_atmospheric_dew_potential"][
        "historical_context"
    ]["recent_rainfall"]["24h"]
    assert rain_dry["available"] is False
    assert rain_dry["accumulation_mm"] is None
    assert rain_dry["warnings"]


# --------------------------------------------------------------------------- heat persistence
def test_heat_persistence_previous_24h_trends_streaks_and_practice_period():
    repo = InMemoryRepository(now_fn=lambda: FIXED_NOW)
    ground = make_ground("heat", characteristics=_full_characteristics())
    repo.put_ground(ground)
    start = FIXED_NOW - timedelta(days=7)
    ist_offset = timedelta(hours=5, minutes=30)

    def temperature(index):
        local_hour = (start + timedelta(hours=index) + ist_offset).hour
        if 12 <= local_hour <= 15:
            return 36.0
        if 0 <= local_hour <= 5:
            return 26.0
        return 30.0

    _seed_history_series(
        repo,
        ground,
        start=start,
        hours=168,
        fetched_at=start - timedelta(hours=1),
        weather=_weather(
            temperature_2m=temperature,
            relative_humidity_2m=60.0,
            dew_point_2m=15.0,
            wind_speed_10m=10.0,
            cloud_cover=40.0,
        ),
    )
    current_start = FIXED_NOW

    def current_temperature(index):
        local_hour = (current_start + timedelta(hours=index) + ist_offset).hour
        return 37.0 if 12 <= local_hour <= 15 else 27.0

    repo.put_forecast_series(
        make_series(
            ground,
            start=current_start,
            hours=24,
            fetched_at=FIXED_NOW,
            weather=_weather(
                temperature_2m=current_temperature,
                relative_humidity_2m=58.0,
                wind_speed_10m=12.0,
                cloud_cover=35.0,
                precipitation=0.5,
            ),
        ),
        expires_at=1790000000,
    )
    result = _service(repo).assess_ground(
        ground, practice_horizon_hours=24, now=FIXED_NOW
    )
    heat = result["heat_persistence"]
    assert heat["previous_24h"]["available"] is True
    assert heat["previous_24h"]["max_temperature_c"] == 36.0
    assert heat["previous_24h"]["min_temperature_c"] == 26.0
    assert heat["previous_24h"]["covered_hours"] == 24
    assert "not observed weather" in heat["previous_24h"]["note"].lower()
    assert heat["temperature_trends"]["3d"]["available"] is True
    assert heat["temperature_trends"]["7d"]["available"] is True
    streaks = heat["consecutive_hot_days_and_nights"]
    assert streaks["hot_days"]["threshold_c"] == 35.0
    assert streaks["hot_nights"]["threshold_c"] == 25.0
    assert streaks["hot_days"]["longest_streak"] >= 5
    assert streaks["hot_nights"]["longest_streak"] >= 5
    assert streaks["hot_days"]["hot_count"] >= 5
    assert streaks["hot_nights"]["hot_count"] >= 5
    assert streaks["hot_days"]["incomplete_days"]
    practice = heat["expected_practice_period"]
    assert practice["horizon_hours"] == 24
    assert practice["temperature_max_c"] == 37.0
    assert practice["temperature_min_c"] == 27.0
    assert practice["hot_hours_count"] == 4
    assert practice["precipitation_total_mm"] == 12.0
    assert practice["precipitation_complete"] is True
    assert practice["heat_persistence_level"] == "high"
    assert heat["heat_persistence_level"] == "high"
    assert heat["official_heat_index"] is None
    assert "no official heat index" in heat["heat_index_note"].lower()
    assert heat["ground_exposure_and_surface"]["values"]["open_sky_exposure"] == "open"
    assert heat["ground_exposure_and_surface"]["provided_fields"]
    assert heat["contains_mock_data"] is False


def test_heat_temperature_trend_detects_warming_series():
    repo = InMemoryRepository(now_fn=lambda: FIXED_NOW)
    ground = make_ground("warming")
    repo.put_ground(ground)
    start = FIXED_NOW - timedelta(days=3)

    def temperature(index):
        return 20.0 + (index / 71.0) * 10.0

    _seed_history_series(
        repo,
        ground,
        start=start,
        hours=72,
        fetched_at=start - timedelta(hours=1),
        weather=_weather(temperature_2m=temperature),
    )
    heat = _service(repo).assess_ground(ground, now=FIXED_NOW)["heat_persistence"]
    trend = heat["temperature_trends"]["3d"]
    assert trend["available"] is True
    assert trend["direction"] == "warming"
    assert trend["change_c"] > 0
    assert trend["percent_change"] > 0


def test_incomplete_day_breaks_consecutive_hot_day_streak():
    days = [
        {
            "date": "2026-12-10",
            "hours_with_temperature": 24,
            "complete": True,
            "max_temperature_c": 36.0,
            "min_temperature_c": 26.0,
        },
        {
            "date": "2026-12-11",
            "hours_with_temperature": 24,
            "complete": True,
            "max_temperature_c": 36.0,
            "min_temperature_c": 26.0,
        },
        {
            "date": "2026-12-12",
            "hours_with_temperature": 10,
            "complete": False,
            "max_temperature_c": 36.0,
            "min_temperature_c": 26.0,
        },
        {
            "date": "2026-12-13",
            "hours_with_temperature": 24,
            "complete": True,
            "max_temperature_c": 36.0,
            "min_temperature_c": 26.0,
        },
    ]
    result = _consecutive_streaks(days, kind="day")
    assert result["complete_days_evaluated"] == 3
    assert result["incomplete_days"] == ["2026-12-12"]
    assert result["hot_count"] == 3
    assert result["longest_streak"] == 2
    assert result["current_streak"] == 1


# --------------------------------------------------------------------------- dew analysis
def test_dew_and_ground_moisture_combines_current_history_and_reports_separately():
    repo = InMemoryRepository(now_fn=lambda: FIXED_NOW)
    ground = make_ground(
        "dew",
        characteristics=_full_characteristics(
            irrigation_status="irrigated",
            last_irrigated_at=FIXED_NOW - timedelta(hours=5),
        ),
    )
    repo.put_ground(ground)
    night_start = FIXED_NOW - timedelta(hours=17, minutes=30)
    assert night_start == datetime(2026, 12, 15, 12, 30, tzinfo=UTC)
    _seed_history_series(
        repo,
        ground,
        start=night_start,
        hours=12,
        fetched_at=night_start - timedelta(hours=1),
        weather=_weather(
            temperature_2m=14.0,
            relative_humidity_2m=95.0,
            dew_point_2m=13.5,
            wind_speed_10m=5.0,
            cloud_cover=20.0,
            precipitation=2.0,
            wind_direction_10m=90.0,
        ),
    )
    repo.put_forecast_series(
        make_series(
            ground,
            start=FIXED_NOW - timedelta(minutes=30),
            hours=24,
            fetched_at=FIXED_NOW,
            weather=_weather(
                temperature_2m=20.0,
                relative_humidity_2m=92.0,
                dew_point_2m=19.0,
                wind_speed_10m=6.0,
                cloud_cover=25.0,
                precipitation=0.0,
                wind_direction_10m=100.0,
            ),
        ),
        expires_at=1790000000,
    )
    result = _service(repo).assess_ground(
        ground, practice_horizon_hours=24, now=FIXED_NOW
    )
    dew = result["dew_and_ground_moisture"]
    regional = dew["regional_atmospheric_dew_potential"]
    assert regional["available"] is True
    assert regional["screening_level"] == "near_saturation"
    context = regional["historical_context"]
    current = context["current_conditions"]
    assert current["available"] is True
    assert current["forecast_at"] == "2026-12-16T05:30:00Z"
    assert current["temperature_2m"] == 20.0
    assert current["relative_humidity_2m"] == 92.0
    assert current["dew_point_2m"] == 19.0
    assert current["dew_point_depression_c"] == 1.0
    assert current["wind_direction_10m"] == 100.0
    previous_night = context["previous_night"]
    assert previous_night["available"] is True
    assert previous_night["start"] == "2026-12-15T12:30:00Z"
    assert previous_night["end"] == "2026-12-16T00:30:00Z"
    assert previous_night["expected_hours"] == 12
    assert previous_night["covered_hours"] == 12
    assert previous_night["min_temperature_c"] == 14.0
    assert previous_night["mean_relative_humidity_2m"] == 95.0
    assert previous_night["min_dew_point_depression_c"] == 0.5
    assert "not observed weather" in previous_night["note"].lower()
    rain24 = context["recent_rainfall"]["24h"]
    assert rain24["available"] is True
    assert rain24["accumulation_mm"] == 24.0
    assert rain24["available_hours"] == 12
    assert rain24["complete"] is False
    wind24 = context["recent_wind_and_cloud"]["24h"]
    assert wind24["wind_speed_mean_kmh"] == 5.0
    assert wind24["cloud_cover_mean_percent"] == 20.0
    assert wind24["wind_direction"]["dominant_direction_deg"] == 90.0
    assert wind24["wind_direction"]["dominant_direction_cardinal"] == "E"
    assert wind24["wind_direction"]["transport_toward_cardinal"] == "W"

    susceptibility = dew["ground_specific_dew_susceptibility"]
    irrigation = susceptibility["reported_irrigation"]
    assert irrigation["available"] is True
    assert irrigation["irrigation_status"] == "irrigated"
    assert irrigation["is_report"] is True
    assert irrigation["is_measurement"] is False
    assert irrigation["hours_since_last_irrigated"] == 5.0
    assert (
        susceptibility["ground_characteristics"]["values"]["surface_type"]
        == "natural turf"
    )
    assert susceptibility["numerical_score"] is None

    moisture = dew["actual_ground_moisture"]
    assert moisture["measured"] is False
    assert moisture["status"] == "not_measured"
    assert moisture["value"] is None
    assert moisture["reported_irrigation_is_not_a_measurement"] is True
    assert "not a moisture measurement" in moisture["note"].lower()


def test_regional_dew_and_heat_are_not_made_different_for_identical_evidence():
    repo = InMemoryRepository(now_fn=lambda: FIXED_NOW)
    shared = _full_characteristics()
    ground_a = make_ground("a", characteristics=shared)
    ground_b = make_ground("b", characteristics=shared)
    repo.put_ground(ground_a)
    repo.put_ground(ground_b)
    start = FIXED_NOW - timedelta(hours=12)
    for ground in (ground_a, ground_b):
        _seed_history_series(
            repo,
            ground,
            start=start,
            hours=12,
            fetched_at=start - timedelta(hours=1),
            weather=_weather(
                temperature_2m=15.0,
                relative_humidity_2m=94.0,
                dew_point_2m=14.0,
            ),
        )
        repo.put_forecast_series(
            make_series(
                ground,
                start=FIXED_NOW,
                hours=24,
                fetched_at=FIXED_NOW,
                weather=_weather(
                    temperature_2m=24.0,
                    relative_humidity_2m=85.0,
                    dew_point_2m=21.0,
                ),
            ),
            expires_at=1790000000,
        )
    service = _service(repo)
    result_a = service.assess_ground(ground_a, now=FIXED_NOW)
    result_b = service.assess_ground(ground_b, now=FIXED_NOW)
    assert (
        result_a["dew_and_ground_moisture"]["regional_atmospheric_dew_potential"]
        == result_b["dew_and_ground_moisture"]["regional_atmospheric_dew_potential"]
    )
    assert (
        result_a["dew_and_ground_moisture"]["ground_specific_dew_susceptibility"]
        == result_b["dew_and_ground_moisture"]["ground_specific_dew_susceptibility"]
    )
    assert (
        result_a["dew_and_ground_moisture"]["actual_ground_moisture"]
        == result_b["dew_and_ground_moisture"]["actual_ground_moisture"]
    )
    assert (
        result_a["heat_persistence"]["previous_24h"]["max_temperature_c"]
        == result_b["heat_persistence"]["previous_24h"]["max_temperature_c"]
    )


# --------------------------------------------------------------------------- air quality trend
def test_air_quality_trend_separates_observed_aqi_from_modelled_forecast_and_flags_patterns():
    repo = InMemoryRepository(now_fn=lambda: FIXED_NOW)
    ground = make_ground("aq")
    repo.put_ground(ground)
    for hours_ago, aqi in ((72, 200.0), (48, 180.0), (24, 120.0), (6, 100.0)):
        observed_at = FIXED_NOW - timedelta(hours=hours_ago)
        repo.put_observed(
            make_observed(
                ground, aqi=aqi, observed_at=observed_at, fetched_at=observed_at
            )
        )
    start = FIXED_NOW - timedelta(hours=3)
    _seed_history_series(
        repo,
        ground,
        start=start,
        hours=3,
        fetched_at=start - timedelta(hours=1),
        pm2_5=[10.0, 20.0, 30.0],
        pm10=[20.0, 30.0, 40.0],
        weather=_weather(
            wind_direction_10m=270.0,
            precipitation=0.5,
            wind_speed_10m=12.0,
            cloud_cover=45.0,
        ),
    )
    result = _service(repo).assess_ground(ground, now=FIXED_NOW)
    air = result["air_quality_trend"]
    current = air["current_observations"]
    assert current["available"] is True
    assert current["cpcb_aqi"] == 100.0
    assert current["pm2_5_subindex"] == 100.0
    assert current["pm10_subindex"] == 90.0
    assert "Indian CPCB AQI" in current["scale"]
    assert "not concentrations" in current["scale"].lower()
    assert current["is_stale"] is False
    trends24 = air["trends"]["24h"]
    assert trends24["observed_cpcb_aqi"]["direction"] == "improving"
    assert trends24["observed_pm2_5_subindex"]["direction"] == "improving"
    assert trends24["observed_pm10_subindex"]["direction"] == "improving"
    trends7 = air["trends"]["7d"]
    assert trends7["observed_cpcb_aqi"]["direction"] == "improving"
    assert trends7["modelled_forecast_pm2_5"]["direction"] == "deteriorating"
    assert "µg/m³" in trends7["modelled_forecast_pm2_5"]["scale"]
    assert air["direction"] == "mixed"
    assert "disagree" in air["direction_basis"]
    persistent = air["persistent_pollution_patterns"]
    assert persistent["threshold_cpcb_aqi"] == 101.0
    assert persistent["longest_run_count"] == 3
    sudden = air["sudden_changes"]["observed_cpcb_aqi_7d"]
    assert sudden["event_count"] >= 1
    assert any(event["change"] == -60.0 for event in sudden["events"])
    sudden_model = air["sudden_changes"]["modelled_forecast_pm2_5_7d"]
    assert sudden_model["event_count"] >= 1
    transport = air["wind_transport"]
    assert transport["available"] is True
    assert transport["dominant_direction_cardinal"] == "W"
    assert transport["transport_toward_cardinal"] == "E"
    assert "does not claim" in air["causation_note"].lower()
    assert "never mixed with US AQI" in air["notes"][0]


# --------------------------------------------------------------------------- cricket practice impact
def test_cricket_practice_impact_has_separate_experimental_assessments():
    repo = InMemoryRepository(now_fn=lambda: FIXED_NOW)
    ground = make_ground(
        "practice",
        characteristics=_full_characteristics(
            irrigation_status="irrigated",
            last_irrigated_at=FIXED_NOW - timedelta(hours=2),
        ),
    )
    repo.put_ground(ground)
    observed_at = FIXED_NOW - timedelta(hours=1)
    repo.put_observed(
        make_observed(
            ground, aqi=160.0, observed_at=observed_at, fetched_at=observed_at
        )
    )
    hist_start = FIXED_NOW - timedelta(hours=24)
    _seed_history_series(
        repo,
        ground,
        start=hist_start,
        hours=24,
        fetched_at=hist_start - timedelta(hours=1),
        weather=_weather(
            temperature_2m=30.0,
            relative_humidity_2m=90.0,
            dew_point_2m=29.0,
            precipitation=2.0,
            wind_speed_10m=10.0,
            wind_direction_10m=180.0,
        ),
    )
    repo.put_forecast_series(
        make_series(
            ground,
            start=FIXED_NOW,
            hours=24,
            fetched_at=FIXED_NOW,
            weather=_weather(
                temperature_2m=36.0,
                relative_humidity_2m=88.0,
                dew_point_2m=33.0,
                precipitation=1.0,
                wind_speed_10m=20.0,
                wind_direction_10m=200.0,
            ),
        ),
        expires_at=1790000000,
    )
    practice = _service(repo).assess_ground(
        ground, practice_horizon_hours=24, now=FIXED_NOW
    )["cricket_practice_impact"]
    for activity in ("batting", "bowling", "fielding", "general_practice"):
        item = practice[activity]
        assert item["activity"] == activity
        assert item["experimental"] is True
        assert item["heuristic"] is True
        assert item["validation_status"] == "experimental_heuristic"
        assert item["not_medical_or_safety_guarantee"] is True
        assert item["impact_level"] in ("low", "moderate", "elevated", "indeterminate")
        signals = [factor["signal"] for factor in item["factors"]]
        assert len(signals) == len(set(signals))
        assert "not a medical or safety guarantee" in item["explanation"].lower()
        assert any(
            "not a medical" in limitation.lower() for limitation in item["limitations"]
        )
        assert item["confidence"]["level"] in ("unknown", "low", "medium", "high")
    assert practice["batting"]["factors"][0]["signal"] == "dew_and_wetness"
    assert any(
        factor["signal"] == "air_quality" for factor in practice["batting"]["factors"]
    )
    assert any(factor["signal"] == "wind" for factor in practice["bowling"]["factors"])
    assert practice["general_practice"]["factors"]
    assert practice["experimental"] is True
    assert practice["signals"]["air_quality"]["level"] == "moderate"
    assert practice["signals"]["dew_and_wetness"]["level"] == "high"
    assert practice["batting"]["impact_level"] == "elevated"


def test_practice_impact_flags_stale_observed_aqi_in_confidence():
    repo = InMemoryRepository(now_fn=lambda: FIXED_NOW)
    ground = make_ground("stale-practice")
    repo.put_ground(ground)
    observed_at = FIXED_NOW - timedelta(hours=8)
    repo.put_observed(
        make_observed(
            ground, aqi=160.0, observed_at=observed_at, fetched_at=observed_at
        )
    )
    repo.put_forecast_series(
        make_series(
            ground,
            start=FIXED_NOW,
            hours=24,
            fetched_at=FIXED_NOW,
            weather=_weather(),
        ),
        expires_at=1790000000,
    )
    result = _service(repo).assess_ground(ground, now=FIXED_NOW)
    assert result["air_quality_trend"]["current_observations"]["is_stale"] is True
    practice = result["cricket_practice_impact"]
    assert practice["signals"]["air_quality"]["stale"] is True
    assert practice["batting"]["factors"][-1]["stale"] is True
    assert practice["batting"]["confidence"]["level"] == "low"
    assert any(
        "stale" in item.lower()
        for item in practice["batting"]["confidence"]["basis"]
    )


def test_collect_all_flags_repeated_cursor_as_truncated():
    class Page:
        def __init__(self, items, next_cursor):
            self.items = items
            self.next_cursor = next_cursor

    pages = {None: Page([1], "A"), "A": Page([2], "A")}
    items, truncated = _collect_all(lambda cursor: pages[cursor])
    assert items == [1, 2]
    assert truncated is True


def test_heat_confidence_flags_mock_snapshots_outside_previous_24h():
    repo = InMemoryRepository(now_fn=lambda: FIXED_NOW)
    ground = make_ground("mock-old")
    repo.put_ground(ground)
    start = FIXED_NOW - timedelta(days=2)
    _seed_history_series(
        repo,
        ground,
        start=start,
        hours=24,
        fetched_at=start - timedelta(hours=1),
        weather=_weather(temperature_2m=25.0),
        is_mock=True,
    )
    heat = _service(repo).assess_ground(ground, now=FIXED_NOW)["heat_persistence"]
    assert heat["previous_24h"]["available"] is False
    assert heat["temperature_trends"]["3d"]["available"] is True
    assert heat["confidence"]["level"] == "low"
    assert any(
        "mock" in item.lower() for item in heat["confidence"]["basis"]
    )

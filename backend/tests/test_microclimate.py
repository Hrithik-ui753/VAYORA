"""Tests for optional ground metadata, forecast weather, and microclimate intelligence."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import Settings
from app.container import build_container
from app.main import create_app
from app.models.air_quality import WEATHER_FIELDS, ValidationStatus
from app.models.ground import GroundCreate
from app.repositories.memory_repository import InMemoryRepository
from app.services.data_validator import DataValidator, PayloadValidationError
from app.services.microclimate_service import CHARACTERISTIC_FIELDS, MicroclimateService
from app.services.mock_providers import MockForecastProvider, weather_grid_cell
from tests.conftest import FIXED_NOW, make_ground, make_series

UTC = timezone.utc


def _settings() -> Settings:
    return Settings(
        _env_file=None,
        mock_mode=True,
        auto_seed_mock=False,
        storage_backend="memory",
        log_level="CRITICAL",
    )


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


def _weather_payload(humidity=80.0, temperature=20.0, dew_point=17.0, hours=3):
    times = [
        (FIXED_NOW + timedelta(hours=index)).astimezone(timezone(timedelta(hours=5, minutes=30))).strftime(
            "%Y-%m-%dT%H:%M"
        )
        for index in range(hours)
    ]
    return {
        "latitude": 13.0,
        "longitude": 77.5,
        "elevation": 910.0,
        "hourly_units": {
            "time": "iso8601",
            "temperature_2m": "°C",
            "relative_humidity_2m": "%",
            "dew_point_2m": "°C",
            "wind_speed_10m": "km/h",
            "cloud_cover": "%",
        },
        "hourly": {
            "time": times,
            "temperature_2m": [temperature] * hours,
            "relative_humidity_2m": [humidity] * hours,
            "dew_point_2m": [dew_point] * hours,
            "wind_speed_10m": [5.0] * hours,
            "cloud_cover": [30.0] * hours,
        },
    }


# --------------------------------------------------------------------------- ground metadata
def test_ground_metadata_is_optional_and_normalized():
    minimal = GroundCreate(
        ground_name="Minimal",
        city="bengaluru",
        latitude=12.97,
        longitude=77.59,
        address="Somewhere",
    )
    assert minimal.city == "Bengaluru"
    assert minimal.grass_type is None
    assert minimal.irrigation_status is None
    assert minimal.ground_elevation_m is None

    full = GroundCreate(
        ground_name="Full",
        city="bengaluru",
        latitude=12.97,
        longitude=77.59,
        address="Somewhere",
        grass_type="  Bermuda  ",
        grass_density="MODERATE",
        ground_elevation_m=920,
        open_sky_exposure="open",
        irrigation_status="partially_irrigated",
        soil_drainage="GOOD",
        last_irrigated_at="2026-12-16T05:30:00+05:30",
        surface_type="  ",
    )
    assert full.grass_type == "Bermuda"
    assert full.grass_density.value == "moderate"
    assert full.open_sky_exposure.value == "open"
    assert full.irrigation_status.value == "partially_irrigated"
    assert full.soil_drainage.value == "good"
    assert full.last_irrigated_at == datetime(2026, 12, 16, 0, 0, tzinfo=UTC)
    assert full.surface_type is None


@pytest.mark.parametrize(
    "field,value",
    [
        ("grass_density", "very_dense"),
        ("open_sky_exposure", "unknown"),
        ("ground_elevation_m", "high"),
        ("ground_elevation_m", float("nan")),
        ("soil_drainage", "excellent"),
    ],
)
def test_ground_metadata_rejects_invalid_values(field, value):
    payload = {
        "ground_name": "Bad",
        "city": "Bengaluru",
        "latitude": 12.97,
        "longitude": 77.59,
        "address": "Somewhere",
        field: value,
    }
    with pytest.raises(ValidationError):
        GroundCreate.model_validate(payload)


# --------------------------------------------------------------------------- validator weather
def test_forecast_payload_without_weather_keeps_existing_shape():
    ground = make_ground("g1")
    series = make_series(ground, hours=2)
    assert series.validation_status == ValidationStatus.VALID
    assert series.warnings == []
    assert series.weather_provenance == {}
    assert series.slots[0].temperature_2m is None
    assert series.weather_slots() == []


def test_forecast_payload_weather_validation_and_provenance():
    times = ["2026-12-16T11:30", "2026-12-16T12:30", "2026-12-16T13:30"]
    payload = {
        "latitude": 13.0,
        "longitude": 77.5,
        "elevation": 910.0,
        "generationtime_ms": 0.2,
        "hourly_units": {
            "time": "iso8601",
            "pm2_5": "µg/m³",
            "pm10": "µg/m³",
            "ozone": "µg/m³",
            "nitrogen_dioxide": "µg/m³",
            "temperature_2m": "°C",
            "relative_humidity_2m": "%",
            "dew_point_2m": "°C",
            "wind_speed_10m": "km/h",
            "cloud_cover": "%",
        },
        "hourly": {
            "time": times,
            "pm2_5": [20.0, 21.0, 22.0],
            "pm10": [40.0, 41.0, 42.0],
            "ozone": [50.0, 51.0, 52.0],
            "nitrogen_dioxide": [10.0, 11.0, 12.0],
            # Negative temperatures are valid weather values.
            "temperature_2m": [-2.5, None, 1.0],
            "relative_humidity_2m": [95.0, 101.0, 60.0],
            "dew_point_2m": [-3.0, -5.0, 0.0],
            "wind_speed_10m": [4.0, -1.0, 5.0],
            "cloud_cover": [20.0, -1.0, 30.0],
        },
    }
    series = DataValidator().validate_forecast_payload(
        payload,
        ground_id="g1",
        latitude=12.9716,
        longitude=77.5946,
        fetched_at=FIXED_NOW,
        source="test_weather_forecast",
        requested_hours=3,
        max_slots=3,
    )
    assert series.slots[0].temperature_2m == -2.5
    assert series.slots[1].temperature_2m is None
    assert series.slots[0].relative_humidity_2m == 95.0
    assert series.slots[1].relative_humidity_2m is None
    assert series.slots[2].relative_humidity_2m == 60.0
    assert series.slots[1].wind_speed_10m is None
    assert series.slots[1].cloud_cover is None
    assert series.slots[0].validation_status == ValidationStatus.VALID
    assert series.slots[1].validation_status == ValidationStatus.PARTIALLY_VALID
    assert any("out-of-range value" in warning for warning in series.warnings)
    assert any("negative value" in warning for warning in series.warnings)
    assert any("missing value" in warning for warning in series.warnings)
    assert series.weather_provenance["source"] == "test_weather_forecast"
    assert "status" not in series.weather_provenance
    grid = series.weather_provenance["provider_grid"]
    assert grid["location_resolution"] == "provider_grid_cell"
    assert grid["provider_latitude"] == 13.0
    assert grid["provider_longitude"] == 77.5
    assert grid["provider_elevation_m"] == 910.0
    assert grid["requested_ground_latitude"] == 12.9716
    # Series coordinates remain the requested registered ground coordinates.
    assert series.latitude == 12.9716
    assert series.longitude == 77.5946
    assert len(series.weather_slots()) == 3


def test_weather_payload_validator_rejects_bad_structure():
    with pytest.raises(PayloadValidationError):
        DataValidator().validate_weather_payload([], fetched_at=FIXED_NOW, source="s")
    with pytest.raises(PayloadValidationError):
        DataValidator().validate_weather_payload({}, fetched_at=FIXED_NOW, source="s")
    with pytest.raises(PayloadValidationError):
        DataValidator().validate_weather_payload(
            {"hourly": {"time": ["2026-12-16T11:30"], "temperature_2m": [20.0]}},
            fetched_at=FIXED_NOW,
            source="s",
        )


def test_weather_payload_validator_accepts_negative_temp_and_keeps_missing_null():
    payload = _weather_payload(hours=2)
    payload["hourly"]["temperature_2m"] = [-3.0, None]
    payload["hourly"]["relative_humidity_2m"] = [80.0, 120.0]
    payload["hourly"]["wind_speed_10m"] = [1.0, -2.0]
    weather = DataValidator().validate_weather_payload(
        payload,
        fetched_at=FIXED_NOW,
        source="test_weather",
        requested_hours=2,
        max_slots=2,
        ground_latitude=12.97,
        ground_longitude=77.59,
    )
    assert weather.latitude == 13.0
    assert weather.longitude == 77.5
    assert weather.slots[0].temperature_2m == -3.0
    assert weather.slots[1].temperature_2m is None
    assert weather.slots[1].relative_humidity_2m is None
    assert weather.slots[1].wind_speed_10m is None
    assert weather.slots[0].validation_status == ValidationStatus.VALID
    assert weather.slots[1].validation_status == ValidationStatus.PARTIALLY_VALID
    assert weather.provider_grid["location_resolution"] == "provider_grid_cell"
    assert weather.provider_grid["requested_ground_latitude"] == 12.97
    assert any("missing" in warning for warning in weather.warnings)
    assert any("out-of-range" in warning for warning in weather.warnings)
    assert any("negative" in warning for warning in weather.warnings)


# --------------------------------------------------------------------------- mock weather
def test_mock_weather_is_deterministic_and_shared_by_provider_grid_cell():
    settings = _settings()
    provider = MockForecastProvider(settings, now_fn=lambda: FIXED_NOW)
    ground_a = make_ground("g-a", latitude=12.9716, longitude=77.5946, characteristics=_full_characteristics())
    ground_b = make_ground("g-b", latitude=12.9500, longitude=77.6000, characteristics=_full_characteristics())
    other_cell = make_ground("g-c", latitude=13.4000, longitude=77.9000, characteristics=_full_characteristics())

    cell_a = weather_grid_cell(ground_a.latitude, ground_a.longitude)
    cell_b = weather_grid_cell(ground_b.latitude, ground_b.longitude)
    assert cell_a == cell_b
    assert weather_grid_cell(other_cell.latitude, other_cell.longitude) != cell_a

    series_a = provider.fetch_forecast(ground_a)
    series_b = provider.fetch_forecast(ground_b)
    series_c = provider.fetch_forecast(other_cell)
    assert len({tuple(getattr(slot, field) for field in WEATHER_FIELDS) for slot in series_a.slots}) >= 1
    weather_a = [tuple(getattr(slot, field) for field in WEATHER_FIELDS) for slot in series_a.slots]
    weather_b = [tuple(getattr(slot, field) for field in WEATHER_FIELDS) for slot in series_b.slots]
    weather_c = [tuple(getattr(slot, field) for field in WEATHER_FIELDS) for slot in series_c.slots]
    assert weather_a == weather_b
    assert weather_a != weather_c
    assert series_a.is_mock is True
    # Series coordinates remain requested ground coordinates; grid center is in provenance.
    assert series_a.latitude == ground_a.latitude
    assert series_b.latitude == ground_b.latitude
    grid = series_a.weather_provenance["provider_grid"]
    assert grid["provider_latitude"] == cell_a[0]
    assert grid["provider_longitude"] == cell_a[1]
    assert grid["location_resolution"] == "provider_grid_cell"
    assert series_a.weather_provenance["shared_across_grounds_same_cell"] is True
    assert series_a.weather_provenance["weather_generated_from"] == "provider_grid_cell"
    # Weather values stay inside validated physical ranges.
    for slot in series_a.slots:
        assert 0.0 <= slot.relative_humidity_2m <= 100.0
        assert 0.0 <= slot.cloud_cover <= 100.0
        assert slot.wind_speed_10m >= 0.0


# --------------------------------------------------------------------------- microclimate service
def _service_with_series(grounds, series_by_ground, *, now=FIXED_NOW):
    repository = InMemoryRepository(now_fn=lambda: now)
    for ground in grounds:
        repository.put_ground(ground)
        series = series_by_ground.get(ground.ground_id)
        if series is not None:
            repository.put_forecast_series(series)
    return MicroclimateService(repository, _settings(), now_fn=lambda: now), repository


def _weather_kwargs(humidity=85.0, temperature=20.0, dew_point=17.0, hours=6):
    return {
        "weather": {
            "temperature_2m": temperature,
            "relative_humidity_2m": humidity,
            "dew_point_2m": dew_point,
            "wind_speed_10m": 5.0,
            "cloud_cover": 20.0,
        },
        "hours": hours,
    }


def test_microclimate_without_weather_or_characteristics_is_explicitly_limited():
    ground = make_ground("g1")
    service, _ = _service_with_series([ground], {})
    result = service.assess_ground(ground, hours=24, now=FIXED_NOW)

    regional = result["regional_dew_potential"]
    assert regional["available"] is False
    assert regional["screening_level"] == "indeterminate"
    assert regional["ground_specific"] is False
    assert regional["hourly"] == []
    assert regional["source"] is None
    assert regional["fetched_at"] is None

    susceptibility = result["ground_dew_susceptibility"]
    assert susceptibility["status"] == "limited"
    assert susceptibility["assessment_limited"] is True
    assert susceptibility["screening_level"] == "indeterminate"
    assert susceptibility["missing_fields"] == list(CHARACTERISTIC_FIELDS)
    assert "are missing" in susceptibility["missing_data_explanation"]
    assert susceptibility["numerical_score"] is None
    assert susceptibility["score_status"] == "not_computed"
    assert susceptibility["score_policy"]["status"] == "deferred_until_validated"
    assert len(susceptibility["score_policy"]["required_steps"]) >= 4

    moisture = result["ground_moisture"]
    assert moisture["measured"] is False
    assert moisture["status"] == "not_measured"
    assert moisture["value"] is None
    assert moisture["observations"] == []
    assert moisture["measurement_count"] == 0
    assert "not been measured" in moisture["note"]
    future_sources = {item["source"] for item in moisture["supported_future_sources"]}
    assert future_sources == {
        "grass_temperature_sensor",
        "surface_moisture_sensor",
        "local_weather_station",
        "owner_irrigation_report",
        "verified_inspection",
    }
    assert all(item["status"] == "not_integrated" for item in moisture["supported_future_sources"])
    assert result["confidence"]["ground_moisture"]["level"] == "unknown"


@pytest.mark.parametrize(
    "humidity,dew_point,expected",
    [
        (90.0, 15.0, "near_saturation"),
        (95.0, 12.0, "near_saturation"),  # RH threshold triggers near saturation.
        (70.0, 18.5, "near_saturation"),  # 1.5 C dew-point depression triggers near saturation.
        (80.0, 15.0, "elevated"),
        (60.0, 16.0, "elevated"),  # 4 C dew-point depression triggers elevated.
        (60.0, 10.0, "low"),
    ],
)
def test_regional_dew_screening_thresholds(humidity, dew_point, expected):
    ground = make_ground("g1")
    series = make_series(ground, **_weather_kwargs(humidity=humidity, dew_point=dew_point, hours=3))
    service, _ = _service_with_series([ground], {"g1": series})
    result = service.assess_ground(ground, hours=3, now=FIXED_NOW)
    regional = result["regional_dew_potential"]
    assert regional["available"] is True
    assert regional["screening_level"] == expected
    assert regional["hourly"][0]["screening_level"] == expected
    assert regional["hourly"][0]["dew_point_depression_c"] == round(20.0 - dew_point, 2)
    assert regional["thresholds"]["near_saturation"]["relative_humidity_2m_min_percent"] == 90.0
    assert regional["thresholds"]["near_saturation"]["dew_point_depression_c_max"] == 2.0
    assert regional["thresholds"]["elevated"]["relative_humidity_2m_min_percent"] == 75.0
    assert regional["thresholds"]["elevated"]["dew_point_depression_c_max"] == 5.0


def test_regional_screening_indeterminate_when_humidity_and_dew_point_missing():
    ground = make_ground("g1")
    series = make_series(
        ground,
        hours=2,
        weather={
            "temperature_2m": None,
            "relative_humidity_2m": None,
            "dew_point_2m": None,
            "wind_speed_10m": 5.0,
            "cloud_cover": 20.0,
        },
    )
    service, _ = _service_with_series([ground], {"g1": series})
    result = service.assess_ground(ground, hours=2, now=FIXED_NOW)
    regional = result["regional_dew_potential"]
    assert regional["available"] is True
    assert regional["screening_level"] == "indeterminate"
    assert regional["indeterminate_hours"] == 2
    assert regional["hourly"][0]["dew_point_depression_c"] is None


def test_regional_assessment_preserves_source_timestamp_grid_and_mock_flags():
    ground = make_ground("g1")
    series = make_series(ground, is_mock=True, **_weather_kwargs(hours=4))
    service, _ = _service_with_series([ground], {"g1": series})
    result = service.assess_ground(ground, hours=4, now=FIXED_NOW)
    regional = result["regional_dew_potential"]
    assert regional["source"] == "test_mock_forecast"
    assert regional["source_type"] == "synthetic_forecast"
    assert regional["is_mock"] is True
    assert regional["fetched_at"] == FIXED_NOW.isoformat().replace("+00:00", "Z")
    assert regional["provider_grid"]["location_resolution"] == "provider_grid_cell"
    assert regional["location_resolution"] == "provider_grid_cell"
    assert regional["hours_evaluated"] == 4
    assert any("mock" in warning.lower() for warning in regional["warnings"])
    assert result["provenance"]["regional_weather"]["source"] == "test_mock_forecast"
    assert result["provenance"]["forecast_series"]["fetched_at"] == regional["fetched_at"]
    assert result["provenance"]["ground_measurements"]["status"] == "none_stored"


def test_ground_susceptibility_is_limited_until_all_characteristics_reported():
    partial = make_ground("g1", characteristics={"open_sky_exposure": "open"})
    service, _ = _service_with_series([partial], {})
    result = service.assess_ground(partial, hours=24, now=FIXED_NOW)
    susceptibility = result["ground_dew_susceptibility"]
    assert susceptibility["assessment_limited"] is True
    assert susceptibility["status"] == "limited"
    assert susceptibility["screening_level"] == "cautious_indicators_present"
    assert susceptibility["cautious_indicators_present"] == ["open_sky_exposure"]
    assert len(susceptibility["provided_fields"]) == 1
    assert len(susceptibility["missing_fields"]) == len(CHARACTERISTIC_FIELDS) - 1
    assert susceptibility["numerical_score"] is None
    assert susceptibility["confidence"]["level"] == "low"

    complete = make_ground(
        "g2",
        characteristics=_full_characteristics(
            open_sky_exposure="enclosed",
            irrigation_status="not_irrigated",
            last_irrigated_at=None,
        ),
    )
    service2, _ = _service_with_series([complete], {})
    result2 = service2.assess_ground(complete, hours=24, now=FIXED_NOW)
    susceptibility2 = result2["ground_dew_susceptibility"]
    # One field (last_irrigated_at) is still missing, so the assessment stays limited.
    assert susceptibility2["assessment_limited"] is True
    assert susceptibility2["missing_fields"] == ["last_irrigated_at"]

    complete = make_ground("g3", characteristics=_full_characteristics(
        open_sky_exposure="enclosed",
        irrigation_status="not_irrigated",
        last_irrigated_at=datetime(2026, 12, 1, tzinfo=UTC),
    ))
    # last_irrigated_at being reported is itself a cautious indicator by design.
    service3, _ = _service_with_series([complete], {})
    susceptibility3 = service3.assess_ground(complete, hours=24, now=FIXED_NOW)["ground_dew_susceptibility"]
    assert susceptibility3["assessment_limited"] is False
    assert susceptibility3["status"] == "qualitative_assessment_available"
    assert susceptibility3["screening_level"] == "cautious_indicators_present"
    assert susceptibility3["confidence"]["level"] == "medium"
    assert susceptibility3["numerical_score"] is None


def test_context_dependent_factors_do_not_change_screening_level():
    base = _full_characteristics(
        open_sky_exposure="enclosed",
        irrigation_status="not_irrigated",
        last_irrigated_at=datetime(2026, 12, 1, tzinfo=UTC),
    )
    changed = dict(
        base,
        grass_type="ryegrass",
        grass_density="dense",
        surface_type="artificial",
        ground_elevation_m=1800.0,
        building_density="high",
        tree_cover="dense",
        shade_level="heavy",
        wind_exposure="sheltered",
        soil_type="clay",
        soil_drainage="poor",
    )
    ground_a = make_ground("g1", characteristics=base)
    ground_b = make_ground("g2", characteristics=changed)
    service, _ = _service_with_series([ground_a, ground_b], {})
    result_a = service.assess_ground(ground_a, now=FIXED_NOW)
    result_b = service.assess_ground(ground_b, now=FIXED_NOW)
    assert result_a["ground_dew_susceptibility"]["screening_level"] == "cautious_indicators_present"
    assert result_b["ground_dew_susceptibility"]["screening_level"] == "cautious_indicators_present"
    # Factors still expose the reported values without changing the screening rule.
    values = {item["field"]: item["value"] for item in result_b["ground_dew_susceptibility"]["factors"]}
    assert values["grass_type"] == "ryegrass"
    assert values["soil_drainage"] == "poor"


def test_identical_evidence_produces_identical_assessments():
    characteristics = _full_characteristics()
    ground_a = make_ground("g-a", ground_name="Ground A", characteristics=characteristics)
    ground_b = make_ground("g-b", ground_name="Ground B", characteristics=characteristics)
    now = FIXED_NOW
    series_a = make_series(ground_a, **_weather_kwargs(humidity=92.0, hours=4))
    series_b = make_series(ground_b, **_weather_kwargs(humidity=92.0, hours=4))
    service, _ = _service_with_series([ground_a, ground_b], {"g-a": series_a, "g-b": series_b})
    result_a = service.assess_ground(ground_a, hours=4, now=now)
    result_b = service.assess_ground(ground_b, hours=4, now=now)
    assert result_a["regional_dew_potential"] == result_b["regional_dew_potential"]
    assert result_a["ground_dew_susceptibility"] == result_b["ground_dew_susceptibility"]
    assert result_a["ground_moisture"] == result_b["ground_moisture"]
    assert result_a["confidence"] == result_b["confidence"]
    assert result_a["ground_characteristics"]["values"] == result_b["ground_characteristics"]["values"]


def test_different_characteristics_change_only_ground_susceptibility():
    ground_a = make_ground("g-a", characteristics=_full_characteristics())
    ground_b = make_ground(
        "g-b",
        characteristics=_full_characteristics(open_sky_exposure="enclosed", grass_type="ryegrass"),
    )
    series_a = make_series(ground_a, **_weather_kwargs(humidity=60.0, dew_point=10.0, hours=3))
    series_b = make_series(ground_b, **_weather_kwargs(humidity=60.0, dew_point=10.0, hours=3))
    service, _ = _service_with_series([ground_a, ground_b], {"g-a": series_a, "g-b": series_b})
    result_a = service.assess_ground(ground_a, hours=3, now=FIXED_NOW)
    result_b = service.assess_ground(ground_b, hours=3, now=FIXED_NOW)
    assert result_a["regional_dew_potential"] == result_b["regional_dew_potential"]
    assert result_a["ground_dew_susceptibility"] != result_b["ground_dew_susceptibility"]
    assert result_a["ground_moisture"] == result_b["ground_moisture"]


# --------------------------------------------------------------------------- comparison
def test_same_city_microclimate_comparison_shares_regional_weather_without_scores():
    ground_a = make_ground("g-a", ground_name="Alpha", city="Bengaluru", characteristics=_full_characteristics())
    ground_b = make_ground(
        "g-b",
        ground_name="Beta",
        city="Bengaluru",
        latitude=12.98,
        longitude=77.60,
        characteristics=_full_characteristics(open_sky_exposure="open", irrigation_status="irrigated"),
    )
    shared_provider = (13.0, 77.5)
    series_a = make_series(
        ground_a,
        provider_coordinates=shared_provider,
        weather_provenance={
            "source": "shared_provider_weather",
            "source_type": "modelled_forecast",
            "is_mock": False,
            "status": "available",
        },
        **_weather_kwargs(humidity=91.0, hours=4),
    )
    series_b = make_series(
        ground_b,
        provider_coordinates=shared_provider,
        weather_provenance={
            "source": "shared_provider_weather",
            "source_type": "modelled_forecast",
            "is_mock": False,
            "status": "available",
        },
        **_weather_kwargs(humidity=91.0, hours=4),
    )
    service, _ = _service_with_series(
        [ground_a, ground_b], {"g-a": series_a, "g-b": series_b}
    )
    comparison = service.compare_grounds([ground_a, ground_b], hours=4, now=FIXED_NOW)
    assert comparison["same_city"] is True
    assert comparison["cities"] == ["Bengaluru"]
    assert comparison["count"] == 2
    assert comparison["comparison_basis"] == "qualitative_evidence_only"
    assert "ranking" not in comparison
    assert comparison["numerical_score_policy"]["status"] == "deferred_until_validated"

    groups = comparison["shared_regional_weather_groups"]
    assert len(groups) == 1
    group = groups[0]
    assert group["shared_regional_weather"] is True
    assert group["regional_weather_available"] is True
    assert group["weather_values_identical"] is True
    assert group["ground_ids"] == ["g-a", "g-b"]
    assert group["provider_grid"]["provider_latitude"] == 13.0
    assert group["provider_grid"]["provider_longitude"] == 77.5
    assert group["regional_weather_source"] == "shared_provider_weather"

    by_id = {item["ground_id"]: item for item in comparison["grounds"]}
    assert by_id["g-a"]["shares_regional_weather_with"] == ["g-b"]
    assert by_id["g-b"]["shares_regional_weather_with"] == ["g-a"]
    assert by_id["g-a"]["weather_group_key"] == by_id["g-b"]["weather_group_key"]
    # Regional screening results are identical; only per-request ground coordinates in provenance differ.
    for key in (
        "available",
        "screening_level",
        "screening_label",
        "summary",
        "hours_evaluated",
        "near_saturation_hours",
        "elevated_hours",
        "low_hours",
        "indeterminate_hours",
        "thresholds",
        "source",
        "source_type",
        "is_mock",
        "fetched_at",
    ):
        assert by_id["g-a"]["regional_dew_potential"][key] == by_id["g-b"]["regional_dew_potential"][key]
    assert "hourly" not in by_id["g-a"]["regional_dew_potential"]
    assert by_id["g-a"]["ground_dew_susceptibility"] != by_id["g-b"]["ground_dew_susceptibility"]
    assert by_id["g-a"]["ground_moisture"]["measured"] is False
    assert by_id["g-b"]["ground_moisture"]["measured"] is False
    assert by_id["g-a"]["numerical_score"] is None
    assert by_id["g-b"]["numerical_score"] is None
    assert by_id["g-a"]["missing_information"]["ground_characteristics"] == []
    assert any("not been measured" in note for note in by_id["g-a"]["missing_information"]["ground_moisture_measurements"])
    assert by_id["g-a"]["confidence"]["regional_dew_potential"]["level"] == "medium"


def test_comparison_does_not_mark_different_or_missing_weather_as_shared():
    ground_a = make_ground("g-a", ground_name="Alpha")
    ground_b = make_ground("g-b", ground_name="Beta")
    series_a = make_series(ground_a, **_weather_kwargs(hours=2))
    series_b = make_series(ground_b, **_weather_kwargs(hours=2))
    service, _ = _service_with_series([ground_a, ground_b], {"g-a": series_a})
    comparison = service.compare_grounds([ground_a, ground_b], hours=2, now=FIXED_NOW)
    groups = comparison["shared_regional_weather_groups"]
    assert len(groups) == 2
    assert all(group["shared_regional_weather"] is False for group in groups)
    by_id = {item["ground_id"]: item for item in comparison["grounds"]}
    assert by_id["g-a"]["ground_dew_susceptibility"]["assessment_limited"] is True
    assert by_id["g-b"]["regional_dew_potential"]["available"] is False
    assert by_id["g-b"]["shares_regional_weather_with"] == []
    assert by_id["g-a"]["shares_regional_weather_with"] == []
    assert len(by_id["g-a"]["missing_information"]["ground_characteristics"]) == len(CHARACTERISTIC_FIELDS)
    assert by_id["g-a"]["missing_information"]["regional_weather"] == []


# --------------------------------------------------------------------------- API
@pytest.fixture
def api_client():
    settings = Settings(
        _env_file=None,
        mock_mode=True,
        auto_seed_mock=False,
        storage_backend="memory",
        log_level="CRITICAL",
    )
    application = create_app(settings)
    with TestClient(application) as client:
        yield client


def _register(client, payload):
    response = client.post("/grounds", json=payload)
    assert response.status_code == 201, response.text
    return response.json()["data"]


def test_microclimate_endpoint_and_compare_route(api_client):
    ground_a = _register(
        api_client,
        {
            "ground_id": "micro-a",
            "ground_name": "Micro A",
            "city": "Bengaluru",
            "latitude": 12.9716,
            "longitude": 77.5946,
            "address": "Demo address",
            "open_sky_exposure": "open",
            "grass_type": " Bermuda ",
        },
    )
    assert ground_a["ground_id"] == "micro-a"
    assert ground_a["grass_type"] == "Bermuda"
    assert ground_a["open_sky_exposure"] == "open"
    _register(
        api_client,
        {
            "ground_id": "micro-b",
            "ground_name": "Micro B",
            "city": "Bengaluru",
            "latitude": 12.9720,
            "longitude": 77.5950,
            "address": "Demo address",
            "grass_type": "Ryegrass",
        },
    )

    response = api_client.get("/microclimate/micro-a")
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["meta"]["data_mode"] == "mock"
    data = payload["data"]
    assert data["ground"]["ground_id"] == "micro-a"
    assert set(
        ["regional_dew_potential", "ground_dew_susceptibility", "ground_moisture", "ground_characteristics"]
    ).issubset(data.keys())
    assert data["ground_dew_susceptibility"]["assessment_limited"] is True
    assert "grass_type" in data["ground_dew_susceptibility"]["provided_fields"]
    assert data["ground_dew_susceptibility"]["numerical_score"] is None
    assert data["ground_moisture"]["measured"] is False
    assert data["ground_moisture"]["status"] == "not_measured"

    compare = api_client.get("/microclimate/compare", params={"ground_ids": "micro-a,micro-b"})
    assert compare.status_code == 200, compare.text
    comparison = compare.json()["data"]
    assert comparison["count"] == 2
    assert comparison["comparison_basis"] == "qualitative_evidence_only"
    assert {item["ground_id"] for item in comparison["grounds"]} == {"micro-a", "micro-b"}


def test_microclimate_compare_validation_matches_ground_compare(api_client):
    too_few = api_client.get("/microclimate/compare", params={"ground_ids": "only-one"})
    assert too_few.status_code == 400
    assert too_few.json()["error"]["code"] == "INVALID_GROUND_IDS"

    invalid = api_client.get("/microclimate/compare", params={"ground_ids": "ok-id,BAD ID"})
    assert invalid.status_code == 400
    assert invalid.json()["error"]["code"] == "INVALID_GROUND_IDS"

    _register(
        api_client,
        {
            "ground_id": "micro-1",
            "ground_name": "Micro 1",
            "city": "Bengaluru",
            "latitude": 12.9716,
            "longitude": 77.5946,
            "address": "Demo address",
        },
    )
    unknown = api_client.get("/microclimate/compare", params={"ground_ids": "micro-1,ghost"})
    assert unknown.status_code == 404
    assert unknown.json()["error"]["code"] == "GROUND_NOT_FOUND"

    missing_ground = api_client.get("/microclimate/ghost")
    assert missing_ground.status_code == 404
    assert missing_ground.json()["error"]["code"] == "GROUND_NOT_FOUND"


def test_microclimate_rejects_invalid_ground_metadata(api_client):
    response = api_client.post(
        "/grounds",
        json={
            "ground_id": "bad-meta",
            "ground_name": "Bad Meta",
            "city": "Bengaluru",
            "latitude": 12.9716,
            "longitude": 77.5946,
            "address": "Demo address",
            "open_sky_exposure": "sideways",
        },
    )
    assert response.status_code == 422


def test_air_quality_response_exposes_additive_weather_and_provenance():
    settings = Settings(
        _env_file=None,
        mock_mode=True,
        auto_seed_mock=True,
        storage_backend="memory",
        log_level="CRITICAL",
    )
    application = create_app(settings)
    with TestClient(application) as client:
        response = client.get("/air-quality/sample-ground-blr-1", params={"hours": 24})
        assert response.status_code == 200, response.text
        forecast = response.json()["data"]["forecast"]
        assert forecast["weather_available"] is True
        assert forecast["weather_provenance"]["source"] == "mock_open_meteo_synthetic"
        assert forecast["weather_provenance"]["shared_across_grounds_same_cell"] is True
        assert forecast["provider_grid"]["location_resolution"] == "provider_grid_cell"
        assert forecast["location_resolution"] == "provider_grid_cell"
        slot = forecast["slots"][0]
        for field in ("temperature_2m", "relative_humidity_2m", "dew_point_2m", "wind_speed_10m", "cloud_cover"):
            assert field in slot
            assert slot[field] is not None

        # Shared-grid sample grounds receive identical regional weather values.
        other = client.get("/air-quality/sample-ground-blr-2", params={"hours": 24})
        assert other.status_code == 200
        other_slots = other.json()["data"]["forecast"]["slots"]
        assert [
            tuple(slot[field] for field in WEATHER_FIELDS) for slot in forecast["slots"]
        ] == [tuple(slot[field] for field in WEATHER_FIELDS) for slot in other_slots]

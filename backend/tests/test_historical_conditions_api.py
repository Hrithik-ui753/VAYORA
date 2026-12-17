"""API and validation tests for historical weather and cumulative intelligence."""

from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.container import build_container
from app.main import create_app
from app.models.air_quality import ValidationStatus
from app.repositories.memory_repository import InMemoryRepository
from app.services.data_validator import DataValidator
from tests.conftest import FIXED_NOW, make_ground, make_observed, make_series


def _settings(*, auto_seed_mock: bool = False) -> Settings:
    return Settings(
        _env_file=None,
        mock_mode=True,
        auto_seed_mock=auto_seed_mock,
        storage_backend="memory",
        log_level="CRITICAL",
    )


def _weather(**overrides):
    values = {
        "temperature_2m": 24.0,
        "relative_humidity_2m": 80.0,
        "dew_point_2m": 20.0,
        "wind_speed_10m": 7.0,
        "cloud_cover": 30.0,
        "precipitation": 0.5,
        "wind_direction_10m": 180.0,
    }
    values.update(overrides)
    return values


@pytest.fixture
def api_client():
    settings = _settings()
    repo = InMemoryRepository(now_fn=lambda: FIXED_NOW)
    container = build_container(
        settings,
        repository=repo,
        forecast_provider=None,
        observed_provider=None,
        publisher=None,
        now_fn=lambda: FIXED_NOW,
    )
    ground = make_ground("hist-g1")
    repo.put_ground(ground)
    observed_at = FIXED_NOW - timedelta(hours=1)
    repo.put_observed(
        make_observed(
            ground, aqi=110.0, observed_at=observed_at, fetched_at=observed_at
        )
    )
    history_start = FIXED_NOW - timedelta(hours=3)
    repo.put_forecast_series(
        make_series(
            ground,
            start=history_start,
            hours=3,
            fetched_at=history_start - timedelta(hours=1),
            weather=_weather(),
        ),
        expires_at=1790000000,
    )
    repo.put_forecast_series(
        make_series(
            ground,
            start=FIXED_NOW,
            hours=24,
            fetched_at=FIXED_NOW,
            weather=_weather(temperature_2m=31.0),
        ),
        expires_at=1790000000,
    )
    application = create_app(settings, container=container)
    with TestClient(application) as client:
        yield client, repo


def test_historical_conditions_endpoint_returns_all_sections(api_client):
    client, _ = api_client
    response = client.get(
        "/historical-conditions/hist-g1", params={"practice_horizon_hours": 24}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"data", "meta"}
    assert body["meta"]["data_mode"] == "mock"
    data = body["data"]
    assert data["ground"]["ground_id"] == "hist-g1"
    assert data["windows"] == ["24h", "3d", "7d", "14d", "30d"]
    assert data["practice_horizon_hours"] == 24
    for key in (
        "historical_data",
        "air_quality_trend",
        "dew_and_ground_moisture",
        "heat_persistence",
        "cricket_practice_impact",
        "data_quality",
        "provenance",
        "notes",
    ):
        assert key in data
    assert data["historical_data"]["windows"]["24h"]["forecast_snapshots"]["covered_hours"] == 3
    assert data["provenance"]["observations"]["record_count"] >= 1
    assert data["provenance"]["forecast_snapshots"]["raw_record_count"] >= 3
    assert data["data_quality"]["confidence"]["level"] in (
        "unknown",
        "low",
        "medium",
        "high",
    )
    assert data["cricket_practice_impact"]["batting"]["experimental"] is True
    assert data["cricket_practice_impact"]["batting"]["heuristic"] is True
    assert data["dew_and_ground_moisture"]["actual_ground_moisture"]["measured"] is False
    assert data["heat_persistence"]["official_heat_index"] is None


def test_historical_conditions_validation_and_openapi(api_client):
    client, _ = api_client
    missing = client.get("/historical-conditions/ghost-ground")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "GROUND_NOT_FOUND"

    for value in (0, 49, -1, "abc"):
        invalid = client.get(
            "/historical-conditions/hist-g1", params={"practice_horizon_hours": value}
        )
        assert invalid.status_code == 422
        assert invalid.json()["error"]["code"] == "VALIDATION_ERROR"

    bad_id = client.get("/historical-conditions/BAD ID")
    assert bad_id.status_code == 422

    schema = client.get("/openapi.json")
    assert schema.status_code == 200
    path = schema.json()["paths"]["/historical-conditions/{ground_id}"]
    assert "get" in path
    params = {item["name"] for item in path["get"]["parameters"]}
    assert {"ground_id", "practice_horizon_hours"} <= params


def test_historical_conditions_endpoint_works_with_mock_seeded_data():
    settings = _settings(auto_seed_mock=True)
    application = create_app(settings)
    with TestClient(application) as client:
        response = client.get(
            "/historical-conditions/sample-ground-blr-1",
            params={"practice_horizon_hours": 24},
        )
        assert response.status_code == 200, response.text
        data = response.json()["data"]
        assert data["windows"] == ["24h", "3d", "7d", "14d", "30d"]
        current = data["dew_and_ground_moisture"]["regional_atmospheric_dew_potential"][
            "historical_context"
        ]["current_conditions"]
        assert current["available"] is True
        assert current["precipitation"] is not None
        assert current["wind_direction_10m"] is not None
        assert data["heat_persistence"]["expected_practice_period"]["available"] is True
        assert data["provenance"]["current_forecast"]["is_mock"] is True


# --------------------------------------------------------------------------- validation and storage
def test_forecast_payload_validates_optional_precipitation_and_wind_direction():
    times = ["2026-12-16T11:30", "2026-12-16T12:30", "2026-12-16T13:30"]
    payload = {
        "latitude": 13.0,
        "longitude": 77.5,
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
            "precipitation": "mm",
            "wind_direction_10m": "°",
        },
        "hourly": {
            "time": times,
            "pm2_5": [20.0, 21.0, 22.0],
            "pm10": [40.0, 41.0, 42.0],
            "ozone": [50.0, 51.0, 52.0],
            "nitrogen_dioxide": [10.0, 11.0, 12.0],
            "temperature_2m": [20.0, 21.0, 22.0],
            "relative_humidity_2m": [60.0, 61.0, 62.0],
            "dew_point_2m": [12.0, 13.0, 14.0],
            "wind_speed_10m": [5.0, 6.0, 7.0],
            "cloud_cover": [20.0, 25.0, 30.0],
            "precipitation": [1.5, None, -1.0],
            "wind_direction_10m": [180.0, 370.0, None],
        },
    }
    series = DataValidator().validate_forecast_payload(
        payload,
        ground_id="g1",
        latitude=12.97,
        longitude=77.59,
        fetched_at=FIXED_NOW,
        source="test_extended_weather",
        requested_hours=3,
        max_slots=3,
    )
    assert series.slots[0].precipitation == 1.5
    assert series.slots[0].wind_direction_10m == 180.0
    assert series.slots[0].validation_status == ValidationStatus.VALID
    assert series.slots[1].precipitation is None
    assert series.slots[1].wind_direction_10m is None
    assert series.slots[1].validation_status == ValidationStatus.PARTIALLY_VALID
    assert series.slots[2].precipitation is None
    assert series.slots[2].wind_direction_10m is None
    assert any(
        "precipitation" in warning and "negative" in warning
        for warning in series.warnings
    )
    assert any(
        "wind_direction_10m" in warning and "out-of-range" in warning
        for warning in series.warnings
    )
    assert any(
        "precipitation" in warning and "missing" in warning
        for warning in series.warnings
    )
    assert "precipitation" in series.weather_provenance["weather_fields"]
    assert "wind_direction_10m" in series.weather_provenance["weather_fields"]


def test_forecast_payload_without_extended_weather_fields_remains_valid():
    times = ["2026-12-16T11:30", "2026-12-16T12:30"]
    payload = {
        "latitude": 13.0,
        "longitude": 77.5,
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
            "pm2_5": [20.0, 21.0],
            "pm10": [40.0, 41.0],
            "ozone": [50.0, 51.0],
            "nitrogen_dioxide": [10.0, 11.0],
            "temperature_2m": [20.0, 21.0],
            "relative_humidity_2m": [60.0, 61.0],
            "dew_point_2m": [12.0, 13.0],
            "wind_speed_10m": [5.0, 6.0],
            "cloud_cover": [20.0, 25.0],
        },
    }
    series = DataValidator().validate_forecast_payload(
        payload,
        ground_id="g1",
        latitude=12.97,
        longitude=77.59,
        fetched_at=FIXED_NOW,
        source="test_core_weather",
        requested_hours=2,
        max_slots=2,
    )
    assert series.validation_status == ValidationStatus.VALID
    assert series.slots[0].precipitation is None
    assert series.slots[0].wind_direction_10m is None
    assert "precipitation" not in series.weather_provenance["weather_fields"]


def test_weather_payload_validates_extended_fields_and_keeps_missing_null():
    payload = {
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
            "precipitation": "mm",
            "wind_direction_10m": "°",
        },
        "hourly": {
            "time": ["2026-12-16T11:30", "2026-12-16T12:30"],
            "temperature_2m": [20.0, 21.0],
            "relative_humidity_2m": [60.0, 61.0],
            "dew_point_2m": [12.0, 13.0],
            "wind_speed_10m": [5.0, 6.0],
            "cloud_cover": [20.0, 25.0],
            "precipitation": [0.0, 2.5],
            "wind_direction_10m": [90.0, 360.0],
        },
    }
    weather = DataValidator().validate_weather_payload(
        payload,
        fetched_at=FIXED_NOW,
        source="test_weather_extended",
        requested_hours=2,
        max_slots=2,
        ground_latitude=12.97,
        ground_longitude=77.59,
    )
    assert weather.slots[0].precipitation == 0.0
    assert weather.slots[0].wind_direction_10m == 90.0
    assert weather.slots[1].precipitation == 2.5
    assert weather.slots[1].wind_direction_10m == 360.0
    assert weather.validation_status == ValidationStatus.VALID
    assert weather.provider_grid["location_resolution"] == "provider_grid_cell"


def test_forecast_snapshot_records_preserve_precipitation_and_wind_direction():
    repo = InMemoryRepository(now_fn=lambda: FIXED_NOW)
    ground = make_ground("snap-extended")
    series = make_series(
        ground,
        start=FIXED_NOW,
        hours=2,
        fetched_at=FIXED_NOW,
        weather={
            "temperature_2m": 20.0,
            "relative_humidity_2m": 60.0,
            "dew_point_2m": 12.0,
            "wind_speed_10m": 5.0,
            "cloud_cover": 20.0,
            "precipitation": [0.5, 2.0],
            "wind_direction_10m": [90.0, 180.0],
        },
    )
    repo.put_forecast_series(series, expires_at=1790000000)
    snapshots = repo.list_forecast_snapshots("snap-extended").items
    assert len(snapshots) == 2
    assert snapshots[0].precipitation == 0.5
    assert snapshots[0].wind_direction_10m == 90.0
    assert snapshots[1].precipitation == 2.0
    assert snapshots[1].wind_direction_10m == 180.0
    current = repo.get_forecast_series("snap-extended")
    assert current is not None
    assert current.slots[0].precipitation == 0.5
    assert current.slots[1].wind_direction_10m == 180.0

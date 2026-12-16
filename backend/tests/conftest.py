"""Shared pytest fixtures and test data factories."""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import Settings  # noqa: E402
from app.models.air_quality import ForecastSeries, ObservedAQIRecord  # noqa: E402
from app.models.ground import Ground  # noqa: E402
from app.services.data_validator import DataValidator  # noqa: E402
from app.utils.datetime_utils import floor_hour  # noqa: E402

UTC = timezone.utc
IST = timezone(timedelta(hours=5, minutes=30))
FIXED_NOW = datetime(2026, 12, 16, 6, 0, tzinfo=UTC)


def _expand(value: Any, index: int) -> Any:
    if callable(value):
        return value(index)
    if isinstance(value, (list, tuple)):
        return value[index]
    return value


def make_ground(
    ground_id: str = "g1",
    *,
    ground_name: str | None = None,
    city: str = "Bengaluru",
    latitude: float = 12.9716,
    longitude: float = 77.5946,
    nearest_monitoring_station_id: str | None = "STN-1",
) -> Ground:
    return Ground(
        ground_id=ground_id,
        ground_name=ground_name or f"Test Ground {ground_id}",
        city=city.title(),
        latitude=latitude,
        longitude=longitude,
        address="Test address",
        nearest_monitoring_station_id=nearest_monitoring_station_id,
        created_at=FIXED_NOW,
        updated_at=FIXED_NOW,
    )


def make_series(
    ground: Ground,
    *,
    start: datetime | None = None,
    hours: int = 48,
    fetched_at: datetime = FIXED_NOW,
    pm2_5: Any = 20.0,
    pm10: Any = 40.0,
    ozone: Any = 50.0,
    nitrogen_dioxide: Any = 10.0,
    is_mock: bool = False,
    source: str | None = None,
) -> ForecastSeries:
    begin = start or floor_hour(FIXED_NOW)
    times = [
        (begin + timedelta(hours=index)).astimezone(IST).strftime("%Y-%m-%dT%H:%M")
        for index in range(hours)
    ]
    payload = {
        "latitude": ground.latitude,
        "longitude": ground.longitude,
        "generationtime_ms": 0.4,
        "timezone": "Asia/Kolkata",
        "timezone_abbreviation": "IST",
        "hourly_units": {
            "time": "iso8601",
            "pm2_5": "µg/m³",
            "pm10": "µg/m³",
            "ozone": "µg/m³",
            "nitrogen_dioxide": "µg/m³",
        },
        "hourly": {
            "time": times,
            "pm2_5": [_expand(pm2_5, index) for index in range(hours)],
            "pm10": [_expand(pm10, index) for index in range(hours)],
            "ozone": [_expand(ozone, index) for index in range(hours)],
            "nitrogen_dioxide": [_expand(nitrogen_dioxide, index) for index in range(hours)],
        },
    }
    return DataValidator().validate_forecast_payload(
        payload,
        ground_id=ground.ground_id,
        latitude=ground.latitude,
        longitude=ground.longitude,
        fetched_at=fetched_at,
        source=source or ("test_mock_forecast" if is_mock else "test_open_meteo_forecast"),
        source_type="synthetic_forecast" if is_mock else "modelled_forecast",
        is_mock=is_mock,
        requested_hours=hours,
        max_slots=48,
    )


def make_observed(
    ground: Ground,
    *,
    aqi: float = 100.0,
    observed_at: datetime = FIXED_NOW,
    fetched_at: datetime = FIXED_NOW,
    distance_km: float | None = 2.0,
    is_mock: bool = False,
    valid: bool = True,
) -> ObservedAQIRecord:
    return ObservedAQIRecord(
        ground_id=ground.ground_id,
        observed_at=observed_at,
        fetched_at=fetched_at,
        station_id=ground.nearest_monitoring_station_id,
        station_name="Test Monitoring Station",
        city=ground.city,
        latitude=ground.latitude + 0.01,
        longitude=ground.longitude + 0.01,
        station_distance_km=distance_km,
        cpcb_aqi=aqi,
        pollutant_subindices={"PM2.5": min(aqi, 500.0), "PM10": max(aqi - 10.0, 0.0)},
        source="test_mock_observed" if is_mock else "test_cpcb_observed",
        source_type="synthetic_observed" if is_mock else "observed",
        is_mock=is_mock,
        warnings=["Synthetic test observation"] if is_mock else [],
    )


@pytest.fixture
def fixed_now() -> datetime:
    return FIXED_NOW


@pytest.fixture
def settings() -> Settings:
    return Settings(
        _env_file=None,
        mock_mode=True,
        storage_backend="memory",
        auto_seed_mock=False,
        log_level="CRITICAL",
    )


@pytest.fixture
def live_like_settings() -> Settings:
    return Settings(
        _env_file=None,
        mock_mode=False,
        storage_backend="memory",
        auto_seed_mock=False,
        log_level="CRITICAL",
        cpcb_enabled=False,
    )


@pytest.fixture
def ground_factory() -> Callable[..., Ground]:
    return make_ground


@pytest.fixture
def series_factory() -> Callable[..., ForecastSeries]:
    return make_series


@pytest.fixture
def observed_factory() -> Callable[..., ObservedAQIRecord]:
    return make_observed

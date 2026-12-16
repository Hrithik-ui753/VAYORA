"""Synthetic mock providers for local development and tests.

Every record created here is marked is_mock=True. It is never live data.
"""

from __future__ import annotations

import hashlib
import math
from datetime import datetime, timedelta
from typing import Callable

from app.config import Settings
from app.models.air_quality import ForecastSeries, ObservedAQIRecord, ValidationStatus
from app.models.ground import Ground
from app.services.data_validator import DataValidator
from app.services.http_client import ProviderError
from app.utils.datetime_utils import floor_hour, utc_now
from app.utils.logging import get_logger

logger = get_logger(__name__)

MOCK_FORECAST_SOURCE = "mock_open_meteo_synthetic"
MOCK_OBSERVED_SOURCE = "mock_cpcb_synthetic"


def _seed_number(text: str) -> int:
    return int(hashlib.sha256(text.encode("utf-8")).hexdigest()[:8], 16)


class MockForecastProvider:
    """Builds a smooth, deterministic synthetic 48-hour forecast for a ground."""

    def __init__(
        self,
        settings: Settings,
        *,
        validator: DataValidator | None = None,
        now_fn: Callable[[], datetime] = utc_now,
    ) -> None:
        self.settings = settings
        self.validator = validator or DataValidator(settings.default_timezone)
        self.now_fn = now_fn

    def fetch_forecast(self, ground: Ground) -> ForecastSeries:
        if not self.settings.mock_mode:
            raise ProviderError(
                "MockForecastProvider can only be used when MOCK_MODE=true.",
                provider="mock_forecast",
                category="not_configured",
                retryable=False,
            )
        now = self.now_fn()
        start = floor_hour(now)
        seed = _seed_number(ground.ground_id)
        hours = self.settings.forecast_hours

        base_pm25 = 24.0 + (seed % 22)
        base_pm10 = 55.0 + (seed % 35)
        base_ozone = 34.0 + ((seed // 7) % 18)
        base_no2 = 16.0 + ((seed // 13) % 12)

        times: list[str] = []
        pm25: list[float] = []
        pm10: list[float] = []
        ozone: list[float] = []
        no2: list[float] = []
        ist_offset = timedelta(hours=5, minutes=30)

        for index in range(hours):
            slot_utc = start + timedelta(hours=index)
            slot_local = slot_utc + ist_offset
            hour_of_day = slot_local.hour + slot_local.minute / 60.0

            # Two mild diurnal peaks: morning traffic and evening stagnation.
            traffic_peak = math.exp(-((hour_of_day - 9.0) ** 2) / 10.0)
            evening_peak = math.exp(-((hour_of_day - 20.0) ** 2) / 14.0)
            afternoon_ozone = math.exp(-((hour_of_day - 15.0) ** 2) / 18.0)
            day_variation = math.sin((index + (seed % 11)) / 9.0) * 0.12

            times.append(slot_local.strftime("%Y-%m-%dT%H:%M"))
            pm25.append(round(max(3.0, base_pm25 * (1.0 + 0.42 * evening_peak + 0.22 * traffic_peak + day_variation)), 2))
            pm10.append(round(max(6.0, base_pm10 * (1.0 + 0.28 * evening_peak + 0.16 * traffic_peak + day_variation)), 2))
            ozone.append(round(max(5.0, base_ozone * (1.0 + 0.50 * afternoon_ozone + day_variation * 0.5)), 2))
            no2.append(round(max(2.0, base_no2 * (1.0 + 0.55 * traffic_peak + 0.30 * evening_peak + day_variation)), 2))

        payload = {
            "latitude": ground.latitude,
            "longitude": ground.longitude,
            "generationtime_ms": 0.0,
            "utc_offset_seconds": 19800,
            "timezone": self.settings.default_timezone,
            "timezone_abbreviation": "IST",
            "model": "synthetic-mock-v1",
            "hourly_units": {
                "time": "iso8601",
                "pm2_5": "µg/m³",
                "pm10": "µg/m³",
                "ozone": "µg/m³",
                "nitrogen_dioxide": "µg/m³",
            },
            "hourly": {
                "time": times,
                "pm2_5": pm25,
                "pm10": pm10,
                "ozone": ozone,
                "nitrogen_dioxide": no2,
            },
        }
        series = self.validator.validate_forecast_payload(
            payload,
            ground_id=ground.ground_id,
            latitude=ground.latitude,
            longitude=ground.longitude,
            fetched_at=now,
            source=MOCK_FORECAST_SOURCE,
            source_type="synthetic_forecast",
            is_mock=True,
            requested_hours=hours,
            max_slots=hours,
        )
        logger.info(
            "mock_forecast_generated",
            extra={
                "event": "mock_forecast_generated",
                "ground_id": ground.ground_id,
                "slot_count": len(series.slots),
                "is_mock": True,
            },
        )
        return series


class MockObservedProvider:
    """Returns a synthetic CPCB-style reading only when a ground has a station id."""

    def __init__(
        self,
        settings: Settings,
        *,
        now_fn: Callable[[], datetime] = utc_now,
    ) -> None:
        self.settings = settings
        self.now_fn = now_fn

    def fetch_observed(self, ground: Ground) -> list[ObservedAQIRecord]:
        if not self.settings.mock_mode:
            raise ProviderError(
                "MockObservedProvider can only be used when MOCK_MODE=true.",
                provider="mock_observed",
                category="not_configured",
                retryable=False,
            )
        if not ground.nearest_monitoring_station_id:
            return []

        now = self.now_fn()
        seed = _seed_number(ground.ground_id + ":" + ground.nearest_monitoring_station_id)
        observed_at = floor_hour(now)
        pm25_subindex = float(52 + (seed % 46))
        pm10_subindex = float(64 + ((seed // 5) % 58))
        no2_subindex = float(30 + ((seed // 11) % 24))
        subindices = {"PM2.5": pm25_subindex, "PM10": pm10_subindex, "NO2": no2_subindex}
        station_lat = ground.latitude + 0.012 + ((seed // 17) % 5) * 0.002
        station_lon = ground.longitude - 0.010 - ((seed // 19) % 5) * 0.002
        from app.utils.datetime_utils import haversine_km

        distance = round(haversine_km(ground.latitude, ground.longitude, station_lat, station_lon), 3)

        return [
            ObservedAQIRecord(
                ground_id=ground.ground_id,
                observed_at=observed_at,
                fetched_at=now,
                station_id=ground.nearest_monitoring_station_id,
                station_name=f"Synthetic Monitoring Station for {ground.ground_name}",
                city=ground.city,
                latitude=station_lat,
                longitude=station_lon,
                station_distance_km=distance,
                cpcb_aqi=max(subindices.values()),
                pollutant_subindices=subindices,
                source=MOCK_OBSERVED_SOURCE,
                source_type="synthetic_observed",
                is_mock=True,
                validation_status=ValidationStatus.VALID,
                warnings=["Synthetic mock observation; this is not a real CPCB reading."],
            )
        ]

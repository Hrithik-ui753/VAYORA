"""Open-Meteo Air Quality forecast adapter.

Endpoint: https://air-quality-api.open-meteo.com/v1/air-quality
Data type: modelled hourly forecast, not a ground-level sensor measurement.
"""

from __future__ import annotations

from datetime import datetime
from typing import Callable

from app.config import Settings
from app.models.air_quality import ForecastSeries, ValidationStatus
from app.models.ground import Ground
from app.services.data_validator import DataValidator, PayloadValidationError
from app.services.http_client import JsonHttpClient, ProviderError
from app.utils.datetime_utils import utc_now
from app.utils.logging import get_logger

logger = get_logger(__name__)

OPEN_METEO_SOURCE = "open_meteo_air_quality_api"
OPEN_METEO_SOURCE_TYPE = "modelled_forecast"


class OpenMeteoProvider:
    def __init__(
        self,
        settings: Settings,
        *,
        http_client: JsonHttpClient | None = None,
        validator: DataValidator | None = None,
        now_fn: Callable[[], datetime] = utc_now,
    ) -> None:
        self.settings = settings
        self.validator = validator or DataValidator(settings.default_timezone)
        self.http_client = http_client or JsonHttpClient(
            timeout_seconds=settings.open_meteo_timeout_seconds,
            max_attempts=settings.http_max_attempts,
            backoff_base_seconds=settings.http_backoff_base_seconds,
            backoff_max_seconds=settings.http_backoff_max_seconds,
        )
        self.now_fn = now_fn

    def fetch_forecast(self, ground: Ground) -> ForecastSeries:
        params = {
            "latitude": ground.latitude,
            "longitude": ground.longitude,
            "hourly": "pm2_5,pm10,ozone,nitrogen_dioxide",
            "forecast_hours": self.settings.forecast_hours,
            "timezone": self.settings.default_timezone,
        }
        payload = self.http_client.get_json(
            self.settings.open_meteo_base_url,
            params=params,
            provider="open_meteo_air_quality",
        )
        requested_hours = self.settings.forecast_hours
        try:
            series = self.validator.validate_forecast_payload(
                payload,
                ground_id=ground.ground_id,
                latitude=ground.latitude,
                longitude=ground.longitude,
                fetched_at=self.now_fn(),
                source=OPEN_METEO_SOURCE,
                source_type=OPEN_METEO_SOURCE_TYPE,
                is_mock=False,
                requested_hours=requested_hours,
                max_slots=min(48, requested_hours),
            )
        except PayloadValidationError as exc:
            raise ProviderError(
                f"Open-Meteo response could not be used: {exc}",
                provider="open_meteo_air_quality",
                category="invalid_response",
                retryable=False,
            ) from exc

        if series.validation_status == ValidationStatus.INVALID or not series.slots:
            raise ProviderError(
                "Open-Meteo response contained no usable forecast slots.",
                provider="open_meteo_air_quality",
                category="invalid_response",
                retryable=False,
            )
        logger.info(
            "open_meteo_forecast_fetched",
            extra={
                "event": "open_meteo_forecast_fetched",
                "ground_id": ground.ground_id,
                "slot_count": len(series.slots),
                "validation_status": series.validation_status.value,
                "warning_count": len(series.warnings),
            },
        )
        return series

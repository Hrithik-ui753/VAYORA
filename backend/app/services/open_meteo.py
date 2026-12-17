"""Open-Meteo Air Quality forecast adapter.

Air Quality endpoint: https://air-quality-api.open-meteo.com/v1/air-quality
Weather endpoint: https://api.open-meteo.com/v1/forecast
Data type: modelled hourly forecasts, not ground-level sensor measurements.

The Air Quality API does not expose weather variables. Regional weather is
fetched separately and merged by timestamp. A weather failure never discards
the pollutant forecast; provenance records weather availability separately.
"""

from __future__ import annotations

from datetime import datetime
from typing import Callable

from app.config import Settings
from app.models.air_quality import (
    ALL_WEATHER_FIELDS,
    WEATHER_FIELDS,
    ForecastSeries,
    ValidationStatus,
    WeatherSeries,
)
from app.models.ground import Ground
from app.services.data_validator import DataValidator, PayloadValidationError
from app.services.http_client import JsonHttpClient, ProviderError
from app.utils.datetime_utils import to_iso, utc_now
from app.utils.logging import get_logger

logger = get_logger(__name__)

OPEN_METEO_SOURCE = "open_meteo_air_quality_api"
OPEN_METEO_WEATHER_SOURCE = "open_meteo_weather_api"
OPEN_METEO_SOURCE_TYPE = "modelled_forecast"
WEATHER_HOURLY_VARIABLES = ",".join(ALL_WEATHER_FIELDS)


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

        weather_series, weather_error = self._fetch_weather(ground)
        if weather_series is not None:
            self._merge_weather(series, weather_series)
        else:
            series.weather_provenance = {
                "source": OPEN_METEO_WEATHER_SOURCE,
                "source_type": OPEN_METEO_SOURCE_TYPE,
                "is_mock": False,
                "status": "unavailable",
                "reason": "weather_request_failed",
                "error": weather_error,
                "provider_grid": None,
            }
            logger.warning(
                "open_meteo_weather_unavailable",
                extra={
                    "event": "open_meteo_weather_unavailable",
                    "ground_id": ground.ground_id,
                    "error": weather_error,
                },
            )

        logger.info(
            "open_meteo_forecast_fetched",
            extra={
                "event": "open_meteo_forecast_fetched",
                "ground_id": ground.ground_id,
                "slot_count": len(series.slots),
                "validation_status": series.validation_status.value,
                "warning_count": len(series.warnings),
                "weather_status": series.weather_provenance.get("status", "unavailable"),
            },
        )
        return series

    def _fetch_weather(self, ground: Ground) -> tuple[WeatherSeries | None, str | None]:
        """Fetch optional regional weather. Failure returns (None, reason)."""
        params = {
            "latitude": ground.latitude,
            "longitude": ground.longitude,
            "hourly": WEATHER_HOURLY_VARIABLES,
            "forecast_hours": self.settings.forecast_hours,
            "timezone": self.settings.default_timezone,
        }
        requested_hours = self.settings.forecast_hours
        try:
            payload = self.http_client.get_json(
                self.settings.open_meteo_weather_base_url,
                params=params,
                provider="open_meteo_weather",
            )
            weather = self.validator.validate_weather_payload(
                payload,
                fetched_at=self.now_fn(),
                source=OPEN_METEO_WEATHER_SOURCE,
                source_type=OPEN_METEO_SOURCE_TYPE,
                is_mock=False,
                requested_hours=requested_hours,
                max_slots=min(48, requested_hours),
                ground_latitude=ground.latitude,
                ground_longitude=ground.longitude,
            )
        except ProviderError as exc:
            return None, str(exc)
        except PayloadValidationError as exc:
            return None, str(exc)
        except Exception as exc:  # noqa: BLE001 - weather must never fail pollutant storage
            logger.exception(
                "open_meteo_weather_unexpected_error",
                extra={"event": "open_meteo_weather_unexpected_error", "ground_id": ground.ground_id},
            )
            return None, f"unexpected weather error: {type(exc).__name__}"
        if weather.validation_status == ValidationStatus.INVALID or not weather.slots:
            return None, "; ".join(weather.warnings) or "weather response contained no usable slots"
        return weather, None

    @staticmethod
    def _merge_weather(series: ForecastSeries, weather: WeatherSeries) -> None:
        """Merge matched weather slots by timestamp and record separate provenance."""
        weather_by_time = {slot.forecast_at: slot for slot in weather.slots}
        matched = 0
        for slot in series.slots:
            weather_slot = weather_by_time.get(slot.forecast_at)
            if weather_slot is None:
                continue
            matched += 1
            for field in ALL_WEATHER_FIELDS:
                value = getattr(weather_slot, field)
                if value is not None:
                    setattr(slot, field, value)
        weather_times = set(weather_by_time)
        forecast_times = {slot.forecast_at for slot in series.slots}
        status = "available" if matched else "unavailable"
        provenance = {
            "source": weather.source,
            "source_type": weather.source_type,
            "is_mock": weather.is_mock,
            "fetched_at": to_iso(weather.fetched_at),
            "status": status,
            "validation_status": weather.validation_status.value,
            "provider_grid": weather.provider_grid,
            "weather_fields": list(ALL_WEATHER_FIELDS),
            "matched_slots": matched,
            "forecast_slots_without_weather": sum(
                1 for slot in series.slots if not slot.present_weather()
            ),
            "weather_slots_without_forecast": len(weather_times - forecast_times),
            "weather_warnings": list(weather.warnings),
            "hourly_units": dict(weather.hourly_units),
            "model_metadata": dict(weather.model_metadata),
        }
        if not matched:
            provenance["reason"] = "no_matching_weather_slots"
        series.weather_provenance = provenance

"""Air quality models: validation, forecast slots, series and observed records."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.utils.datetime_utils import ensure_utc

POLLUTANT_FIELDS: tuple[str, ...] = ("pm2_5", "pm10", "ozone", "nitrogen_dioxide")

POLLUTANT_LABELS: dict[str, str] = {
    "pm2_5": "PM2.5",
    "pm10": "PM10",
    "ozone": "O3",
    "nitrogen_dioxide": "NO2",
}

POLLUTANT_UNITS: dict[str, str] = {
    "pm2_5": "µg/m³",
    "pm10": "µg/m³",
    "ozone": "µg/m³",
    "nitrogen_dioxide": "µg/m³",
}


class ValidationStatus(str, Enum):
    VALID = "valid"
    PARTIALLY_VALID = "partially_valid"
    INVALID = "invalid"
    STALE = "stale"
    UNAVAILABLE = "unavailable"


class ForecastSlot(BaseModel):
    """One hourly forecast slot. Missing readings stay None; they are never set to zero."""

    forecast_at: datetime
    pm2_5: float | None = None
    pm10: float | None = None
    ozone: float | None = None
    nitrogen_dioxide: float | None = None
    validation_status: ValidationStatus = ValidationStatus.VALID
    warnings: list[str] = Field(default_factory=list)

    @field_validator("forecast_at")
    @classmethod
    def _utc(cls, value: datetime) -> datetime:
        return ensure_utc(value)

    def pollutant_map(self) -> dict[str, float | None]:
        return {field: getattr(self, field) for field in POLLUTANT_FIELDS}

    def present_pollutants(self) -> list[str]:
        return [field for field in POLLUTANT_FIELDS if getattr(self, field) is not None]


class ForecastSeries(BaseModel):
    """A normalized forecast for one ground, from a single fetch."""

    ground_id: str
    source: str
    source_type: Literal["modelled_forecast", "synthetic_forecast"]
    is_mock: bool = False
    fetched_at: datetime
    timezone: str = "Asia/Kolkata"
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    validation_status: ValidationStatus = ValidationStatus.VALID
    warnings: list[str] = Field(default_factory=list)
    hourly_units: dict[str, str] = Field(default_factory=dict)
    model_metadata: dict[str, Any] = Field(default_factory=dict)
    slots: list[ForecastSlot] = Field(default_factory=list)

    @field_validator("fetched_at")
    @classmethod
    def _utc(cls, value: datetime) -> datetime:
        return ensure_utc(value)

    def usable_slots(self) -> list[ForecastSlot]:
        result = []
        for slot in self.slots:
            if slot.validation_status == ValidationStatus.INVALID:
                continue
            if any(getattr(slot, field) is not None for field in POLLUTANT_FIELDS):
                result.append(slot)
        return result


class ForecastSlotRecord(BaseModel):
    """DynamoDB-shaped forecast record: one item per ground and forecast hour."""

    model_config = ConfigDict(extra="ignore")

    ground_id: str
    forecast_at: datetime
    pm2_5: float | None = None
    pm10: float | None = None
    ozone: float | None = None
    nitrogen_dioxide: float | None = None
    validation_status: ValidationStatus = ValidationStatus.VALID
    warnings: list[str] = Field(default_factory=list)
    source: str
    source_type: Literal["modelled_forecast", "synthetic_forecast"]
    is_mock: bool = False
    fetched_at: datetime
    timezone: str = "Asia/Kolkata"
    latitude: float
    longitude: float
    hourly_units: dict[str, str] = Field(default_factory=dict)
    model_metadata: dict[str, Any] = Field(default_factory=dict)
    series_warnings: list[str] = Field(default_factory=list)
    series_validation_status: ValidationStatus | None = None
    expires_at: int | None = None

    @field_validator("forecast_at", "fetched_at")
    @classmethod
    def _utc(cls, value: datetime) -> datetime:
        return ensure_utc(value)


def forecast_slot_records(series: ForecastSeries, expires_at: int | None = None) -> list[ForecastSlotRecord]:
    records: list[ForecastSlotRecord] = []
    for slot in series.slots:
        records.append(
            ForecastSlotRecord(
                ground_id=series.ground_id,
                forecast_at=slot.forecast_at,
                pm2_5=slot.pm2_5,
                pm10=slot.pm10,
                ozone=slot.ozone,
                nitrogen_dioxide=slot.nitrogen_dioxide,
                validation_status=slot.validation_status,
                warnings=list(slot.warnings),
                source=series.source,
                source_type=series.source_type,
                is_mock=series.is_mock,
                fetched_at=series.fetched_at,
                timezone=series.timezone,
                latitude=series.latitude,
                longitude=series.longitude,
                hourly_units=dict(series.hourly_units),
                model_metadata=dict(series.model_metadata),
                series_warnings=list(series.warnings),
                series_validation_status=series.validation_status,
                expires_at=expires_at,
            )
        )
    return records


def forecast_series_from_records(
    records: list[ForecastSlotRecord],
    series_warnings: list[str] | None = None,
    series_status: ValidationStatus | None = None,
) -> ForecastSeries | None:
    """Rebuild a series from sorted slot records. Series-level status is recomputed on retrieval."""
    if not records:
        return None
    ordered = sorted(records, key=lambda item: item.forecast_at)
    first = ordered[0]
    slots = [
        ForecastSlot(
            forecast_at=record.forecast_at,
            pm2_5=record.pm2_5,
            pm10=record.pm10,
            ozone=record.ozone,
            nitrogen_dioxide=record.nitrogen_dioxide,
            validation_status=record.validation_status,
            warnings=list(record.warnings),
        )
        for record in ordered
    ]
    if series_status is None:
        series_status = first.series_validation_status
    if series_status is None:
        any_partial = any(slot.validation_status != ValidationStatus.VALID for slot in slots)
        series_status = ValidationStatus.PARTIALLY_VALID if any_partial else ValidationStatus.VALID
    if series_warnings is None:
        series_warnings = list(first.series_warnings)
    return ForecastSeries(
        ground_id=first.ground_id,
        source=first.source,
        source_type=first.source_type,
        is_mock=first.is_mock,
        fetched_at=first.fetched_at,
        timezone=first.timezone,
        latitude=first.latitude,
        longitude=first.longitude,
        validation_status=series_status,
        warnings=list(series_warnings),
        hourly_units=dict(first.hourly_units),
        model_metadata=dict(first.model_metadata),
        slots=slots,
    )


class ForecastSnapshotRecord(BaseModel):
    """Dated forecast-run snapshot item. One record per forecast hour and run.

    Missing pollutant values stay None. Snapshots are modelled forecasts, not
    observed readings and not actual outcomes.
    """

    model_config = ConfigDict(extra="ignore")

    ground_id: str
    forecast_at: datetime
    forecast_run_at: datetime
    fetched_at: datetime
    pm2_5: float | None = None
    pm10: float | None = None
    ozone: float | None = None
    nitrogen_dioxide: float | None = None
    validation_status: ValidationStatus = ValidationStatus.VALID
    warnings: list[str] = Field(default_factory=list)
    source: str
    source_type: Literal["modelled_forecast", "synthetic_forecast"]
    is_mock: bool = False
    timezone: str = "Asia/Kolkata"
    latitude: float
    longitude: float
    hourly_units: dict[str, str] = Field(default_factory=dict)
    model_metadata: dict[str, Any] = Field(default_factory=dict)
    series_warnings: list[str] = Field(default_factory=list)
    series_validation_status: ValidationStatus | None = None
    expires_at: int | None = None

    @field_validator("forecast_at", "forecast_run_at", "fetched_at")
    @classmethod
    def _utc(cls, value: datetime) -> datetime:
        return ensure_utc(value)


def forecast_snapshot_records(
    series: ForecastSeries,
    *,
    forecast_run_at: datetime | None = None,
    expires_at: int | None = None,
) -> list[ForecastSnapshotRecord]:
    run_at = ensure_utc(forecast_run_at) if forecast_run_at is not None else ensure_utc(series.fetched_at)
    records: list[ForecastSnapshotRecord] = []
    for slot in series.slots:
        records.append(
            ForecastSnapshotRecord(
                ground_id=series.ground_id,
                forecast_at=slot.forecast_at,
                forecast_run_at=run_at,
                fetched_at=series.fetched_at,
                pm2_5=slot.pm2_5,
                pm10=slot.pm10,
                ozone=slot.ozone,
                nitrogen_dioxide=slot.nitrogen_dioxide,
                validation_status=slot.validation_status,
                warnings=list(slot.warnings),
                source=series.source,
                source_type=series.source_type,
                is_mock=series.is_mock,
                timezone=series.timezone,
                latitude=series.latitude,
                longitude=series.longitude,
                hourly_units=dict(series.hourly_units),
                model_metadata=dict(series.model_metadata),
                series_warnings=list(series.warnings),
                series_validation_status=series.validation_status,
                expires_at=expires_at,
            )
        )
    return records


class ObservedAQIRecord(BaseModel):
    """Observed monitoring-station reading on the Indian CPCB AQI scale.

    `cpcb_aqi` is derived as the maximum published pollutant sub-index for the
    station and timestamp. It is not converted to or compared with US AQI.
    """

    ground_id: str
    observed_at: datetime
    fetched_at: datetime
    station_id: str | None = None
    station_name: str
    city: str | None = None
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    station_distance_km: float | None = Field(default=None, ge=0.0)
    cpcb_aqi: float = Field(ge=0.0, le=500.0)
    pollutant_subindices: dict[str, float] = Field(default_factory=dict)
    source: str
    source_type: Literal["observed", "synthetic_observed"] = "observed"
    is_mock: bool = False
    validation_status: ValidationStatus = ValidationStatus.VALID
    warnings: list[str] = Field(default_factory=list)
    expires_at: int | None = None

    @field_validator("observed_at", "fetched_at")
    @classmethod
    def _utc(cls, value: datetime) -> datetime:
        return ensure_utc(value)

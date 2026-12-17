"""Reusable validation and normalization for forecast and observed data.

Rules:
- Missing readings stay None. They are never replaced with zero.
- Negative or non-numeric pollutant values are rejected and reported.
- Duplicate timestamps are ignored after the first valid occurrence.
- Validation status is separate from data staleness, which depends on 'now'.
"""

from __future__ import annotations

import math
from datetime import datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo

from app.models.air_quality import (
    ALL_WEATHER_FIELDS,
    EXTENDED_WEATHER_FIELDS,
    POLLUTANT_FIELDS,
    WEATHER_FIELDS,
    ForecastSeries,
    ForecastSlot,
    ValidationStatus,
    WeatherSeries,
    WeatherSlot,
)
from app.utils.datetime_utils import (
    ensure_utc,
    parse_open_meteo_local,
    to_iso,
)


class PayloadValidationError(ValueError):
    """The provider payload is structurally invalid and cannot be normalized."""


def is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def validate_coordinates(latitude: Any, longitude: Any) -> list[str]:
    issues: list[str] = []
    if not is_number(latitude) or not -90.0 <= float(latitude) <= 90.0:
        issues.append("latitude must be a number between -90 and 90")
    if not is_number(longitude) or not -180.0 <= float(longitude) <= 180.0:
        issues.append("longitude must be a number between -180 and 180")
    return issues


def provider_grid_metadata(
    payload: dict[str, Any], *, latitude: float, longitude: float
) -> dict[str, Any]:
    """Preserve the provider grid-cell location and the requested ground coordinates."""
    raw_lat = payload.get("latitude")
    raw_lon = payload.get("longitude")
    coordinates_valid = not validate_coordinates(raw_lat, raw_lon)
    raw_elevation = payload.get("elevation")
    provider_elevation = float(raw_elevation) if is_number(raw_elevation) else None
    return {
        "location_resolution": (
            "provider_grid_cell" if coordinates_valid else "requested_coordinates_only"
        ),
        "provider_latitude": float(raw_lat) if coordinates_valid else None,
        "provider_longitude": float(raw_lon) if coordinates_valid else None,
        "provider_elevation_m": provider_elevation,
        "requested_ground_latitude": float(latitude),
        "requested_ground_longitude": float(longitude),
        "note": (
            "Provider grid-cell coordinates and elevation, where returned. "
            "Regional model output, not a ground-level measurement."
        ),
    }


def _weather_value_problem(field: str, numeric: float) -> str | None:
    """Validate a regional weather value without rejecting valid negative temperatures."""
    if field in ("relative_humidity_2m", "cloud_cover") and not 0.0 <= numeric <= 100.0:
        return "out_of_range"
    if field == "wind_direction_10m" and not 0.0 <= numeric <= 360.0:
        return "out_of_range"
    if field in ("wind_speed_10m", "precipitation") and numeric < 0.0:
        return "negative"
    return None


class DataValidator:
    def __init__(self, timezone_name: str = "Asia/Kolkata") -> None:
        self.timezone_name = timezone_name
        self.tz = ZoneInfo(timezone_name)

    # ------------------------------------------------------------------ forecast
    def validate_forecast_payload(
        self,
        payload: Any,
        *,
        ground_id: str,
        latitude: float,
        longitude: float,
        fetched_at: datetime,
        source: str,
        source_type: Literal["modelled_forecast", "synthetic_forecast"] = "modelled_forecast",
        is_mock: bool = False,
        requested_hours: int = 48,
        max_slots: int = 48,
        weather_provenance: dict[str, Any] | None = None,
    ) -> ForecastSeries:
        if not isinstance(payload, dict):
            raise PayloadValidationError("Provider response must be a JSON object.")

        hourly = payload.get("hourly")
        if not isinstance(hourly, dict):
            raise PayloadValidationError("Provider response is missing the 'hourly' object.")

        times = hourly.get("time")
        if not isinstance(times, list) or not times:
            raise PayloadValidationError("Provider response is missing the hourly 'time' list.")

        warnings: list[str] = []
        coordinate_issues = validate_coordinates(payload.get("latitude"), payload.get("longitude"))
        if coordinate_issues and ("latitude" in payload or "longitude" in payload):
            warnings.append(
                "Provider response coordinates were missing or invalid; registered ground coordinates are used."
            )

        # Weather fields are optional. When no weather key is present the pollutant-only
        # contract and its warnings/status remain byte-for-byte unchanged. Extended
        # weather fields (precipitation, wind direction) are validated only when present
        # so older payloads and stored snapshots remain valid.
        weather_present = any(field in hourly for field in ALL_WEATHER_FIELDS)
        extended_present = [field for field in EXTENDED_WEATHER_FIELDS if field in hourly]

        raw_lists: dict[str, list[Any] | None] = {}
        for field in POLLUTANT_FIELDS:
            values = hourly.get(field)
            if isinstance(values, list):
                raw_lists[field] = values
            else:
                raw_lists[field] = None
                warnings.append(f"{field}: field is missing or not a list; all values are treated as missing.")

        if weather_present:
            for field in WEATHER_FIELDS:
                values = hourly.get(field)
                if isinstance(values, list):
                    raw_lists[field] = values
                else:
                    raw_lists[field] = None
                    warnings.append(
                        f"{field}: field is missing or not a list; all values are treated as missing."
                    )
            for field in extended_present:
                values = hourly.get(field)
                if isinstance(values, list):
                    raw_lists[field] = values
                else:
                    raw_lists[field] = None
                    warnings.append(
                        f"{field}: field is missing or not a list; all values are treated as missing."
                    )

        counts: dict[str, dict[str, int]] = {
            field: {"missing": 0, "negative": 0, "unexpected_type": 0} for field in POLLUTANT_FIELDS
        }
        weather_counts: dict[str, dict[str, int]] = {
            field: {"missing": 0, "out_of_range": 0, "negative": 0, "unexpected_type": 0}
            for field in ALL_WEATHER_FIELDS
        }
        if isinstance(payload.get("hourly_units"), dict):
            hourly_units = {str(key): str(value) for key, value in payload["hourly_units"].items()}
        else:
            hourly_units = {}

        slots: list[ForecastSlot] = []
        seen_timestamps: set[datetime] = set()
        skipped_invalid_timestamp = 0
        skipped_empty = 0

        for index, raw_time in enumerate(times):
            raw_label = raw_time if isinstance(raw_time, str) and raw_time.strip() else f"index {index}"
            try:
                forecast_at = parse_open_meteo_local(raw_time, self.tz)  # type: ignore[arg-type]
            except (TypeError, ValueError):
                skipped_invalid_timestamp += 1
                warnings.append(f"Hourly timestamp at {raw_label} is missing or invalid; slot skipped.")
                continue

            if forecast_at in seen_timestamps:
                warnings.append(f"Duplicate forecast timestamp {to_iso(forecast_at)}; later duplicate ignored.")
                continue
            seen_timestamps.add(forecast_at)

            values: dict[str, float | None] = {}
            slot_warnings: list[str] = []
            for field in POLLUTANT_FIELDS:
                values_list = raw_lists[field]
                if values_list is None:
                    values[field] = None
                    slot_warnings.append(f"{field}: missing value")
                    continue

                if index >= len(values_list):
                    values[field] = None
                    counts[field]["missing"] += 1
                    slot_warnings.append(f"{field}: missing value")
                    continue

                raw_value = values_list[index]
                if raw_value is None:
                    values[field] = None
                    counts[field]["missing"] += 1
                    slot_warnings.append(f"{field}: missing value")
                    continue
                if not is_number(raw_value):
                    values[field] = None
                    counts[field]["unexpected_type"] += 1
                    slot_warnings.append(f"{field}: unexpected value type; value ignored")
                    continue
                numeric = float(raw_value)
                if numeric < 0.0:
                    values[field] = None
                    counts[field]["negative"] += 1
                    slot_warnings.append(f"{field}: negative value ignored")
                    continue
                values[field] = numeric

            if weather_present:
                for field in [*WEATHER_FIELDS, *extended_present]:
                    values_list = raw_lists[field]
                    if values_list is None:
                        values[field] = None
                        slot_warnings.append(f"{field}: missing value")
                        continue
                    if index >= len(values_list):
                        values[field] = None
                        weather_counts[field]["missing"] += 1
                        slot_warnings.append(f"{field}: missing value")
                        continue
                    raw_value = values_list[index]
                    if raw_value is None:
                        values[field] = None
                        weather_counts[field]["missing"] += 1
                        slot_warnings.append(f"{field}: missing value")
                        continue
                    if not is_number(raw_value):
                        values[field] = None
                        weather_counts[field]["unexpected_type"] += 1
                        slot_warnings.append(f"{field}: unexpected value type; value ignored")
                        continue
                    numeric = float(raw_value)
                    problem = _weather_value_problem(field, numeric)
                    if problem is not None:
                        values[field] = None
                        weather_counts[field][problem] += 1
                        slot_warnings.append(f"{field}: {problem.replace('_', ' ')} value ignored")
                        continue
                    values[field] = numeric

            if all(value is None for value in values.values()):
                skipped_empty += 1
                continue

            if weather_present:
                complete = all(values.get(field) is not None for field in WEATHER_FIELDS) and all(
                    values.get(field) is not None for field in extended_present
                )
            else:
                complete = all(values[field] is not None for field in POLLUTANT_FIELDS)
            slots.append(
                ForecastSlot(
                    forecast_at=forecast_at,
                    **values,
                    validation_status=ValidationStatus.VALID if complete else ValidationStatus.PARTIALLY_VALID,
                    warnings=slot_warnings,
                )
            )

        for field in POLLUTANT_FIELDS:
            if raw_lists[field] is None:
                # The whole field is absent. Keep counts out of the summary; one warning is enough.
                continue
            if counts[field]["missing"]:
                warnings.append(
                    f"{field}: {counts[field]['missing']} missing value(s) kept as missing; zero was not substituted."
                )
            if counts[field]["negative"]:
                warnings.append(
                    f"{field}: {counts[field]['negative']} negative value(s) ignored; zero was not substituted."
                )
            if counts[field]["unexpected_type"]:
                warnings.append(
                    f"{field}: {counts[field]['unexpected_type']} value(s) had an unexpected type and were ignored."
                )

        if weather_present:
            for field in [*WEATHER_FIELDS, *extended_present]:
                if raw_lists.get(field) is None:
                    continue
                if weather_counts[field]["missing"]:
                    warnings.append(
                        f"{field}: {weather_counts[field]['missing']} missing value(s) kept as missing; zero was not substituted."
                    )
                if weather_counts[field]["out_of_range"]:
                    warnings.append(
                        f"{field}: {weather_counts[field]['out_of_range']} out-of-range value(s) ignored; zero was not substituted."
                    )
                if weather_counts[field]["negative"]:
                    warnings.append(
                        f"{field}: {weather_counts[field]['negative']} negative value(s) ignored; zero was not substituted."
                    )
                if weather_counts[field]["unexpected_type"]:
                    warnings.append(
                        f"{field}: {weather_counts[field]['unexpected_type']} value(s) had an unexpected type and were ignored."
                    )

        if skipped_empty:
            if weather_present:
                warnings.append(f"{skipped_empty} hourly slot(s) had no usable forecast values and were omitted.")
            else:
                warnings.append(f"{skipped_empty} hourly slot(s) had no usable pollutant values and were omitted.")
        if skipped_invalid_timestamp and not any("timestamp" in item for item in warnings):
            warnings.append(f"{skipped_invalid_timestamp} hourly timestamp(s) were invalid and skipped.")

        slots.sort(key=lambda slot: slot.forecast_at)
        if len(slots) > max_slots:
            warnings.append(f"Forecast returned {len(slots)} usable slots; only the first {max_slots} were kept.")
            slots = slots[:max_slots]

        if not slots:
            warnings.append("No usable forecast slots were found.")
        elif len(slots) < requested_hours:
            warnings.append(f"Forecast covers {len(slots)} of {requested_hours} requested hours.")

        if not slots:
            status = ValidationStatus.INVALID
        elif warnings:
            status = ValidationStatus.PARTIALLY_VALID
        else:
            status = ValidationStatus.VALID

        allowed_metadata_keys = (
            "generationtime_ms",
            "utc_offset_seconds",
            "timezone",
            "timezone_abbreviation",
            "elevation",
            "model",
            "models",
        )
        metadata = {
            key: payload[key]
            for key in allowed_metadata_keys
            if key in payload and isinstance(payload[key], (str, int, float, list, dict, bool))
        }
        metadata["model_metadata_available"] = any(key in metadata for key in ("model", "models"))

        provenance: dict[str, Any] = {}
        if weather_present:
            fetched_iso = to_iso(ensure_utc(fetched_at))
            grid = provider_grid_metadata(payload, latitude=float(latitude), longitude=float(longitude))
            provenance = dict(weather_provenance or {})
            provenance.setdefault("source", source)
            provenance.setdefault("source_type", source_type)
            provenance.setdefault("is_mock", is_mock)
            provenance.setdefault("fetched_at", fetched_iso)
            provenance.setdefault("provider_grid", grid)
            provenance.setdefault("weather_fields", [field for field in ALL_WEATHER_FIELDS if field in hourly])

        return ForecastSeries(
            ground_id=ground_id,
            source=source,
            source_type=source_type,
            is_mock=is_mock,
            fetched_at=ensure_utc(fetched_at),
            timezone=self.timezone_name,
            latitude=float(latitude),
            longitude=float(longitude),
            validation_status=status,
            warnings=warnings,
            hourly_units=hourly_units,
            model_metadata=metadata,
            weather_provenance=provenance,
            slots=slots,
        )

    # ------------------------------------------------------------------ weather
    def validate_weather_payload(
        self,
        payload: Any,
        *,
        fetched_at: datetime,
        source: str,
        source_type: Literal["modelled_forecast", "synthetic_forecast"] = "modelled_forecast",
        is_mock: bool = False,
        requested_hours: int = 48,
        max_slots: int = 48,
        ground_latitude: float | None = None,
        ground_longitude: float | None = None,
    ) -> WeatherSeries:
        """Validate a separate regional weather forecast payload.

        Weather is provider-grid model output, never a ground measurement. Missing
        values stay None; negative temperatures are valid; humidity/cloud must be
        within 0-100 and wind speed must be non-negative.
        """
        if not isinstance(payload, dict):
            raise PayloadValidationError("Weather provider response must be a JSON object.")

        hourly = payload.get("hourly")
        if not isinstance(hourly, dict):
            raise PayloadValidationError("Weather provider response is missing the 'hourly' object.")

        times = hourly.get("time")
        if not isinstance(times, list) or not times:
            raise PayloadValidationError("Weather provider response is missing the hourly 'time' list.")

        warnings: list[str] = []
        coordinate_issues = validate_coordinates(payload.get("latitude"), payload.get("longitude"))
        if coordinate_issues and ("latitude" in payload or "longitude" in payload):
            warnings.append(
                "Weather provider response coordinates were missing or invalid; fallback coordinates are used."
            )

        requested_lat = float(ground_latitude) if ground_latitude is not None else None
        requested_lon = float(ground_longitude) if ground_longitude is not None else None
        if not coordinate_issues:
            resolved_lat = float(payload["latitude"])
            resolved_lon = float(payload["longitude"])
        elif requested_lat is not None and requested_lon is not None:
            resolved_lat = requested_lat
            resolved_lon = requested_lon
        else:
            raise PayloadValidationError(
                "Weather provider response has no valid coordinates to resolve the grid cell."
            )

        extended_present = [field for field in EXTENDED_WEATHER_FIELDS if field in hourly]
        raw_lists: dict[str, list[Any] | None] = {}
        for field in WEATHER_FIELDS:
            values = hourly.get(field)
            if isinstance(values, list):
                raw_lists[field] = values
            else:
                raw_lists[field] = None
                warnings.append(
                    f"{field}: field is missing or not a list; all values are treated as missing."
                )
        for field in extended_present:
            values = hourly.get(field)
            if isinstance(values, list):
                raw_lists[field] = values
            else:
                raw_lists[field] = None
                warnings.append(
                    f"{field}: field is missing or not a list; all values are treated as missing."
                )

        counts: dict[str, dict[str, int]] = {
            field: {"missing": 0, "out_of_range": 0, "negative": 0, "unexpected_type": 0}
            for field in ALL_WEATHER_FIELDS
        }
        if isinstance(payload.get("hourly_units"), dict):
            hourly_units = {str(key): str(value) for key, value in payload["hourly_units"].items()}
        else:
            hourly_units = {}

        slots: list[WeatherSlot] = []
        seen_timestamps: set[datetime] = set()
        skipped_invalid_timestamp = 0
        skipped_empty = 0

        for index, raw_time in enumerate(times):
            raw_label = raw_time if isinstance(raw_time, str) and raw_time.strip() else f"index {index}"
            try:
                forecast_at = parse_open_meteo_local(raw_time, self.tz)  # type: ignore[arg-type]
            except (TypeError, ValueError):
                skipped_invalid_timestamp += 1
                warnings.append(f"Weather hourly timestamp at {raw_label} is missing or invalid; slot skipped.")
                continue

            if forecast_at in seen_timestamps:
                warnings.append(f"Duplicate weather timestamp {to_iso(forecast_at)}; later duplicate ignored.")
                continue
            seen_timestamps.add(forecast_at)

            values: dict[str, float | None] = {}
            slot_warnings: list[str] = []
            for field in [*WEATHER_FIELDS, *extended_present]:
                values_list = raw_lists[field]
                if values_list is None:
                    values[field] = None
                    slot_warnings.append(f"{field}: missing value")
                    continue
                if index >= len(values_list):
                    values[field] = None
                    counts[field]["missing"] += 1
                    slot_warnings.append(f"{field}: missing value")
                    continue
                raw_value = values_list[index]
                if raw_value is None:
                    values[field] = None
                    counts[field]["missing"] += 1
                    slot_warnings.append(f"{field}: missing value")
                    continue
                if not is_number(raw_value):
                    values[field] = None
                    counts[field]["unexpected_type"] += 1
                    slot_warnings.append(f"{field}: unexpected value type; value ignored")
                    continue
                numeric = float(raw_value)
                problem = _weather_value_problem(field, numeric)
                if problem is not None:
                    values[field] = None
                    counts[field][problem] += 1
                    slot_warnings.append(f"{field}: {problem.replace('_', ' ')} value ignored")
                    continue
                values[field] = numeric

            if all(value is None for value in values.values()):
                skipped_empty += 1
                continue

            complete = all(values.get(field) is not None for field in WEATHER_FIELDS) and all(
                values.get(field) is not None for field in extended_present
            )
            slots.append(
                WeatherSlot(
                    forecast_at=forecast_at,
                    **values,
                    validation_status=ValidationStatus.VALID if complete else ValidationStatus.PARTIALLY_VALID,
                    warnings=slot_warnings,
                )
            )

        for field in [*WEATHER_FIELDS, *extended_present]:
            if raw_lists.get(field) is None:
                continue
            if counts[field]["missing"]:
                warnings.append(
                    f"weather {field}: {counts[field]['missing']} missing value(s) kept as missing; zero was not substituted."
                )
            if counts[field]["out_of_range"]:
                warnings.append(
                    f"weather {field}: {counts[field]['out_of_range']} out-of-range value(s) ignored; zero was not substituted."
                )
            if counts[field]["negative"]:
                warnings.append(
                    f"weather {field}: {counts[field]['negative']} negative value(s) ignored; zero was not substituted."
                )
            if counts[field]["unexpected_type"]:
                warnings.append(
                    f"weather {field}: {counts[field]['unexpected_type']} value(s) had an unexpected type and were ignored."
                )

        if skipped_empty:
            warnings.append(f"{skipped_empty} hourly weather slot(s) had no usable values and were omitted.")
        if skipped_invalid_timestamp and not any("timestamp" in item for item in warnings):
            warnings.append(f"{skipped_invalid_timestamp} hourly weather timestamp(s) were invalid and skipped.")

        slots.sort(key=lambda slot: slot.forecast_at)
        if len(slots) > max_slots:
            warnings.append(f"Forecast returned {len(slots)} usable weather slots; only the first {max_slots} were kept.")
            slots = slots[:max_slots]

        if not slots:
            warnings.append("No usable weather slots were found.")
        elif len(slots) < requested_hours:
            warnings.append(f"Regional weather covers {len(slots)} of {requested_hours} requested hours.")

        if not slots:
            status = ValidationStatus.INVALID
        elif warnings:
            status = ValidationStatus.PARTIALLY_VALID
        else:
            status = ValidationStatus.VALID

        allowed_metadata_keys = (
            "generationtime_ms",
            "utc_offset_seconds",
            "timezone",
            "timezone_abbreviation",
            "elevation",
            "model",
            "models",
        )
        metadata = {
            key: payload[key]
            for key in allowed_metadata_keys
            if key in payload and isinstance(payload[key], (str, int, float, list, dict, bool))
        }
        metadata["model_metadata_available"] = any(key in metadata for key in ("model", "models"))

        grid_request_lat = requested_lat if requested_lat is not None else resolved_lat
        grid_request_lon = requested_lon if requested_lon is not None else resolved_lon
        grid = provider_grid_metadata(payload, latitude=grid_request_lat, longitude=grid_request_lon)
        fetched_iso = to_iso(ensure_utc(fetched_at))
        provenance = {
            "source": source,
            "source_type": source_type,
            "is_mock": is_mock,
            "fetched_at": fetched_iso,
            "provider_grid": grid,
            "weather_fields": [field for field in ALL_WEATHER_FIELDS if field in hourly],
        }

        return WeatherSeries(
            source=source,
            source_type=source_type,
            is_mock=is_mock,
            fetched_at=ensure_utc(fetched_at),
            timezone=self.timezone_name,
            latitude=resolved_lat,
            longitude=resolved_lon,
            provider_grid=grid,
            validation_status=status,
            warnings=warnings,
            hourly_units=hourly_units,
            model_metadata=metadata,
            slots=slots,
        )

    # ------------------------------------------------------------------ observed
    @staticmethod
    def validate_observed_value(value: Any) -> tuple[float | None, str | None]:
        """Validate a CPCB/OGD published value (which arrives as a string or number).

        Returns (value, reason). Reason is one of: missing, negative, unexpected_type,
        out_of_range. Values above 500 are outside the CPCB AQI scale and are rejected.
        """
        if value is None:
            return None, "missing"
        if isinstance(value, bool):
            return None, "unexpected_type"
        if isinstance(value, str):
            text = value.strip()
            if not text:
                return None, "missing"
            try:
                numeric = float(text)
            except ValueError:
                return None, "unexpected_type"
        elif isinstance(value, (int, float)):
            numeric = float(value)
        else:
            return None, "unexpected_type"

        if not math.isfinite(numeric):
            return None, "unexpected_type"
        if numeric < 0.0:
            return None, "negative"
        if numeric > 500.0:
            return None, "out_of_range"
        return numeric, None

    # ------------------------------------------------------------------ staleness
    def staleness_note(
        self,
        reference_time: datetime,
        now: datetime,
        max_age_minutes: int,
        label: str,
    ) -> tuple[bool, str | None]:
        age = (ensure_utc(now) - ensure_utc(reference_time)).total_seconds() / 60.0
        if age > max_age_minutes:
            return True, (
                f"{label} is stale: {age:.0f} minutes old (configured limit {max_age_minutes} minutes)."
            )
        return False, None


def apply_staleness(
    base_status: ValidationStatus,
    reference_time: datetime,
    now: datetime,
    max_age_minutes: int,
    *,
    label: str,
) -> tuple[ValidationStatus, list[str]]:
    """Return effective status after a staleness check. Stale overrides valid/partial."""
    from app.utils.datetime_utils import age_minutes

    if base_status not in (ValidationStatus.VALID, ValidationStatus.PARTIALLY_VALID):
        return base_status, []
    age = age_minutes(now, reference_time)
    if age > max_age_minutes:
        return ValidationStatus.STALE, [
            f"{label} is stale: {age:.0f} minutes old (configured limit {max_age_minutes} minutes)."
        ]
    return base_status, []

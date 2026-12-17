"""Historical weather, cumulative air quality, dew and heat intelligence.

This service reuses the existing historical observation and forecast-snapshot
repositories and the existing MicroclimateService. It never invents missing
values, never mixes observed CPCB AQI with modelled forecast concentrations,
and labels heuristic assessments as experimental.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from app.config import Settings
from app.models.air_quality import (
    ALL_WEATHER_FIELDS,
    WEATHER_UNITS,
    ForecastSeries,
    ValidationStatus,
)
from app.models.ground import Ground
from app.repositories.base import Repository
from app.services.data_validator import apply_staleness
from app.services.historical_conditions_helpers import (
    ELEVATED_CPCB_AQI,
    HOT_DAY_MAX_C,
    HOT_DAY_MIN_HOURS,
    HOT_NIGHT_MIN_C,
    MODERATE_FORECAST_MAX_C,
    PERSISTENT_MIN_RUN,
    SUDDEN_CHANGE_AQI_POINTS,
    SUDDEN_CHANGE_PERCENT,
    SUDDEN_CHANGE_PM_PERCENT,
    SUDDEN_CHANGE_PM_UGM3,
    TREND_STABLE_PERCENT,
    TREND_STABLE_TEMP_C,
    WINDOW_SPECS,
    _build_grid,
    _bucket_start,
    _collect_all,
    _consecutive_streaks,
    _coverage,
    _daily_temperature_extremes,
    _dedupe_snapshots,
    _direction_summary,
    _max_level,
    _mean,
    _missing_intervals,
    _observation_bucket,
    _observed_trend,
    _persistent_runs,
    _previous_night_bounds,
    _rainfall_summary,
    _round,
    _slot_offset,
    _snapshot_trend,
    _subindex,
    _sudden_changes,
    _temperature_trend,
    _weather_summary,
    _wind_cloud_summary,
)
from app.services.microclimate_service import MicroclimateService
from app.utils.datetime_utils import (
    age_minutes,
    aligned_horizon_start,
    ensure_utc,
    floor_hour,
    to_iso,
    utc_now,
)


def _current_weather_slot(series: ForecastSeries | None, current: datetime):
    if series is None:
        return None
    slots = series.weather_slots()
    if not slots:
        return None
    aligned = aligned_horizon_start(current, [slot.forecast_at for slot in slots])
    by_time = {slot.forecast_at: slot for slot in slots}
    slot = by_time.get(aligned)
    if slot is not None:
        return slot
    candidates = [item for item in slots if item.forecast_at >= aligned]
    if candidates:
        return min(candidates, key=lambda item: item.forecast_at)
    return None


def _forecast_weather_slots(
    series: ForecastSeries | None, current: datetime, horizon_hours: int
):
    if series is None:
        return []
    slots = series.weather_slots()
    if not slots:
        return []
    start = aligned_horizon_start(current, [slot.forecast_at for slot in slots])
    end = start + timedelta(hours=horizon_hours)
    return [slot for slot in slots if start <= slot.forecast_at < end]


def _weather_slot_dict(slot, series: ForecastSeries | None) -> dict[str, Any]:
    if slot is None:
        return {
            "available": False,
            "forecast_at": None,
            "temperature_2m": None,
            "relative_humidity_2m": None,
            "dew_point_2m": None,
            "dew_point_depression_c": None,
            "wind_speed_10m": None,
            "wind_direction_10m": None,
            "cloud_cover": None,
            "precipitation": None,
            "validation_status": ValidationStatus.UNAVAILABLE.value,
            "warnings": ["No current regional weather slot is available."],
            "source": None,
            "source_type": None,
            "is_mock": False,
            "fetched_at": None,
            "note": "Regional weather is modelled provider-grid output, not an observed ground measurement.",
        }
    temperature = slot.temperature_2m
    dew_point = slot.dew_point_2m
    depression = (
        round(temperature - dew_point, 2)
        if temperature is not None and dew_point is not None
        else None
    )
    return {
        "available": True,
        "forecast_at": to_iso(slot.forecast_at),
        "temperature_2m": temperature,
        "relative_humidity_2m": slot.relative_humidity_2m,
        "dew_point_2m": dew_point,
        "dew_point_depression_c": depression,
        "wind_speed_10m": slot.wind_speed_10m,
        "wind_direction_10m": getattr(slot, "wind_direction_10m", None),
        "cloud_cover": slot.cloud_cover,
        "precipitation": getattr(slot, "precipitation", None),
        "validation_status": slot.validation_status.value,
        "warnings": list(slot.warnings),
        "source": series.source if series is not None else None,
        "source_type": series.source_type if series is not None else None,
        "is_mock": series.is_mock if series is not None else False,
        "fetched_at": to_iso(series.fetched_at) if series is not None else None,
        "note": "Current/forecast regional weather is modelled provider-grid output, not an observed ground measurement.",
    }


def _reported_irrigation(ground: Ground, current: datetime) -> dict[str, Any]:
    status_raw = getattr(ground, "irrigation_status", None)
    status = status_raw.value if hasattr(status_raw, "value") else status_raw
    last = getattr(ground, "last_irrigated_at", None)
    hours_since = None
    if last is not None:
        hours_since = round((current - ensure_utc(last)).total_seconds() / 3600.0, 2)
    return {
        "available": status is not None or last is not None,
        "irrigation_status": status,
        "last_irrigated_at": to_iso(last) if last is not None else None,
        "hours_since_last_irrigated": hours_since,
        "source": "registered_ground_record",
        "is_report": True,
        "is_measurement": False,
        "note": (
            "Reported ground metadata only. This is not a moisture measurement and is not used "
            "to infer actual grass wetness."
        ),
    }


def _activity_explanation(activity: str, factors: list[dict[str, Any]], overall: str) -> str:
    effects = {
        "batting": (
            "Dew or surface wetness may affect grip and ball behaviour; heat persistence may affect "
            "stamina; air quality may affect exertion."
        ),
        "bowling": (
            "Surface wetness may affect run-up and ball grip; wind may affect delivery; heat "
            "persistence may affect stamina; air quality may affect exertion."
        ),
        "fielding": (
            "Surface wetness may affect footing and ball handling; heat persistence may affect "
            "stamina; wind may affect high catches; air quality may affect exertion."
        ),
        "general_practice": (
            "Recent dew/wetness, heat persistence, wind and air quality may affect general practice "
            "conditions."
        ),
    }
    parts: list[str] = []
    for factor in factors:
        if factor["level"] == "unknown":
            parts.append(f"{factor['label']}: no sufficient data.")
        else:
            parts.append(f"{factor['label']}: {factor['level']} ({factor['basis']})")
    return (
        f"{effects.get(activity, 'Recent environmental conditions may affect this activity.')} "
        + " ".join(parts)
        + " This is an experimental heuristic and not a medical or safety guarantee."
    )


class HistoricalConditionsService:
    def __init__(
        self,
        repository: Repository,
        settings: Settings,
        *,
        microclimate_service: MicroclimateService | None = None,
        now_fn=utc_now,
    ) -> None:
        self.repository = repository
        self.settings = settings
        self.microclimate_service = microclimate_service or MicroclimateService(
            repository, settings, now_fn=now_fn
        )
        self.now_fn = now_fn

    def assess_ground(
        self,
        ground: Ground,
        *,
        practice_horizon_hours: int = 24,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        if practice_horizon_hours < 1 or practice_horizon_hours > 48:
            raise ValueError("practice_horizon_hours must be between 1 and 48.")
        current = ensure_utc(now or self.now_fn())
        horizon = int(practice_horizon_hours)
        start_30d = current - timedelta(days=30)

        observations_raw, observations_truncated = _collect_all(
            lambda cursor: self.repository.list_observations(
                ground.ground_id,
                start=start_30d,
                end=current,
                limit=200,
                cursor=cursor,
            )
        )
        snapshots_raw, snapshots_truncated = _collect_all(
            lambda cursor: self.repository.list_forecast_snapshots(
                ground.ground_id,
                start=start_30d,
                end=current,
                limit=200,
                cursor=cursor,
            )
        )
        observations = sorted(observations_raw, key=lambda item: item.observed_at)
        snapshots = sorted(
            snapshots_raw,
            key=lambda item: (item.forecast_at, item.forecast_run_at),
        )
        if snapshots:
            minute, second = _slot_offset([item.forecast_at for item in snapshots])
            offset_source = "forecast_snapshot_target_times"
        elif observations:
            minute, second = _slot_offset([item.observed_at for item in observations])
            offset_source = "observation_timestamps"
        else:
            minute, second = (0, 0)
            offset_source = "utc_hour_fallback"
        offset = (minute, second)
        snapshots_by_bucket, snapshot_meta = _dedupe_snapshots(snapshots, minute, second)
        series = self.repository.get_forecast_series(ground.ground_id)

        historical_data = self._historical_data(
            current,
            observations,
            snapshots,
            snapshots_by_bucket,
            offset,
            offset_source,
        )
        air_quality = self._air_quality_trend(
            current, observations, snapshots_by_bucket, offset, series
        )
        dew = self._dew_and_ground_moisture(
            ground, current, horizon, snapshots_by_bucket, offset, series
        )
        heat = self._heat_persistence(
            ground, current, horizon, snapshots_by_bucket, offset, series
        )
        practice = self._practice_impact(air_quality, dew, heat)
        data_quality = self._data_quality(observations, snapshots, series)
        provenance = self._provenance(
            ground,
            observations,
            snapshots,
            snapshot_meta,
            series,
            observations_truncated,
            snapshots_truncated,
        )
        notes = [
            "This response combines historical observations (observed CPCB AQI), historical forecast snapshots (modelled forecasts) and the current modelled forecast; these are labelled separately and never mixed.",
            "Missing values remain null and are never replaced with zero. Partial rainfall sums are marked incomplete.",
            "Trend direction, heat persistence, dew screening and cricket practice impact are experimental heuristics until validated against ground observations.",
            "Historical weather conditions are shown as context only and do not prove the cause of pollution changes.",
            "No official heat index is calculated.",
            "Regional weather is provider-grid model output and is not adjusted to create artificial ground-to-ground differences.",
        ]
        if self.settings.mock_mode:
            notes.insert(
                0,
                "Mock mode is on. Some or all data may be synthetic; check each section's is_mock flag.",
            )
        return {
            "ground": ground.model_dump(mode="json"),
            "generated_at": to_iso(current),
            "windows": [label for label, _ in WINDOW_SPECS],
            "practice_horizon_hours": horizon,
            "historical_data": historical_data,
            "air_quality_trend": air_quality,
            "dew_and_ground_moisture": dew,
            "heat_persistence": heat,
            "cricket_practice_impact": practice,
            "data_quality": data_quality,
            "provenance": provenance,
            "notes": notes,
        }

    # ------------------------------------------------------------------ historical data
    def _historical_data(
        self,
        current,
        observations,
        snapshots,
        snapshots_by_bucket,
        offset,
        offset_source,
    ) -> dict[str, Any]:
        minute, second = offset
        windows: dict[str, Any] = {}
        for label, days in WINDOW_SPECS:
            start = current - timedelta(days=days)
            expected = _build_grid(start, current, minute, second)
            expected_set = set(expected)
            obs_window = [item for item in observations if start <= item.observed_at < current]
            obs_present: set[datetime] = set()
            for item in obs_window:
                bucket = _observation_bucket(item.observed_at, expected, minute, second)
                if bucket is not None and bucket in expected_set:
                    obs_present.add(bucket)
            obs_expected, obs_covered, obs_ratio = _coverage(expected, obs_present)
            raw_window = [item for item in snapshots if start <= item.forecast_at < current]
            snap_buckets = {item for item in expected if item in snapshots_by_bucket}
            snap_objects = [snapshots_by_bucket[item] for item in expected if item in snapshots_by_bucket]
            snap_expected, snap_covered, snap_ratio = _coverage(expected, snap_buckets)
            variable_present: dict[str, set[datetime]] = {
                field: set() for field in ALL_WEATHER_FIELDS
            }
            weather_present: set[datetime] = set()
            for timestamp in expected:
                item = snapshots_by_bucket.get(timestamp)
                if item is None:
                    continue
                any_weather = False
                for field in ALL_WEATHER_FIELDS:
                    if getattr(item, field, None) is not None:
                        variable_present[field].add(timestamp)
                        any_weather = True
                if any_weather:
                    weather_present.add(timestamp)
            w_expected, w_covered, w_ratio = _coverage(expected, weather_present)
            variables: dict[str, Any] = {}
            for field in ALL_WEATHER_FIELDS:
                present = len(variable_present[field])
                variables[field] = {
                    "present_hours": present,
                    "missing_hours": max(0, len(expected) - present),
                    "coverage_ratio": round(present / len(expected), 4) if expected else None,
                    "unit": WEATHER_UNITS.get(field),
                }
            pollutant_coverage: dict[str, Any] = {}
            for field in ("pm2_5", "pm10", "ozone", "nitrogen_dioxide"):
                present = sum(
                    1 for item in snap_objects if getattr(item, field, None) is not None
                )
                pollutant_coverage[field] = {
                    "present_hours": present,
                    "missing_hours": max(0, len(expected) - present),
                    "coverage_ratio": round(present / len(expected), 4) if expected else None,
                }
            obs_latest = max(obs_window, key=lambda item: item.observed_at) if obs_window else None
            obs_oldest = min(obs_window, key=lambda item: item.observed_at) if obs_window else None
            snap_latest = max(snap_objects, key=lambda item: item.forecast_at) if snap_objects else None
            run_latest = max(snap_objects, key=lambda item: item.forecast_run_at) if snap_objects else None
            fetch_latest = max(snap_objects, key=lambda item: item.fetched_at) if snap_objects else None
            obs_effective = None
            obs_warnings: list[str] = []
            if obs_latest is not None:
                obs_effective, stale_notes = apply_staleness(
                    obs_latest.validation_status,
                    obs_latest.observed_at,
                    current,
                    self.settings.observed_stale_after_minutes,
                    label="Latest observed CPCB reading",
                )
                obs_warnings = list(dict.fromkeys([*obs_latest.warnings, *stale_notes]))
                if obs_latest.is_mock and not any(
                    "synthetic mock" in warning.lower() for warning in obs_warnings
                ):
                    obs_warnings.insert(0, "Synthetic mock observation; not a real CPCB station reading.")
            snap_effective = None
            snap_warnings: list[str] = []
            if snap_latest is not None:
                base_status = snap_latest.series_validation_status or snap_latest.validation_status
                snap_effective, stale_notes = apply_staleness(
                    base_status,
                    snap_latest.fetched_at,
                    current,
                    self.settings.forecast_stale_after_minutes,
                    label="Forecast fetch",
                )
                snap_warnings = list(
                    dict.fromkeys([*snap_latest.warnings, *snap_latest.series_warnings, *stale_notes])
                )
                if snap_latest.is_mock and not any(
                    "synthetic mock" in warning.lower() for warning in snap_warnings
                ):
                    snap_warnings.insert(0, "Synthetic mock forecast; not live modelled forecast data.")
            windows[label] = {
                "window": label,
                "start": to_iso(start),
                "end": to_iso(current),
                "expected_hours": len(expected),
                "observations": {
                    "kind": "observed",
                    "record_count": len(obs_window),
                    "expected_hours": obs_expected,
                    "covered_hours": obs_covered,
                    "coverage_ratio": obs_ratio,
                    "missing_intervals": _missing_intervals(expected, obs_present),
                    "oldest_observed_at": to_iso(obs_oldest.observed_at) if obs_oldest else None,
                    "latest_observed_at": to_iso(obs_latest.observed_at) if obs_latest else None,
                    "latest_fetched_at": to_iso(obs_latest.fetched_at) if obs_latest else None,
                    "data_age_minutes": round(max(0.0, age_minutes(current, obs_latest.observed_at)), 2) if obs_latest else None,
                    "effective_status": obs_effective.value if obs_effective else ValidationStatus.UNAVAILABLE.value,
                    "is_stale": obs_effective == ValidationStatus.STALE if obs_effective else False,
                    "sources": sorted({item.source for item in obs_window if item.source}),
                    "source_types": sorted({item.source_type for item in obs_window if item.source_type}),
                    "contains_mock_data": any(item.is_mock for item in obs_window),
                    "validation_statuses": sorted({item.validation_status.value for item in obs_window}),
                    "observed_variables": ["cpcb_aqi", "pollutant_subindices"],
                    "warnings": obs_warnings,
                    "note": "Observed CPCB/OGD AQI records. These are observations, not forecasts. No observed weather variables are stored.",
                },
                "forecast_snapshots": {
                    "kind": "forecast_snapshot",
                    "raw_snapshot_count": len(raw_window),
                    "deduped_target_hour_count": len(snap_objects),
                    "excluded_runs_after_target": sum(
                        1 for item in raw_window if item.forecast_run_at > item.forecast_at
                    ),
                    "expected_hours": snap_expected,
                    "covered_hours": snap_covered,
                    "coverage_ratio": snap_ratio,
                    "missing_intervals": _missing_intervals(expected, snap_buckets),
                    "oldest_forecast_at": to_iso(min(snap_buckets)) if snap_buckets else None,
                    "latest_forecast_at": to_iso(snap_latest.forecast_at) if snap_latest else None,
                    "latest_forecast_run_at": to_iso(run_latest.forecast_run_at) if run_latest else None,
                    "latest_fetched_at": to_iso(fetch_latest.fetched_at) if fetch_latest else None,
                    "data_age_minutes": round(max(0.0, age_minutes(current, snap_latest.fetched_at)), 2) if snap_latest else None,
                    "effective_status": snap_effective.value if snap_effective else ValidationStatus.UNAVAILABLE.value,
                    "is_stale": snap_effective == ValidationStatus.STALE if snap_effective else False,
                    "sources": sorted({item.source for item in snap_objects if item.source}),
                    "source_types": sorted({item.source_type for item in snap_objects if item.source_type}),
                    "contains_mock_data": any(item.is_mock for item in snap_objects),
                    "pollutant_coverage": pollutant_coverage,
                    "warnings": snap_warnings,
                    "note": "Dated modelled forecast snapshots deduplicated to one value per target hour using the latest run issued at or before the target hour. These are historical forecasts, not observed readings and not actual outcomes.",
                },
                "historical_forecast_weather": {
                    "kind": "historical_forecast_weather",
                    "expected_hours": w_expected,
                    "hours_with_any_weather": w_covered,
                    "coverage_ratio": w_ratio,
                    "missing_intervals": _missing_intervals(expected, weather_present),
                    "variables": variables,
                    "source": snap_latest.source if snap_latest else None,
                    "source_type": snap_latest.source_type if snap_latest else None,
                    "is_mock": any(item.is_mock for item in snap_objects),
                    "latest_forecast_at": to_iso(snap_latest.forecast_at) if snap_latest else None,
                    "latest_fetched_at": to_iso(fetch_latest.fetched_at) if fetch_latest else None,
                    "is_stale": snap_effective == ValidationStatus.STALE if snap_effective else False,
                    "warnings": snap_warnings,
                    "observed_weather_available": False,
                    "note": "Regional weather from historical forecast snapshots (modelled provider-grid values). Not observed weather and not ground measurements.",
                },
            }
        return {
            "windows": windows,
            "time_alignment": {
                "reference_time": to_iso(current),
                "slot_minute": minute,
                "slot_second": second,
                "slot_offset_source": offset_source,
                "window_definition": "Half-open [start, end) windows ending at the request time; expected hourly slots align to the stored slot minute/second offset.",
            },
            "notes": [
                "Historical observations are observed CPCB/OGD AQI records; no observed weather variables are stored.",
                "Historical forecast snapshots are dated modelled forecasts, not observed readings and not actual outcomes.",
                "Historical forecast weather is regional provider-grid model output from forecast snapshots, not observed weather.",
                "Coverage uses an hourly grid aligned to the stored slot minute/second offset; missing hours are listed as intervals and are never filled with zero.",
            ],
        }

    # ------------------------------------------------------------------ air quality trend
    def _air_quality_trend(
        self,
        current,
        observations,
        snapshots_by_bucket,
        offset,
        series,
    ) -> dict[str, Any]:
        minute, second = offset
        ordered_obs = sorted(observations, key=lambda item: item.observed_at)
        latest = ordered_obs[-1] if ordered_obs else None
        if latest is not None:
            effective, stale_notes = apply_staleness(
                latest.validation_status,
                latest.observed_at,
                current,
                self.settings.observed_stale_after_minutes,
                label="Latest observed CPCB reading",
            )
            warnings = list(dict.fromkeys([*latest.warnings, *stale_notes]))
            if latest.is_mock and not any("synthetic mock" in item.lower() for item in warnings):
                warnings.insert(0, "Synthetic mock observation; not a real CPCB station reading.")
            current_observations = {
                "available": True,
                "observed_at": to_iso(latest.observed_at),
                "fetched_at": to_iso(latest.fetched_at),
                "station_name": latest.station_name,
                "station_id": latest.station_id,
                "station_distance_km": latest.station_distance_km,
                "cpcb_aqi": latest.cpcb_aqi,
                "pm2_5_subindex": _subindex(latest, "PM2.5"),
                "pm10_subindex": _subindex(latest, "PM10"),
                "no2_subindex": _subindex(latest, "NO2"),
                "pollutant_subindices": dict(latest.pollutant_subindices),
                "scale": "Indian CPCB AQI (0-500 scale); pollutant values are CPCB sub-indices, not concentrations in µg/m³.",
                "source": latest.source,
                "source_type": latest.source_type,
                "is_mock": latest.is_mock,
                "effective_status": effective.value,
                "is_stale": effective == ValidationStatus.STALE,
                "data_age_minutes": round(max(0.0, age_minutes(current, latest.observed_at)), 2),
                "warnings": warnings,
                "note": "Observed CPCB AQI and sub-indices are kept separate from modelled forecast concentrations and are never converted to US AQI.",
            }
        else:
            current_observations = {
                "available": False,
                "observed_at": None,
                "fetched_at": None,
                "station_name": None,
                "station_id": None,
                "station_distance_km": None,
                "cpcb_aqi": None,
                "pm2_5_subindex": None,
                "pm10_subindex": None,
                "no2_subindex": None,
                "pollutant_subindices": {},
                "scale": "Indian CPCB AQI (0-500 scale)",
                "source": None,
                "source_type": None,
                "is_mock": False,
                "effective_status": ValidationStatus.UNAVAILABLE.value,
                "is_stale": False,
                "data_age_minutes": None,
                "warnings": ["No observed CPCB/OGD AQI reading is stored for this ground."],
                "note": "Observed CPCB AQI and sub-indices are kept separate from modelled forecast concentrations and are never converted to US AQI.",
            }
        trends: dict[str, Any] = {}
        for label, days in (("24h", 1), ("7d", 7)):
            start = current - timedelta(days=days)
            expected = _build_grid(start, current, minute, second)
            obs_window = [item for item in ordered_obs if start <= item.observed_at < current]
            snap_window = [
                snapshots_by_bucket[item] for item in expected if item in snapshots_by_bucket
            ]
            trends[label] = {
                "window": label,
                "start": to_iso(start),
                "end": to_iso(current),
                "expected_hours": len(expected),
                "observed_record_count": len(obs_window),
                "observed_cpcb_aqi": _observed_trend(
                    obs_window,
                    lambda item: item.cpcb_aqi,
                    label="Observed CPCB AQI",
                    scale="Indian CPCB AQI (0-500 scale)",
                    stable_absolute=5.0,
                ),
                "observed_pm2_5_subindex": _observed_trend(
                    obs_window,
                    lambda item: _subindex(item, "PM2.5"),
                    label="Observed CPCB PM2.5 sub-index",
                    scale="CPCB sub-index (0-500 scale)",
                    stable_absolute=5.0,
                ),
                "observed_pm10_subindex": _observed_trend(
                    obs_window,
                    lambda item: _subindex(item, "PM10"),
                    label="Observed CPCB PM10 sub-index",
                    scale="CPCB sub-index (0-500 scale)",
                    stable_absolute=5.0,
                ),
                "modelled_forecast_pm2_5": _snapshot_trend(
                    snap_window,
                    "pm2_5",
                    label="Modelled forecast PM2.5 concentration",
                    scale="µg/m³ (modelled forecast, not observed)",
                    stable_absolute=2.0,
                ),
                "modelled_forecast_pm10": _snapshot_trend(
                    snap_window,
                    "pm10",
                    label="Modelled forecast PM10 concentration",
                    scale="µg/m³ (modelled forecast, not observed)",
                    stable_absolute=2.0,
                ),
                "recent_rainfall": _rainfall_summary(snapshots_by_bucket, expected),
                "recent_wind_and_cloud": _wind_cloud_summary(snapshots_by_bucket, expected),
            }
        start7 = current - timedelta(days=7)
        expected7 = _build_grid(start7, current, minute, second)
        obs7 = [item for item in ordered_obs if start7 <= item.observed_at < current]
        snap7 = [snapshots_by_bucket[item] for item in expected7 if item in snapshots_by_bucket]
        persistent = _persistent_runs(obs7, ELEVATED_CPCB_AQI)
        observed_points = [(item.observed_at, item.cpcb_aqi) for item in obs7]
        modelled_points = [(item.forecast_at, item.pm2_5) for item in snap7 if item.pm2_5 is not None]
        sudden_observed = _sudden_changes(
            observed_points,
            percent_threshold=SUDDEN_CHANGE_PERCENT,
            absolute_threshold=SUDDEN_CHANGE_AQI_POINTS,
        )
        sudden_modelled = _sudden_changes(
            modelled_points,
            percent_threshold=SUDDEN_CHANGE_PM_PERCENT,
            absolute_threshold=SUDDEN_CHANGE_PM_UGM3,
        )
        observed_direction = trends["7d"]["observed_cpcb_aqi"]["direction"]
        modelled_direction = trends["7d"]["modelled_forecast_pm2_5"]["direction"]
        if observed_direction != "insufficient_data":
            direction = observed_direction
            direction_basis = "observed_cpcb_aqi_7d"
            if modelled_direction != "insufficient_data" and modelled_direction != observed_direction:
                direction = "mixed"
                direction_basis = "observed_cpcb_aqi_7d_and_modelled_forecast_pm2_5_7d_disagree"
        elif modelled_direction != "insufficient_data":
            direction = modelled_direction
            direction_basis = "modelled_forecast_pm2_5_7d"
        else:
            direction = "insufficient_data"
            direction_basis = "no_sufficient_data"
        contains_mock = (
            any(item.is_mock for item in ordered_obs)
            or any(item.is_mock for item in snapshots_by_bucket.values())
            or bool(series and series.is_mock)
        )
        return {
            "current_observations": current_observations,
            "trends": trends,
            "direction": direction,
            "direction_basis": direction_basis,
            "direction_note": "Direction is a transparent heuristic comparing the earlier and recent halves of the window. Improving means lower values; deteriorating means higher values. It is not a forecast or a health assessment.",
            "persistent_pollution_patterns": persistent,
            "sudden_changes": {
                "observed_cpcb_aqi_7d": sudden_observed,
                "modelled_forecast_pm2_5_7d": sudden_modelled,
            },
            "wind_transport": trends["7d"]["recent_wind_and_cloud"]["wind_direction"],
            "causation_note": "Historical weather conditions are shown as context only. This analysis does not claim that historical weather alone proves the cause of pollution changes.",
            "contains_mock_data": contains_mock,
            "experimental": True,
            "validation_status": "experimental_heuristic",
            "notes": [
                "Observed CPCB AQI uses the Indian CPCB AQI scale (0-500) and is never mixed with US AQI or with modelled forecast concentrations.",
                "Observed CPCB pollutant values are sub-indices on the 0-500 scale, not concentrations in µg/m³.",
                "Wind direction describes possible pollutant transport only and does not prove the cause of pollution changes.",
            ],
        }

    # ------------------------------------------------------------------ dew and ground moisture
    def _dew_and_ground_moisture(
        self,
        ground: Ground,
        current: datetime,
        horizon: int,
        snapshots_by_bucket,
        offset,
        series: ForecastSeries | None,
    ) -> dict[str, Any]:
        minute, second = offset
        micro = self.microclimate_service.assess_ground(ground, hours=horizon, now=current)
        current_slot = _current_weather_slot(series, current)
        current_conditions = _weather_slot_dict(current_slot, series)

        night_start, night_end = _previous_night_bounds(current)
        night_expected = _build_grid(night_start, night_end, minute, second)
        night_temps: list[float] = []
        night_rhs: list[float] = []
        night_depressions: list[float] = []
        night_covered = 0
        night_sources: set[str] = set()
        night_mock = False
        for timestamp in night_expected:
            snapshot = snapshots_by_bucket.get(timestamp)
            if snapshot is None:
                continue
            night_sources.add(snapshot.source)
            night_mock = night_mock or snapshot.is_mock
            if (
                snapshot.temperature_2m is not None
                or snapshot.relative_humidity_2m is not None
                or snapshot.dew_point_2m is not None
            ):
                night_covered += 1
            if snapshot.temperature_2m is not None:
                night_temps.append(float(snapshot.temperature_2m))
            if snapshot.relative_humidity_2m is not None:
                night_rhs.append(float(snapshot.relative_humidity_2m))
            if snapshot.temperature_2m is not None and snapshot.dew_point_2m is not None:
                night_depressions.append(
                    float(snapshot.temperature_2m) - float(snapshot.dew_point_2m)
                )
        previous_night = {
            "available": bool(night_temps or night_rhs or night_depressions),
            "start": to_iso(night_start),
            "end": to_iso(night_end),
            "definition": "Most recent completed local night window 18:00-06:00 Asia/Kolkata.",
            "expected_hours": len(night_expected),
            "covered_hours": night_covered,
            "missing_hours": max(0, len(night_expected) - night_covered),
            "coverage_ratio": round(night_covered / len(night_expected), 4) if night_expected else None,
            "min_temperature_c": _round(min(night_temps)) if night_temps else None,
            "max_temperature_c": _round(max(night_temps)) if night_temps else None,
            "mean_temperature_c": _round(_mean(night_temps)) if night_temps else None,
            "mean_relative_humidity_2m": _round(_mean(night_rhs)) if night_rhs else None,
            "max_relative_humidity_2m": _round(max(night_rhs)) if night_rhs else None,
            "min_dew_point_depression_c": _round(min(night_depressions)) if night_depressions else None,
            "sources": sorted(night_sources),
            "is_mock": night_mock,
            "warnings": [] if night_covered else [
                "No historical forecast weather values are available for the previous night."
            ],
            "note": "Previous-night values are from historical forecast snapshots (modelled regional weather), not observed weather.",
        }

        rainfall: dict[str, Any] = {}
        for label, days in (("24h", 1), ("3d", 3), ("7d", 7)):
            start = current - timedelta(days=days)
            expected = _build_grid(start, current, minute, second)
            rainfall[label] = _rainfall_summary(snapshots_by_bucket, expected)
        wind_cloud: dict[str, Any] = {}
        for label, days in (("24h", 1), ("7d", 7)):
            start = current - timedelta(days=days)
            expected = _build_grid(start, current, minute, second)
            wind_cloud[label] = _wind_cloud_summary(snapshots_by_bucket, expected)

        irrigation = _reported_irrigation(ground, current)
        characteristics = micro["ground_characteristics"]
        regional = dict(micro["regional_dew_potential"])
        regional["historical_context"] = {
            "current_conditions": current_conditions,
            "previous_night": previous_night,
            "recent_rainfall": rainfall,
            "recent_wind_and_cloud": wind_cloud,
            "note": "Historical context is regional atmospheric context from modelled forecast snapshots and the current forecast. It is not a ground-level measurement.",
        }
        susceptibility = dict(micro["ground_dew_susceptibility"])
        susceptibility["reported_irrigation"] = irrigation
        susceptibility["ground_characteristics"] = characteristics
        moisture = dict(micro["ground_moisture"])
        moisture["reported_irrigation_is_not_a_measurement"] = True
        moisture["note"] = (
            str(moisture.get("note", ""))
            + " Reported irrigation metadata is not a moisture measurement."
        ).strip()
        contains_mock = (
            any(item.is_mock for item in snapshots_by_bucket.values())
            or bool(series and series.is_mock)
        )
        return {
            "regional_atmospheric_dew_potential": regional,
            "ground_specific_dew_susceptibility": susceptibility,
            "actual_ground_moisture": moisture,
            "ground_characteristics": characteristics,
            "confidence": {
                "regional_atmospheric_dew_potential": micro["confidence"]["regional_dew_potential"],
                "ground_specific_dew_susceptibility": micro["confidence"]["ground_dew_susceptibility"],
                "actual_ground_moisture": micro["confidence"]["ground_moisture"],
                "historical_context": self._historical_context_confidence(
                    previous_night, rainfall, wind_cloud
                ),
            },
            "contains_mock_data": contains_mock,
            "experimental": True,
            "validation_status": "experimental_heuristic",
            "notes": [
                "Regional atmospheric dew potential, ground-specific dew susceptibility and actual ground moisture are shown separately and are not interchangeable.",
                "Actual ground moisture is only reported when measured or reliably reported; humidity alone never implies grass wetness.",
                "Regional weather can be identical across grounds in the same provider grid cell and is never altered per ground.",
                "Historical context uses modelled forecast snapshots and a reported irrigation metadata field; missing values are not inferred.",
            ],
        }

    @staticmethod
    def _historical_context_confidence(
        previous_night: dict[str, Any],
        rainfall: dict[str, Any],
        wind_cloud: dict[str, Any],
    ) -> dict[str, Any]:
        available = (
            previous_night.get("available")
            or any(item.get("available") for item in rainfall.values())
            or any(item.get("available") for item in wind_cloud.values())
        )
        if not available:
            return {
                "level": "unknown",
                "basis": ["No historical forecast weather context is available."],
            }
        mock = (
            bool(previous_night.get("is_mock"))
            or any(item.get("is_mock") for item in rainfall.values())
            or any(item.get("is_mock") for item in wind_cloud.values())
        )
        partial = (
            not previous_night.get("available")
            or any(
                not item.get("complete", False)
                for item in rainfall.values()
                if item.get("available")
            )
            or any(item.get("warnings") for item in wind_cloud.values())
        )
        if mock:
            return {
                "level": "low",
                "basis": [
                    "Historical forecast weather context uses synthetic mock data.",
                    "Regional modelled forecast history, not observed weather.",
                ],
            }
        if partial:
            return {
                "level": "low",
                "basis": [
                    "Historical forecast weather context is incomplete for one or more windows.",
                    "Missing hours are not treated as zero.",
                ],
            }
        return {
            "level": "medium",
            "basis": [
                "Historical forecast weather context is available from modelled forecast snapshots.",
                "Not observed weather and not a ground measurement.",
            ],
        }

    # ------------------------------------------------------------------ heat persistence
    def _heat_persistence(
        self,
        ground: Ground,
        current: datetime,
        horizon: int,
        snapshots_by_bucket,
        offset,
        series: ForecastSeries | None,
    ) -> dict[str, Any]:
        minute, second = offset
        start24 = current - timedelta(hours=24)
        expected24 = _build_grid(start24, current, minute, second)
        prev_points: list[tuple[datetime, float]] = []
        prev_sources: set[str] = set()
        prev_mock = False
        for timestamp in expected24:
            snapshot = snapshots_by_bucket.get(timestamp)
            if snapshot is None:
                continue
            prev_sources.add(snapshot.source)
            prev_mock = prev_mock or snapshot.is_mock
            if snapshot.temperature_2m is not None:
                prev_points.append((timestamp, float(snapshot.temperature_2m)))
        previous_temps = [value for _, value in prev_points]
        previous_24h = {
            "available": bool(previous_temps),
            "expected_hours": len(expected24),
            "covered_hours": len(previous_temps),
            "missing_hours": max(0, len(expected24) - len(previous_temps)),
            "coverage_ratio": round(len(previous_temps) / len(expected24), 4) if expected24 else None,
            "max_temperature_c": _round(max(previous_temps)) if previous_temps else None,
            "min_temperature_c": _round(min(previous_temps)) if previous_temps else None,
            "mean_temperature_c": _round(_mean(previous_temps)) if previous_temps else None,
            "sources": sorted(prev_sources),
            "is_mock": prev_mock,
            "warnings": [] if previous_temps else [
                "No historical forecast temperature values are available for the previous 24 hours."
            ],
            "note": "Previous 24-hour temperatures are from historical forecast snapshots (modelled), not observed weather.",
        }

        trends: dict[str, Any] = {}
        for label, days in (("3d", 3), ("7d", 7)):
            start = current - timedelta(days=days)
            expected = _build_grid(start, current, minute, second)
            points: list[tuple[datetime, float]] = []
            for timestamp in expected:
                snapshot = snapshots_by_bucket.get(timestamp)
                if snapshot is not None and snapshot.temperature_2m is not None:
                    points.append((timestamp, float(snapshot.temperature_2m)))
            values = [value for _, value in points]
            mid = len(points) // 2
            earlier_mean = _mean([value for _, value in points[:mid]]) if mid else None
            recent_mean = _mean([value for _, value in points[mid:]]) if mid else None
            direction, change, percent = _temperature_trend(earlier_mean, recent_mean)
            trends[label] = {
                "available": len(points) >= 2,
                "direction": direction,
                "sample_count": len(points),
                "expected_hours": len(expected),
                "coverage_ratio": round(len(points) / len(expected), 4) if expected else None,
                "mean_temperature_c": _round(_mean(values)) if values else None,
                "min_temperature_c": _round(min(values)) if values else None,
                "max_temperature_c": _round(max(values)) if values else None,
                "earlier_mean_temperature_c": _round(earlier_mean) if earlier_mean is not None else None,
                "recent_mean_temperature_c": _round(recent_mean) if recent_mean is not None else None,
                "change_c": change,
                "percent_change": percent,
                "experimental": True,
                "note": "Temperature trend is a transparent heuristic comparing the earlier and recent halves of the window using historical forecast snapshots (modelled), not observed weather.",
            }

        start7 = current - timedelta(days=7)
        expected7 = _build_grid(start7, current, minute, second)
        points7: list[tuple[datetime, float]] = []
        for timestamp in expected7:
            snapshot = snapshots_by_bucket.get(timestamp)
            if snapshot is not None and snapshot.temperature_2m is not None:
                points7.append((timestamp, float(snapshot.temperature_2m)))
        days = _daily_temperature_extremes(points7)
        hot_days = _consecutive_streaks(days, kind="day")
        hot_nights = _consecutive_streaks(days, kind="night")

        forecast_slots = _forecast_weather_slots(series, current, horizon)
        forecast_summary = _weather_summary(forecast_slots, horizon)
        forecast_points = [
            (slot.forecast_at, float(slot.temperature_2m))
            for slot in forecast_slots
            if slot.temperature_2m is not None
        ]
        forecast_days = _daily_temperature_extremes(forecast_points)
        forecast_hot_days = _consecutive_streaks(forecast_days, kind="day")
        forecast_hot_nights = _consecutive_streaks(forecast_days, kind="night")
        forecast_temps = [value for _, value in forecast_points]

        if not forecast_temps:
            heat_level = "indeterminate"
            heat_basis = ["No forecast temperature values are available for the practice horizon."]
        elif (
            max(forecast_temps) >= HOT_DAY_MAX_C
            or hot_days["current_streak"] >= 2
            or hot_nights["current_streak"] >= 2
        ):
            heat_level = "high"
            heat_basis = [
                f"Forecast maximum temperature is {_round(max(forecast_temps))} °C (hot-day screening threshold {HOT_DAY_MAX_C:g} °C), or a historical forecast hot-day/hot-night streak is at least 2."
            ]
        elif (
            max(forecast_temps) >= MODERATE_FORECAST_MAX_C
            or hot_days["current_streak"] >= 1
            or hot_nights["current_streak"] >= 1
        ):
            heat_level = "moderate"
            heat_basis = [
                f"Forecast maximum temperature is {_round(max(forecast_temps))} °C (moderate screening threshold {MODERATE_FORECAST_MAX_C:g} °C), or a historical forecast hot-day/hot-night is present."
            ]
        else:
            heat_level = "low"
            heat_basis = [
                f"Forecast maximum temperature is {_round(max(forecast_temps))} °C, below the moderate screening threshold {MODERATE_FORECAST_MAX_C:g} °C, with no current historical forecast hot-day or hot-night streak."
            ]

        rh_values = [
            float(slot.relative_humidity_2m)
            for slot in forecast_slots
            if slot.relative_humidity_2m is not None
        ]
        wind_values = [
            float(slot.wind_speed_10m)
            for slot in forecast_slots
            if slot.wind_speed_10m is not None
        ]
        cloud_values = [
            float(slot.cloud_cover)
            for slot in forecast_slots
            if slot.cloud_cover is not None
        ]
        precip_values = [
            float(slot.precipitation)
            for slot in forecast_slots
            if getattr(slot, "precipitation", None) is not None
        ]
        if forecast_slots:
            aligned_start = aligned_horizon_start(
                current, [slot.forecast_at for slot in forecast_slots]
            )
        else:
            aligned_start = floor_hour(current)
        aligned_end = aligned_start + timedelta(hours=horizon)
        expected_practice = {
            "horizon_hours": horizon,
            "start": to_iso(aligned_start),
            "end": to_iso(aligned_end),
            "available": bool(forecast_slots),
            "hours_expected": horizon,
            "hours_with_weather": len(forecast_slots),
            "hours_with_temperature": len(forecast_temps),
            "temperature_min_c": _round(min(forecast_temps)) if forecast_temps else None,
            "temperature_max_c": _round(max(forecast_temps)) if forecast_temps else None,
            "temperature_mean_c": _round(_mean(forecast_temps)) if forecast_temps else None,
            "relative_humidity_mean_percent": _round(_mean(rh_values)) if rh_values else None,
            "relative_humidity_max_percent": _round(max(rh_values)) if rh_values else None,
            "wind_speed_mean_kmh": _round(_mean(wind_values)) if wind_values else None,
            "wind_speed_max_kmh": _round(max(wind_values)) if wind_values else None,
            "cloud_cover_mean_percent": _round(_mean(cloud_values)) if cloud_values else None,
            "precipitation_total_mm": _round(sum(precip_values)) if precip_values else None,
            "precipitation_available_hours": len(precip_values),
            "precipitation_complete": len(precip_values) == horizon and horizon > 0,
            "hot_hours_count": sum(1 for value in forecast_temps if value >= HOT_DAY_MAX_C),
            "warm_night_hours_count": sum(
                1
                for slot in forecast_slots
                if slot.temperature_2m is not None
                and float(slot.temperature_2m) >= HOT_NIGHT_MIN_C
            ),
            "forecast_hot_days": forecast_hot_days,
            "forecast_hot_nights": forecast_hot_nights,
            "heat_persistence_level": heat_level,
            "heat_persistence_basis": heat_basis,
            "experimental": True,
            "note": "Expected practice-period conditions use the current modelled forecast, not observed readings.",
        }

        ground_fields = (
            "open_sky_exposure",
            "surface_type",
            "grass_density",
            "shade_level",
            "wind_exposure",
            "building_density",
            "tree_cover",
            "ground_elevation_m",
            "soil_type",
            "soil_drainage",
        )
        ground_values: dict[str, Any] = {}
        for field in ground_fields:
            value = getattr(ground, field, None)
            ground_values[field] = value.value if hasattr(value, "value") else value
        provided = [field for field in ground_fields if ground_values[field] is not None]
        missing = [field for field in ground_fields if ground_values[field] is None]
        contains_mock = (
            any(item.is_mock for item in snapshots_by_bucket.values())
            or bool(series and series.is_mock)
        )
        return {
            "current_conditions": _weather_slot_dict(_current_weather_slot(series, current), series),
            "previous_24h": previous_24h,
            "temperature_trends": trends,
            "consecutive_hot_days_and_nights": {
                "window": "7d",
                "hot_day_threshold_c": HOT_DAY_MAX_C,
                "hot_night_threshold_c": HOT_NIGHT_MIN_C,
                "complete_day_min_hours": HOT_DAY_MIN_HOURS,
                "hot_days": hot_days,
                "hot_nights": hot_nights,
                "experimental": True,
                "note": "Consecutive hot day/night counts are transparent experimental screening heuristics based on historical forecast snapshots (modelled), not observed weather and not official heat categories.",
            },
            "forecast_conditions": {
                "horizon_hours": horizon,
                "available": bool(forecast_slots),
                "hours_expected": horizon,
                "hours_with_weather": len(forecast_slots),
                "summary": forecast_summary,
                "daily_temperature_extremes": forecast_days,
                "hot_days": forecast_hot_days,
                "hot_nights": forecast_hot_nights,
                "hourly": [_weather_slot_dict(slot, series) for slot in forecast_slots],
                "note": "Forecast conditions are modelled forecast values, not observed readings.",
            },
            "expected_practice_period": expected_practice,
            "heat_persistence_level": heat_level,
            "heat_persistence_basis": heat_basis,
            "thresholds": {
                "hot_day_max_c": HOT_DAY_MAX_C,
                "hot_night_min_c": HOT_NIGHT_MIN_C,
                "moderate_forecast_max_c": MODERATE_FORECAST_MAX_C,
                "complete_day_min_hours": HOT_DAY_MIN_HOURS,
                "temperature_trend_stable_c": TREND_STABLE_TEMP_C,
                "note": "Experimental screening thresholds, not official heat categories.",
            },
            "official_heat_index": None,
            "heat_index_note": "No official heat index is calculated. Validated inputs and calculation are not available; only temperature, humidity, wind and cloud statistics are shown.",
            "ground_exposure_and_surface": {
                "values": ground_values,
                "provided_fields": provided,
                "missing_fields": missing,
                "source": "registered_ground_record",
                "note": "Reported ground metadata only; not a measurement. Regional weather is provider-grid output and is not adjusted per ground.",
            },
            "confidence": self._heat_confidence(
                previous_24h,
                trends,
                forecast_summary,
                series,
                snapshots_mock=any(item.is_mock for item in snapshots_by_bucket.values()),
            ),
            "contains_mock_data": contains_mock,
            "experimental": True,
            "validation_status": "experimental_heuristic",
            "notes": [
                "Historical temperatures and consecutive hot day/night counts use historical forecast snapshots (modelled), not observed weather.",
                "No official heat index is presented; calculated temperatures are not labelled as an official heat index.",
                "Ground exposure and surface fields are reported metadata and do not alter regional weather values.",
            ],
        }

    @staticmethod
    def _heat_confidence(
        previous_24h: dict[str, Any],
        trends: dict[str, Any],
        forecast_summary: dict[str, Any],
        series: ForecastSeries | None,
        *,
        snapshots_mock: bool = False,
    ) -> dict[str, Any]:
        available = (
            previous_24h.get("available")
            or any(item.get("available") for item in trends.values())
            or forecast_summary.get("hours_with_any_weather", 0) > 0
        )
        if not available:
            return {
                "level": "unknown",
                "basis": ["No temperature data is available for heat persistence."],
            }
        mock = (
            bool(previous_24h.get("is_mock"))
            or snapshots_mock
            or bool(series and series.is_mock)
        )
        if mock:
            return {
                "level": "low",
                "basis": [
                    "Heat persistence uses synthetic mock data.",
                    "Heuristic assessment is experimental until validated.",
                ],
            }
        if not previous_24h.get("available") or not forecast_summary.get("hours_with_any_weather"):
            return {
                "level": "low",
                "basis": [
                    "Only part of the historical or forecast temperature data is available.",
                    "Heuristic assessment is experimental until validated.",
                ],
            }
        return {
            "level": "medium",
            "basis": [
                "Historical forecast snapshots and current forecast temperature data are available.",
                "Historical values are modelled forecasts, not observed weather; heuristic assessment is experimental until validated.",
            ],
        }

    # ------------------------------------------------------------------ cricket practice impact
    def _practice_impact(
        self,
        air_quality: dict[str, Any],
        dew: dict[str, Any],
        heat: dict[str, Any],
    ) -> dict[str, Any]:
        signals: dict[str, Any] = {}
        latest_obs = air_quality["current_observations"]
        stale_observed = bool(
            latest_obs.get("available") and latest_obs.get("is_stale")
        )
        if latest_obs.get("available") and latest_obs.get("cpcb_aqi") is not None:
            aqi = float(latest_obs["cpcb_aqi"])
            if aqi >= 201:
                level = "high"
            elif aqi >= 101:
                level = "moderate"
            else:
                level = "low"
            signals["air_quality"] = {
                "label": "Air quality",
                "level": level,
                "basis": (
                    f"Latest observed CPCB AQI {aqi:.0f} on the Indian CPCB scale (0-500)"
                    + (" (stale reading)." if stale_observed else ".")
                ),
                "source": "observed_cpcb_aqi",
                "observed": True,
                "scale": "Indian CPCB AQI (0-500 scale)",
                "stale": stale_observed,
            }
        else:
            modelled = air_quality["trends"]["7d"]["modelled_forecast_pm2_5"]
            if modelled.get("available"):
                direction = modelled["direction"]
                if direction == "deteriorating":
                    level = "moderate"
                elif direction == "improving":
                    level = "low"
                elif direction == "stable":
                    level = "moderate"
                else:
                    level = "unknown"
                signals["air_quality"] = {
                    "label": "Air quality",
                    "level": level,
                    "basis": f"Modelled forecast PM2.5 trend is {direction}; no observed CPCB AQI is available.",
                    "source": "modelled_forecast_snapshot",
                    "observed": False,
                    "scale": "µg/m³ (modelled forecast)",
                }
            else:
                signals["air_quality"] = {
                    "label": "Air quality",
                    "level": "unknown",
                    "basis": "No observed CPCB AQI or sufficient modelled forecast trend is available.",
                    "source": None,
                    "observed": False,
                    "scale": None,
                }

        regional = dew["regional_atmospheric_dew_potential"]
        dew_level = {
            "near_saturation": "high",
            "elevated": "moderate",
            "low": "low",
            "indeterminate": "unknown",
        }.get(regional.get("screening_level"), "unknown")
        rain24 = regional["historical_context"]["recent_rainfall"]["24h"]
        rain_level = "unknown"
        if rain24.get("available") and rain24.get("accumulation_mm") is not None:
            accumulation = float(rain24["accumulation_mm"])
            if accumulation >= 10.0:
                rain_level = "high"
            elif accumulation >= 2.0:
                rain_level = "moderate"
            else:
                rain_level = "low"
        irrigation = dew["ground_specific_dew_susceptibility"]["reported_irrigation"]
        irrigation_level = "unknown"
        if irrigation.get("available"):
            status = irrigation.get("irrigation_status")
            if status in ("irrigated", "partially_irrigated"):
                irrigation_level = "moderate"
            elif status == "not_irrigated":
                irrigation_level = "low"
            elif irrigation.get("last_irrigated_at") is not None:
                irrigation_level = "moderate"
        wetness_level = _max_level([dew_level, rain_level, irrigation_level])
        signals["dew_and_wetness"] = {
            "label": "Dew and surface wetness",
            "level": wetness_level,
            "basis": (
                f"Regional dew screening: {regional.get('screening_level')}; "
                f"24h forecast-history rainfall: {rain24.get('accumulation_mm')} mm "
                f"(complete={rain24.get('complete')}); "
                f"reported irrigation: {irrigation.get('irrigation_status')}."
            ),
            "source": "regional_dew_screening+recent_rainfall+reported_irrigation",
            "observed": False,
            "note": "Actual ground moisture is not measured; this signal does not infer grass wetness from humidity alone.",
        }

        raw_heat_level = heat.get("heat_persistence_level", "indeterminate")
        signals["heat_persistence"] = {
            "label": "Heat persistence",
            "level": raw_heat_level if raw_heat_level in ("low", "moderate", "high") else "unknown",
            "basis": "; ".join(heat.get("heat_persistence_basis", [])),
            "source": "modelled_forecast_and_historical_forecast_snapshots",
            "observed": False,
        }

        wind_variable = heat["forecast_conditions"]["summary"]["variables"]["wind_speed_10m"]
        wind_max = wind_variable.get("max")
        if wind_max is None:
            wind_level = "unknown"
            wind_basis = "No forecast wind speed is available for the practice horizon."
        elif wind_max >= 30.0:
            wind_level = "high"
            wind_basis = f"Forecast maximum wind speed {wind_max} km/h."
        elif wind_max >= 15.0:
            wind_level = "moderate"
            wind_basis = f"Forecast maximum wind speed {wind_max} km/h."
        else:
            wind_level = "low"
            wind_basis = f"Forecast maximum wind speed {wind_max} km/h."
        signals["wind"] = {
            "label": "Wind",
            "level": wind_level,
            "basis": wind_basis,
            "source": "modelled_forecast",
            "observed": False,
        }

        activity_factors = {
            "batting": ["dew_and_wetness", "heat_persistence", "air_quality"],
            "bowling": ["dew_and_wetness", "wind", "heat_persistence", "air_quality"],
            "fielding": ["dew_and_wetness", "heat_persistence", "air_quality", "wind"],
            "general_practice": ["dew_and_wetness", "heat_persistence", "air_quality", "wind"],
        }
        any_mock = bool(
            air_quality.get("contains_mock_data")
            or dew.get("contains_mock_data")
            or heat.get("contains_mock_data")
        )
        results: dict[str, Any] = {}
        for activity, names in activity_factors.items():
            factors = [{"signal": name, **signals[name]} for name in names]
            overall = _max_level([factor["level"] for factor in factors])
            impact = {
                "high": "elevated",
                "moderate": "moderate",
                "low": "low",
                "unknown": "indeterminate",
            }[overall]
            unknown_count = sum(1 for factor in factors if factor["level"] == "unknown")
            if overall == "unknown":
                confidence = {
                    "level": "unknown",
                    "basis": ["No sufficient environmental signals are available for this activity."],
                }
            elif any_mock:
                confidence = {
                    "level": "low",
                    "basis": [
                        "One or more signals use synthetic mock data.",
                        "Assessment is an experimental heuristic.",
                    ],
                }
            elif unknown_count:
                confidence = {
                    "level": "low",
                    "basis": [
                        f"{unknown_count} of {len(factors)} signals are unavailable.",
                        "Assessment is an experimental heuristic.",
                    ],
                }
            elif stale_observed and activity in ("batting", "bowling", "fielding", "general_practice"):
                confidence = {
                    "level": "low",
                    "basis": [
                        "Latest observed CPCB AQI is stale; air-quality signal uses an older reading.",
                        "Assessment is an experimental heuristic.",
                    ],
                }
            else:
                confidence = {
                    "level": "medium",
                    "basis": [
                        "All activity signals are available from observed or modelled sources.",
                        "Assessment is an experimental heuristic and not a ground measurement.",
                    ],
                }
            results[activity] = {
                "activity": activity,
                "impact_level": impact,
                "experimental": True,
                "heuristic": True,
                "validation_status": "experimental_heuristic",
                "not_medical_or_safety_guarantee": True,
                "factors": factors,
                "explanation": _activity_explanation(activity, factors, overall),
                "limitations": [
                    "Experimental heuristic based on recent environmental conditions; not validated against ground outcomes.",
                    "Not a medical, health or safety guarantee.",
                    "Actual ground moisture is not measured; dew and wetness signals use regional screening, recent rainfall and reported irrigation only.",
                ],
                "confidence": confidence,
            }
        return {
            "batting": results["batting"],
            "bowling": results["bowling"],
            "fielding": results["fielding"],
            "general_practice": results["general_practice"],
            "signals": signals,
            "experimental": True,
            "validation_status": "experimental_heuristic",
            "notes": [
                "Each activity assessment is separate and uses unique environmental signals combined by maximum severity, not by summing the same signal twice.",
                "These assessments are experimental heuristics and never medical or safety guarantees.",
            ],
        }

    # ------------------------------------------------------------------ data quality and provenance
    def _data_quality(
        self,
        observations: list[Any],
        snapshots: list[Any],
        series: ForecastSeries | None,
    ) -> dict[str, Any]:
        has_obs = bool(observations)
        has_snapshots = bool(snapshots)
        has_series = series is not None
        any_mock = (
            any(item.is_mock for item in observations)
            or any(item.is_mock for item in snapshots)
            or bool(series and series.is_mock)
        )
        if not (has_obs or has_snapshots or has_series):
            level = "unknown"
            basis = [
                "No historical observations, forecast snapshots or current forecast are stored for this ground."
            ]
        elif any_mock:
            level = "low"
            basis = [
                "One or more sources are synthetic mock data.",
                "Heuristic assessments are experimental until validated.",
            ]
        elif has_obs and has_snapshots and has_series:
            level = "medium"
            basis = [
                "Observed CPCB records, historical forecast snapshots and a current forecast are available.",
                "Heuristic assessments are experimental until validated against ground observations.",
            ]
        else:
            level = "low"
            basis = [
                "Only part of the historical observation, forecast snapshot or current forecast data is available.",
                "Heuristic assessments are experimental until validated.",
            ]
        return {
            "observed_vs_forecast": "Observed CPCB AQI records are kept separate from modelled forecast pollutant concentrations and from historical forecast snapshots.",
            "aqi_scale": "Observed CPCB AQI uses the Indian CPCB AQI scale (0-500). It is never converted to or mixed with US AQI. Modelled forecast pollutant concentrations use µg/m³.",
            "missing_values": "Missing values remain null and are never replaced with zero. Partial rainfall sums are marked incomplete.",
            "forecast_not_observation": "Current forecast weather and historical forecast snapshots are modelled values, not observed readings.",
            "double_counting": "Forecast snapshots are deduplicated to one value per target hour using the latest run issued at or before the target hour before trend, weather, dew and heat calculations.",
            "regional_vs_ground": "Regional weather is provider-grid model output and can be identical for grounds in the same grid cell. Ground-specific fields use only reported ground metadata. Actual ground moisture is reported only when measured.",
            "heuristic_label": "Trend direction, heat persistence, dew screening and cricket practice impact assessments are experimental heuristics until validated against ground observations.",
            "official_heat_index": "No official heat index is calculated.",
            "causation": "Historical weather conditions are shown as context only and do not prove the cause of pollution changes.",
            "confidence": {"level": level, "basis": basis},
        }

    def _provenance(
        self,
        ground: Ground,
        observations: list[Any],
        snapshots: list[Any],
        snapshot_meta: dict[str, int],
        series: ForecastSeries | None,
        observations_truncated: bool,
        snapshots_truncated: bool,
    ) -> dict[str, Any]:
        latest_obs = max(observations, key=lambda item: item.observed_at) if observations else None
        latest_snapshot = max(snapshots, key=lambda item: item.forecast_at) if snapshots else None
        latest_run = max(snapshots, key=lambda item: item.forecast_run_at) if snapshots else None
        latest_fetch = max(snapshots, key=lambda item: item.fetched_at) if snapshots else None
        return {
            "observations": {
                "sources": sorted({item.source for item in observations if item.source}),
                "source_types": sorted({item.source_type for item in observations if item.source_type}),
                "contains_mock_data": any(item.is_mock for item in observations),
                "record_count": len(observations),
                "latest_observed_at": to_iso(latest_obs.observed_at) if latest_obs else None,
                "latest_fetched_at": to_iso(latest_obs.fetched_at) if latest_obs else None,
            },
            "forecast_snapshots": {
                "sources": sorted({item.source for item in snapshots if item.source}),
                "source_types": sorted({item.source_type for item in snapshots if item.source_type}),
                "contains_mock_data": any(item.is_mock for item in snapshots),
                "raw_record_count": len(snapshots),
                "deduped_target_hours": snapshot_meta["deduped_target_hours"],
                "excluded_runs_after_target": snapshot_meta["excluded_runs_after_target"],
                "duplicate_target_hour_runs": snapshot_meta["duplicate_target_hour_runs"],
                "forecast_run_times": sorted({to_iso(item.forecast_run_at) for item in snapshots}),
                "latest_forecast_at": to_iso(latest_snapshot.forecast_at) if latest_snapshot else None,
                "latest_forecast_run_at": to_iso(latest_run.forecast_run_at) if latest_run else None,
                "latest_fetched_at": to_iso(latest_fetch.fetched_at) if latest_fetch else None,
            },
            "current_forecast": (
                {
                    "source": series.source,
                    "source_type": series.source_type,
                    "is_mock": series.is_mock,
                    "fetched_at": to_iso(series.fetched_at),
                    "validation_status": series.validation_status.value,
                    "weather_provenance": dict(series.weather_provenance or {}),
                }
                if series is not None
                else None
            ),
            "ground_metadata": {
                "source": "registered_ground_record",
                "updated_at": to_iso(ground.updated_at),
            },
            "ground_measurements": {
                "status": "none_stored",
                "note": "No ground moisture, grass temperature, local weather station or inspection measurements are integrated.",
            },
            "truncation": {
                "observations_truncated": observations_truncated,
                "forecast_snapshots_truncated": snapshots_truncated,
            },
        }

"""Forecast accuracy evaluation against subsequently available observations.

Forecasts and observations are matched only when both records exist for the same
ground, variable, compatible units and a documented timestamp tolerance. Missing
observations leave accuracy unavailable; forecasts are never treated as
observations.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta
from typing import Any

from app.config import Settings
from app.models.air_quality import (
    ALL_WEATHER_FIELDS,
    POLLUTANT_FIELDS,
    WEATHER_UNITS,
    ForecastSnapshotRecord,
    ObservedAQIRecord,
    ValidationStatus,
)
from app.models.ground import Ground, normalize_city
from app.repositories.base import Repository
from app.utils.datetime_utils import ensure_utc, to_iso, utc_now

MIN_SAMPLE_COUNT = 30
HORIZON_SAMPLE_COUNT = 30
TIMESTAMP_TOLERANCE_MINUTES = 30
SUPPORTED_VARIABLES = list(POLLUTANT_FIELDS) + list(ALL_WEATHER_FIELDS) + ["cpcb_aqi"]

FORECAST_VARIABLE_UNITS = {**{field: "µg/m³" for field in POLLUTANT_FIELDS}, **WEATHER_UNITS}
OBSERVED_VARIABLE_UNITS = {
    "cpcb_aqi": "CPCB AQI (Indian CPCB scale, 0-500)",
    "pm2_5": "µg/m³",
    "pm10": "µg/m³",
    "ozone": "µg/m³",
    "nitrogen_dioxide": "µg/m³",
    **WEATHER_UNITS,
}


class ForecastAccuracyService:
    def __init__(self, repository: Repository, settings: Settings, *, now_fn=utc_now) -> None:
        self.repository = repository
        self.settings = settings
        self.now_fn = now_fn

    # ------------------------------------------------------------------ public
    def evaluate_ground(
        self,
        ground: Ground,
        *,
        variable: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        forecast_horizon: int | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        current = ensure_utc(now or self.now_fn())
        start_utc = ensure_utc(start) if start is not None else current - timedelta(days=30)
        end_utc = ensure_utc(end) if end is not None else current
        if start_utc >= end_utc:
            raise ValueError("start must be before end.")

        variables = [variable] if variable else list(SUPPORTED_VARIABLES)
        variables = [item for item in variables if item in SUPPORTED_VARIABLES]
        if variable is not None and variable not in SUPPORTED_VARIABLES:
            raise ValueError(f"Unsupported variable '{variable}'.")

        snapshots = self._collect_snapshots(ground.ground_id, start_utc, end_utc)
        observations = self._collect_observations(ground.ground_id, start_utc, end_utc)

        matched_by_variable: dict[str, list[dict[str, Any]]] = {var: [] for var in variables}
        seen: set[tuple[Any, ...]] = set()
        for snapshot in snapshots:
            if snapshot.forecast_run_at > snapshot.forecast_at:
                continue
            lead_hours = (snapshot.forecast_at - snapshot.forecast_run_at).total_seconds() / 3600.0
            if lead_hours < 0:
                continue
            if forecast_horizon is not None and lead_hours > forecast_horizon:
                continue

            nearest_observation = self._nearest_observation(observations, snapshot.forecast_at)
            if nearest_observation is None:
                continue

            for var in variables:
                forecast_value = getattr(snapshot, var, None)
                if forecast_value is None and var not in ("cpcb_aqi",):
                    # Allow cpcb_aqi to be read from subindices only, but no forecast field exists.
                    pass
                if var == "cpcb_aqi":
                    # No forecast variable corresponds to CPCB AQI; never fabricate one.
                    continue
                forecast_value = getattr(snapshot, var, None)
                if forecast_value is None:
                    continue
                observed_value = self._observation_value(nearest_observation, var)
                if observed_value is None:
                    continue
                if not self._units_compatible(var, snapshot):
                    continue
                key = (snapshot.ground_id, var, snapshot.forecast_at, snapshot.forecast_run_at, nearest_observation.observed_at)
                if key in seen:
                    continue
                seen.add(key)
                error = float(forecast_value) - float(observed_value)
                matched_by_variable[var].append(
                    {
                        "ground_id": ground.ground_id,
                        "variable": var,
                        "unit": FORECAST_VARIABLE_UNITS.get(var),
                        "forecast_value": float(forecast_value),
                        "observed_value": float(observed_value),
                        "error": error,
                        "absolute_error": abs(error),
                        "forecast_at": to_iso(snapshot.forecast_at),
                        "forecast_run_at": to_iso(snapshot.forecast_run_at),
                        "lead_time_hours": round(lead_hours, 4),
                        "observation_at": to_iso(nearest_observation.observed_at),
                        "observation_source": nearest_observation.source,
                        "forecast_source": snapshot.source,
                        "forecast_model": snapshot.model_metadata,
                        "evaluated_at": to_iso(current),
                    }
                )

        variable_results: dict[str, Any] = {}
        insufficient: list[dict[str, Any]] = []
        not_evaluated_reasons: list[str] = []
        evaluated_count = 0
        for var in variables:
            pairs = matched_by_variable[var]
            n = len(pairs)
            if n == 0:
                status = "NOT_EVALUATED"
                reason = "No forecast and observation records with matching variable, timestamp and compatible units were found."
                not_evaluated_reasons.append(f"{var}: {reason}")
            elif n < MIN_SAMPLE_COUNT:
                status = "INSUFFICIENT_DATA"
                insufficient.append(
                    {
                        "variable": var,
                        "matched_sample_count": n,
                        "required_sample_count": MIN_SAMPLE_COUNT,
                        "reason": "Matched sample count is below the minimum required for published accuracy metrics.",
                    }
                )
            else:
                status = "EVALUATED"
                evaluated_count += 1

            metrics = self._metrics_for_pairs(pairs) if n >= MIN_SAMPLE_COUNT else None
            by_horizon = self._by_horizon(pairs)
            variable_results[var] = {
                "variable": var,
                "unit": FORECAST_VARIABLE_UNITS.get(var),
                "matched_sample_count": n,
                "required_sample_count": MIN_SAMPLE_COUNT,
                "status": status,
                "metrics": metrics,
                "by_horizon": by_horizon,
                "notes": self._variable_notes(var, n),
            }

        overall_status = "EVALUATED" if evaluated_count else ("INSUFFICIENT_DATA" if insufficient else "NOT_EVALUATED")

        source_identities = sorted({item.source for item in snapshots if item.source})
        model_identities = sorted({str(item.model_metadata) for item in snapshots})
        observation_sources = sorted({item.source for item in observations if item.source})

        return {
            "ground": ground.model_dump(mode="json"),
            "generated_at": to_iso(current),
            "evaluated_at": to_iso(current),
            "evaluation_status": overall_status,
            "supported_variables": SUPPORTED_VARIABLES,
            "variables": variable_results,
            "insufficient_data": insufficient,
            "not_evaluated_reasons": not_evaluated_reasons,
            "matched_sample_count": sum(len(matched_by_variable[var]) for var in variables),
            "required_sample_count": MIN_SAMPLE_COUNT,
            "evaluation_range": {
                "start": to_iso(start_utc),
                "end": to_iso(end_utc),
            },
            "forecast_horizon_hours": forecast_horizon,
            "timestamp_tolerance_minutes": TIMESTAMP_TOLERANCE_MINUTES,
            "source_identity": {
                "forecast_sources": source_identities,
                "forecast_source_types": sorted({item.source_type for item in snapshots if item.source_type}),
                "contains_mock_forecast": any(item.is_mock for item in snapshots),
            },
            "model_identities": model_identities,
            "observation_source": {
                "sources": observation_sources,
                "source_types": sorted({item.source_type for item in observations if item.source_type}),
                "contains_mock_observation": any(item.is_mock for item in observations),
                "available": bool(observations),
            },
            "notes": [
                "Forecast accuracy is calculated only from matched forecast and observation records.",
                "Forecasts are not treated as observations.",
                "MAPE is reported only when every matched observed value is non-zero.",
                "No accuracy metric is reported for variables without genuine matching observations.",
            ],
        }

    def evaluate_city(
        self,
        city: str,
        *,
        variable: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        forecast_horizon: int | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        current = ensure_utc(now or self.now_fn())
        city_key = normalize_city(city)
        grounds = self.repository.list_grounds(city=city_key)
        results = [
            self.evaluate_ground(
                ground,
                variable=variable,
                start=start,
                end=end,
                forecast_horizon=forecast_horizon,
                now=current,
            )
            for ground in grounds
        ]
        return {
            "city": city_key,
            "generated_at": to_iso(current),
            "count": len(results),
            "grounds": results,
        }

    def evaluation_history(
        self,
        ground: Ground,
        *,
        variable: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int = 50,
        cursor: str | None = None,
        forecast_horizon: int | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        current = ensure_utc(now or self.now_fn())
        if limit < 1 or limit > 200:
            raise ValueError("limit must be between 1 and 200.")
        start_utc = ensure_utc(start) if start is not None else current - timedelta(days=30)
        end_utc = ensure_utc(end) if end is not None else current
        if start_utc >= end_utc:
            raise ValueError("start must be before end.")

        result = self.evaluate_ground(
            ground,
            variable=variable,
            start=start_utc,
            end=end_utc,
            forecast_horizon=forecast_horizon,
            now=current,
        )
        samples = []
        for var, info in result["variables"].items():
            # Rebuild samples from evaluate? evaluate does not retain samples in result.
            pass
        # Collect samples separately to avoid recomputing metrics only.
        snapshots = self._collect_snapshots(ground.ground_id, start_utc, end_utc)
        observations = self._collect_observations(ground.ground_id, start_utc, end_utc)
        variables = [variable] if variable else list(SUPPORTED_VARIABLES)
        variables = [item for item in variables if item in SUPPORTED_VARIABLES]
        samples = self._collect_samples(ground, variables, snapshots, observations, forecast_horizon)

        offset = self._decode_offset(cursor)
        page = samples[offset : offset + limit]
        next_offset = offset + len(page)
        has_more = next_offset < len(samples)
        next_cursor = self._encode_offset(next_offset) if has_more else None

        return {
            "ground": ground.model_dump(mode="json"),
            "generated_at": to_iso(current),
            "evaluation_range": {"start": to_iso(start_utc), "end": to_iso(end_utc)},
            "count": len(page),
            "total_matched_samples": len(samples),
            "samples": page,
            "pagination": {
                "limit": limit,
                "has_more": has_more,
                "next_cursor": next_cursor,
            },
        }

    def accuracy_by_horizon(
        self,
        ground: Ground,
        *,
        variable: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        current = ensure_utc(now or self.now_fn())
        result = self.evaluate_ground(ground, variable=variable, start=start, end=end, now=current)
        horizons = {}
        for var, info in result["variables"].items():
            horizons[var] = info["by_horizon"]
        return {
            "ground": ground.model_dump(mode="json"),
            "generated_at": to_iso(current),
            "variables": list(result["variables"].keys()),
            "by_horizon": horizons,
            "evaluation_range": result["evaluation_range"],
        }

    # ------------------------------------------------------------------ helpers
    def _collect_samples(self, ground, variables, snapshots, observations, forecast_horizon):
        samples = []
        seen = set()
        for snapshot in snapshots:
            if snapshot.forecast_run_at > snapshot.forecast_at:
                continue
            lead_hours = (snapshot.forecast_at - snapshot.forecast_run_at).total_seconds() / 3600.0
            if lead_hours < 0:
                continue
            if forecast_horizon is not None and lead_hours > forecast_horizon:
                continue
            obs = self._nearest_observation(observations, snapshot.forecast_at)
            if obs is None:
                continue
            for var in variables:
                if var == "cpcb_aqi":
                    continue
                fval = getattr(snapshot, var, None)
                oval = self._observation_value(obs, var)
                if fval is None or oval is None:
                    continue
                if not self._units_compatible(var, snapshot):
                    continue
                key = (var, snapshot.forecast_at, snapshot.forecast_run_at, obs.observed_at)
                if key in seen:
                    continue
                seen.add(key)
                error = float(fval) - float(oval)
                samples.append(
                    {
                        "variable": var,
                        "unit": FORECAST_VARIABLE_UNITS.get(var),
                        "forecast_value": float(fval),
                        "observed_value": float(oval),
                        "error": error,
                        "absolute_error": abs(error),
                        "forecast_at": to_iso(snapshot.forecast_at),
                        "forecast_run_at": to_iso(snapshot.forecast_run_at),
                        "lead_time_hours": round(lead_hours, 4),
                        "lead_time_bin": self._lead_bin(lead_hours),
                        "observation_at": to_iso(obs.observed_at),
                        "observation_source": obs.source,
                        "forecast_source": snapshot.source,
                    }
                )
        samples.sort(key=lambda item: (item["forecast_at"], item["forecast_run_at"], item["variable"]))
        return samples

    def _metrics_for_pairs(self, pairs: list[dict[str, Any]]) -> dict[str, Any] | None:
        if not pairs:
            return None
        n = len(pairs)
        errors = [item["error"] for item in pairs]
        mae = sum(abs(error) for error in errors) / n
        rmse = math.sqrt(sum(error * error for error in errors) / n)
        mbe = sum(errors) / n
        observed_values = [item["observed_value"] for item in pairs]
        if all(value != 0 for value in observed_values):
            mape = sum(abs(item["error"]) / abs(item["observed_value"]) * 100.0 for item in pairs) / n
        else:
            mape = None
        return {
            "mae": round(mae, 6),
            "rmse": round(rmse, 6),
            "mbe": round(mbe, 6),
            "mape_percent": (round(mape, 6) if mape is not None else None),
            "sample_count": n,
            "unit": pairs[0]["unit"],
        }

    def _by_horizon(self, pairs: list[dict[str, Any]]) -> dict[str, Any]:
        bins: dict[str, list[dict[str, Any]]] = {
            "0-6h": [],
            "6-12h": [],
            "12-24h": [],
            "24-48h": [],
            "48h+": [],
        }
        for pair in pairs:
            bins[self._lead_bin(pair["lead_time_hours"])].append(pair)
        result = {}
        for name, items in bins.items():
            n = len(items)
            result[name] = {
                "sample_count": n,
                "metrics": self._metrics_for_pairs(items) if n >= HORIZON_SAMPLE_COUNT else None,
                "status": "EVALUATED" if n >= HORIZON_SAMPLE_COUNT else ("INSUFFICIENT_DATA" if n else "NOT_EVALUATED"),
            }
        return result

    @staticmethod
    def _lead_bin(lead_hours: float) -> str:
        if lead_hours < 6:
            return "0-6h"
        if lead_hours < 12:
            return "6-12h"
        if lead_hours < 24:
            return "12-24h"
        if lead_hours < 48:
            return "24-48h"
        return "48h+"

    def _nearest_observation(self, observations, target: datetime):
        tolerance = timedelta(minutes=TIMESTAMP_TOLERANCE_MINUTES)
        candidates = [item for item in observations if abs(item.observed_at - target) <= tolerance]
        if not candidates:
            return None
        return min(candidates, key=lambda item: (abs(item.observed_at - target).total_seconds(), item.observed_at))

    def _observation_value(self, observed: ObservedAQIRecord, variable: str):
        if variable == "cpcb_aqi":
            return observed.cpcb_aqi
        if hasattr(observed, variable):
            value = getattr(observed, variable)
            if value is not None:
                return value
        if variable in (observed.pollutant_subindices or {}):
            return observed.pollutant_subindices.get(variable)
        return None

    def _units_compatible(self, variable: str, snapshot: ForecastSnapshotRecord) -> bool:
        forecast_unit = snapshot.hourly_units.get(variable)
        if forecast_unit is None:
            forecast_unit = FORECAST_VARIABLE_UNITS.get(variable)
        observed_unit = OBSERVED_VARIABLE_UNITS.get(variable)
        if observed_unit is None:
            return False
        if forecast_unit is None:
            return False
        return forecast_unit == observed_unit

    def _variable_notes(self, variable: str, sample_count: int) -> list[str]:
        notes = []
        if variable == "cpcb_aqi":
            notes.append("CPCB AQI is not compared with forecast concentrations because no forecast AQI variable exists.")
        if sample_count < MIN_SAMPLE_COUNT:
            notes.append("Insufficient matched samples for published accuracy metrics.")
        return notes

    def _collect_observations(self, ground_id: str, start: datetime, end: datetime):
        items = []
        cursor = None
        while True:
            page = self.repository.list_observations(ground_id, start=start, end=end, limit=200, cursor=cursor)
            items.extend(page.items)
            cursor = page.next_cursor
            if cursor is None:
                break
            if len(items) >= 10000:
                break
        return items

    def _collect_snapshots(self, ground_id: str, start: datetime, end: datetime):
        items = []
        cursor = None
        while True:
            page = self.repository.list_forecast_snapshots(ground_id, start=start, end=end, limit=200, cursor=cursor)
            items.extend(page.items)
            cursor = page.next_cursor
            if cursor is None:
                break
            if len(items) >= 10000:
                break
        return items

    @staticmethod
    def _decode_offset(cursor: str | None) -> int:
        if cursor is None:
            return 0
        try:
            from app.repositories.history import decode_cursor
            payload = decode_cursor(cursor)
            offset = payload.get("offset")
            if not isinstance(offset, int) or offset < 0:
                raise ValueError("bad")
            return offset
        except Exception as exc:
            raise ValueError("Invalid cursor.") from exc

    @staticmethod
    def _encode_offset(offset: int) -> str:
        from app.repositories.history import encode_cursor
        return encode_cursor({"offset": offset})

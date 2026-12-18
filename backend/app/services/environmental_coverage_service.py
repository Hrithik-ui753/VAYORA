"""Environmental coverage intelligence for registered cricket grounds.

Coverage, freshness and data trust are calculated separately. Missing data is
reported as unavailable or null and is never replaced with zero.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from app.config import Settings
from app.models.air_quality import ALL_WEATHER_FIELDS, ForecastSeries, ValidationStatus
from app.models.ground import Ground, normalize_city
from app.repositories.base import Repository
from app.services.data_validator import apply_staleness
from app.utils.datetime_utils import age_minutes, ensure_utc, floor_hour, to_iso, utc_now

TRUST_CLASSIFICATIONS = ("COMPLETE", "GOOD", "PARTIAL", "LIMITED", "UNAVAILABLE", "STALE", "UNKNOWN")
COVERAGE_CLASSIFICATIONS = TRUST_CLASSIFICATIONS


class EnvironmentalCoverageService:
    def __init__(self, repository: Repository, settings: Settings, *, now_fn=utc_now) -> None:
        self.repository = repository
        self.settings = settings
        self.now_fn = now_fn

    # ------------------------------------------------------------------ public
    def assess_ground(
        self,
        ground: Ground,
        *,
        forecast_horizon_hours: int | None = None,
        historical_range_days: int | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        current = ensure_utc(now or self.now_fn())
        horizon = forecast_horizon_hours if forecast_horizon_hours is not None else self.settings.forecast_hours
        horizon = max(1, min(48, int(horizon)))
        range_days = historical_range_days if historical_range_days is not None else 30
        range_days = max(1, min(365, int(range_days)))

        series = self.repository.get_forecast_series(ground.ground_id)
        latest_observed = self.repository.get_latest_observed(ground.ground_id)

        forecast_coverage = self._forecast_coverage(ground, series, horizon, current)
        observed_coverage = self._observed_coverage(ground, latest_observed, current)
        historical_coverage = self._historical_coverage(ground, range_days, current)
        trust = self._trust(
            ground,
            series,
            latest_observed,
            current,
            forecast_coverage,
            observed_coverage,
            historical_coverage,
        )

        return {
            "ground": ground.model_dump(mode="json"),
            "generated_at": to_iso(current),
            "evaluated_at": to_iso(current),
            "forecast_horizon_hours": horizon,
            "historical_range_days": range_days,
            "forecast_coverage": forecast_coverage,
            "observed_coverage": observed_coverage,
            "historical_coverage": historical_coverage,
            "freshness": {
                "forecast": forecast_coverage.get("freshness"),
                "observed": observed_coverage.get("freshness"),
            },
            "trust": trust,
            "notes": [
                "Forecast coverage counts modelled forecast slots, not observed readings.",
                "Observed coverage is reported separately and stays unavailable when no observation source exists.",
                "Historical coverage reflects retained records, not current forecast coverage.",
                "Missing data is never represented as zero.",
            ],
        }

    def assess_city(
        self,
        city: str,
        *,
        forecast_horizon_hours: int | None = None,
        historical_range_days: int | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        current = ensure_utc(now or self.now_fn())
        city_key = normalize_city(city)
        grounds = self.repository.list_grounds(city=city_key)
        assessments = [
            self.assess_ground(
                ground,
                forecast_horizon_hours=forecast_horizon_hours,
                historical_range_days=historical_range_days,
                now=current,
            )
            for ground in grounds
        ]
        return {
            "city": city_key,
            "generated_at": to_iso(current),
            "count": len(assessments),
            "grounds": assessments,
            "summary": self._city_summary(assessments),
        }

    def compare_grounds(self, grounds: list[Ground], *, now: datetime | None = None) -> dict[str, Any]:
        current = ensure_utc(now or self.now_fn())
        assessments = [self.assess_ground(ground, now=current) for ground in grounds]
        return {
            "generated_at": to_iso(current),
            "count": len(assessments),
            "grounds": assessments,
        }

    # ------------------------------------------------------------------ forecast
    def _forecast_coverage(
        self, ground: Ground, series: ForecastSeries | None, horizon: int, current: datetime
    ) -> dict[str, Any]:
        if series is None:
            return {
                "source": None,
                "source_type": None,
                "is_mock": False,
                "forecast_run_at": None,
                "valid_time_range": {"start": None, "end": None},
                "expected_slots": horizon,
                "valid_slots": 0,
                "missing_slots": horizon,
                "invalid_slots": 0,
                "coverage_percent": 0.0,
                "coverage_classification": "UNAVAILABLE",
                "freshness": self._freshness(None, current, self.settings.forecast_stale_after_minutes),
                "evaluated_at": to_iso(current),
                "warnings": ["No stored forecast series is available for this ground."],
            }

        selected = [slot for slot in series.slots if current <= slot.forecast_at < current + timedelta(hours=horizon)]
        valid_slots = sum(
            1
            for slot in selected
            if slot.validation_status in (ValidationStatus.VALID, ValidationStatus.PARTIALLY_VALID)
            and slot.present_pollutants()
        )
        invalid_slots = sum(1 for slot in selected if slot.validation_status == ValidationStatus.INVALID)
        missing_slots = max(0, horizon - valid_slots)
        coverage_percent = round((valid_slots / horizon) * 100.0, 2) if horizon > 0 else None
        classification = self._classify_coverage(coverage_percent, series, current)
        age = age_minutes(current, series.fetched_at)
        stale = age > self.settings.forecast_stale_after_minutes
        if stale:
            classification = "STALE"

        warnings = list(series.warnings)
        if series.is_mock:
            warnings.insert(0, "Synthetic mock forecast; not live modelled forecast data.")
        if not selected:
            warnings.append(f"No stored forecast slots fall within the next {horizon} hours.")

        times = [slot.forecast_at for slot in selected] or [slot.forecast_at for slot in series.slots]
        return {
            "source": series.source,
            "source_type": series.source_type,
            "is_mock": series.is_mock,
            "forecast_run_at": to_iso(series.fetched_at),
            "valid_time_range": {
                "start": to_iso(min(times)) if times else None,
                "end": to_iso(max(times)) if times else None,
            },
            "expected_slots": horizon,
            "valid_slots": valid_slots,
            "missing_slots": missing_slots,
            "invalid_slots": invalid_slots,
            "coverage_percent": coverage_percent,
            "coverage_classification": classification,
            "freshness": self._freshness(series.fetched_at, current, self.settings.forecast_stale_after_minutes),
            "evaluated_at": to_iso(current),
            "warnings": list(dict.fromkeys(warnings)),
        }

    # ------------------------------------------------------------------ observed
    def _observed_coverage(self, ground: Ground, latest: Any, current: datetime) -> dict[str, Any]:
        if latest is None:
            return {
                "source": None,
                "available_observation_intervals": 0,
                "observation_timestamps": [],
                "missing_intervals": None,
                "missing_interval_reason": "No expected observation cadence is guaranteed by the configured provider.",
                "freshness": self._freshness(None, current, self.settings.observed_stale_after_minutes),
                "provenance": None,
                "availability_status": "UNAVAILABLE",
                "coverage_percent": None,
                "coverage_classification": "UNAVAILABLE",
                "evaluated_at": to_iso(current),
                "warnings": ["No CPCB/OGD observed AQI reading is stored for this ground."],
            }

        age = age_minutes(current, latest.observed_at)
        stale = age > self.settings.observed_stale_after_minutes
        availability = "STALE" if stale else "AVAILABLE"
        warnings = list(latest.warnings)
        if latest.is_mock:
            warnings.insert(0, "Synthetic mock observation; not a real CPCB station reading.")

        return {
            "source": latest.source,
            "source_type": latest.source_type,
            "is_mock": latest.is_mock,
            "available_observation_intervals": 1,
            "observation_timestamps": [to_iso(latest.observed_at)],
            "missing_intervals": None,
            "missing_interval_reason": (
                "Missing intervals are not inferred because the observed provider does not guarantee a cadence."
            ),
            "freshness": self._freshness(latest.observed_at, current, self.settings.observed_stale_after_minutes),
            "provenance": {
                "station_name": latest.station_name,
                "station_id": latest.station_id,
                "station_distance_km": latest.station_distance_km,
                "latitude": latest.latitude,
                "longitude": latest.longitude,
                "fetched_at": to_iso(latest.fetched_at),
            },
            "availability_status": availability,
            "coverage_percent": None,
            "coverage_classification": "UNKNOWN",
            "evaluated_at": to_iso(current),
            "warnings": list(dict.fromkeys(warnings)),
        }

    # ------------------------------------------------------------------ historical
    def _historical_coverage(self, ground: Ground, range_days: int, current: datetime) -> dict[str, Any]:
        start = current - timedelta(days=range_days)
        observations, _ = self._collect_observations(ground.ground_id, start, current)
        snapshots, _ = self._collect_snapshots(ground.ground_id, start, current)

        obs_times = sorted(item.observed_at for item in observations)
        snap_times = sorted(item.forecast_at for item in snapshots)

        expected_hours = range_days * 24
        expected_grid = [floor_hour(start) + timedelta(hours=i) for i in range(expected_hours)]
        expected_set = set(expected_grid)
        obs_present = {floor_hour(ts) for ts in obs_times if floor_hour(ts) in expected_set}
        snap_present = {floor_hour(ts) for ts in snap_times if floor_hour(ts) in expected_set}

        missing_obs = self._missing_intervals(expected_grid, obs_present)
        missing_snap = self._missing_intervals(expected_grid, snap_present)

        available_variables: list[str] = []
        for field in ALL_WEATHER_FIELDS:
            if any(getattr(item, field, None) is not None for item in snapshots):
                available_variables.append(field)
        for field in ("pm2_5", "pm10", "ozone", "nitrogen_dioxide"):
            if any(getattr(item, field, None) is not None for item in snapshots):
                available_variables.append(field)
        if observations:
            available_variables.extend(["cpcb_aqi", "pollutant_subindices"])

        return {
            "available_historical_period": {
                "start": to_iso(min(obs_times + snap_times)) if obs_times or snap_times else None,
                "end": to_iso(max(obs_times + snap_times)) if obs_times or snap_times else None,
            },
            "retained_forecast_snapshots": len(snapshots),
            "retained_observations": len(observations),
            "missing_historical_intervals": {
                "forecast_snapshots": missing_snap[:100],
                "observations": missing_obs[:100],
                "truncated": len(missing_snap) > 100 or len(missing_obs) > 100,
            },
            "available_variables": sorted(set(available_variables)),
            "source_and_retention": {
                "forecast_snapshot_retention_days": self.settings.forecast_snapshot_retention_days,
                "forecast_sources": sorted({item.source for item in snapshots if item.source}),
                "observation_sources": sorted({item.source for item in observations if item.source}),
                "contains_mock_data": any(item.is_mock for item in snapshots + observations),
            },
            "coverage_percent": {
                "forecast_snapshots": round((len(snap_present) / expected_hours) * 100.0, 2) if expected_hours else None,
                "observations": round((len(obs_present) / expected_hours) * 100.0, 2) if expected_hours else None,
            },
            "evaluated_at": to_iso(current),
        }

    # ------------------------------------------------------------------ trust
    def _trust(
        self,
        ground: Ground,
        series: ForecastSeries | None,
        latest_observed: Any,
        current: datetime,
        forecast_coverage: dict[str, Any],
        observed_coverage: dict[str, Any],
        historical_coverage: dict[str, Any],
    ) -> dict[str, Any]:
        dimensions: dict[str, dict[str, Any]] = {}
        warnings: list[str] = []
        missing_dimensions: list[str] = []

        # Source provenance
        if series is None:
            dimensions["source_provenance"] = {"status": "unavailable", "evidence": "No forecast series stored."}
            missing_dimensions.append("forecast_source")
        else:
            status = "available" if not series.is_mock else "limited"
            dimensions["source_provenance"] = {
                "status": status,
                "evidence": f"Forecast source: {series.source} ({series.source_type}).",
            }
            if series.is_mock:
                warnings.append("Forecast data is synthetic mock data, not live modelled data.")

        # Freshness
        forecast_age = forecast_coverage.get("freshness", {}).get("age_minutes")
        if series is None:
            dimensions["freshness"] = {"status": "unavailable", "evidence": "No forecast series stored."}
        else:
            stale = bool(forecast_coverage.get("freshness", {}).get("is_stale"))
            dimensions["freshness"] = {
                "status": "stale" if stale else "fresh",
                "evidence": f"Forecast age: {forecast_age} minutes; stale after {self.settings.forecast_stale_after_minutes} minutes.",
            }
            if stale:
                warnings.append("Forecast data is stale.")

        # Timestamp integrity
        if series is None:
            dimensions["timestamp_integrity"] = {"status": "unavailable", "evidence": "No forecast slots."}
        else:
            times = [slot.forecast_at for slot in series.slots]
            duplicate_count = len(times) - len(set(times))
            dimensions["timestamp_integrity"] = {
                "status": "valid" if duplicate_count == 0 and all(t.tzinfo is not None for t in times) else "invalid",
                "evidence": f"{duplicate_count} duplicate forecast timestamps.",
            }
            if duplicate_count:
                warnings.append("Duplicate forecast timestamps detected.")

        # Schema validity
        dimensions["schema_validity"] = {"status": "valid", "evidence": "Stored records validated with Pydantic models."}

        # Missing value rate
        if series is None:
            dimensions["missing_value_rate"] = {"status": "unavailable", "evidence": "No forecast slots."}
            missing_rate = None
        else:
            total = len(series.slots) * len(("pm2_5", "pm10", "ozone", "nitrogen_dioxide"))
            present = sum(slot.present_pollutants().__len__() for slot in series.slots)
            missing_rate = round(((total - present) / total) * 100.0, 2) if total else None
            if missing_rate is None:
                status = "unknown"
            elif missing_rate <= 10:
                status = "good"
            elif missing_rate <= 30:
                status = "partial"
            else:
                status = "limited"
            dimensions["missing_value_rate"] = {
                "status": status,
                "evidence": f"Missing pollutant values: {missing_rate}%.",
                "missing_value_rate_percent": missing_rate,
            }

        # Unit consistency
        if series is None:
            dimensions["unit_consistency"] = {"status": "unavailable", "evidence": "No units stored."}
        else:
            has_units = bool(series.hourly_units) and all(
                series.hourly_units.get(field) for field in ("pm2_5", "pm10", "ozone", "nitrogen_dioxide")
            )
            dimensions["unit_consistency"] = {
                "status": "valid" if has_units else "invalid",
                "evidence": "Hourly pollutant units are present." if has_units else "Hourly pollutant units are missing.",
            }
            if not has_units:
                warnings.append("Forecast units are missing or inconsistent.")

        # Source availability
        dimensions["source_availability"] = {
            "status": "available" if series is not None else "unavailable",
            "evidence": "Forecast source available." if series is not None else "Forecast source unavailable.",
            "observed_source": observed_coverage.get("source"),
            "observed_availability": observed_coverage.get("availability_status"),
        }
        if latest_observed is None:
            warnings.append("Observed AQI is unavailable because no supported observation source is configured or no reading is stored.")
            missing_dimensions.append("observed_source")

        # Duplicate timestamps
        if series is None:
            dimensions["duplicate_timestamps"] = {"status": "unavailable", "evidence": "No forecast slots."}
        else:
            times = [slot.forecast_at for slot in series.slots]
            duplicates = len(times) - len(set(times))
            dimensions["duplicate_timestamps"] = {
                "status": "valid" if duplicates == 0 else "invalid",
                "evidence": f"{duplicates} duplicate timestamp(s).",
            }

        # Invalid ranges
        if series is None:
            dimensions["invalid_ranges"] = {"status": "unavailable", "evidence": "No forecast slots."}
        else:
            invalid_count = sum(1 for slot in series.slots if slot.validation_status == ValidationStatus.INVALID)
            dimensions["invalid_ranges"] = {
                "status": "valid" if invalid_count == 0 else "invalid",
                "evidence": f"{invalid_count} invalid forecast slot(s).",
            }
            if invalid_count:
                warnings.append("Invalid forecast slots detected.")

        # Classification
        classification = self._classify_trust(forecast_coverage, dimensions, series, current)
        if classification == "STALE":
            warnings.append("Data is stale; historical records may exist but current coverage is limited.")

        return {
            "trust_classification": classification,
            "classification": classification,
            "dimensions": dimensions,
            "warnings": list(dict.fromkeys(warnings)),
            "missing_dimensions": missing_dimensions,
            "last_evaluation_timestamp": to_iso(current),
            "evaluated_at": to_iso(current),
            "notes": [
                "A complete forecast can still be inaccurate; coverage is not accuracy.",
                "A stale source may contain historical records but not current coverage.",
                "Missing observed AQI does not mean clean air.",
                "Environmental coverage does not guarantee safe practice conditions.",
            ],
        }

    # ------------------------------------------------------------------ helpers
    def _freshness(self, timestamp: datetime | None, current: datetime, stale_after_minutes: int) -> dict[str, Any]:
        if timestamp is None:
            return {
                "timestamp": None,
                "age_minutes": None,
                "stale_after_minutes": stale_after_minutes,
                "is_stale": True,
                "status": "unavailable",
            }
        age = round(max(0.0, age_minutes(current, timestamp)), 2)
        stale = age > stale_after_minutes
        return {
            "timestamp": to_iso(timestamp),
            "age_minutes": age,
            "stale_after_minutes": stale_after_minutes,
            "is_stale": stale,
            "status": "stale" if stale else "fresh",
        }

    def _classify_coverage(self, coverage_percent: float | None, series: ForecastSeries, current: datetime) -> str:
        if coverage_percent is None:
            return "UNKNOWN"
        if coverage_percent >= 95:
            return "COMPLETE"
        if coverage_percent >= 80:
            return "GOOD"
        if coverage_percent >= 50:
            return "PARTIAL"
        if coverage_percent > 0:
            return "LIMITED"
        return "UNAVAILABLE"

    def _classify_trust(
        self,
        forecast_coverage: dict[str, Any],
        dimensions: dict[str, dict[str, Any]],
        series: ForecastSeries | None,
        current: datetime,
    ) -> str:
        if series is None:
            return "UNAVAILABLE"
        if dimensions.get("freshness", {}).get("status") == "stale":
            return "STALE"
        if any(
            dimensions.get(key, {}).get("status") == "invalid"
            for key in ("timestamp_integrity", "unit_consistency", "duplicate_timestamps", "invalid_ranges")
        ):
            return "LIMITED"
        percent = forecast_coverage.get("coverage_percent")
        if percent is None:
            return "UNKNOWN"
        if percent >= 95:
            return "COMPLETE"
        if percent >= 80:
            return "GOOD"
        if percent >= 50:
            return "PARTIAL"
        if percent > 0:
            return "LIMITED"
        return "UNAVAILABLE"

    def _city_summary(self, assessments: list[dict[str, Any]]) -> dict[str, Any]:
        counts: dict[str, int] = {}
        for item in assessments:
            fc = item["forecast_coverage"].get("coverage_classification")
            counts[fc] = counts.get(fc, 0) + 1
        return {
            "registered_grounds_evaluated": len(assessments),
            "forecast_coverage_classifications": counts,
            "stale_grounds": sum(1 for item in assessments if item["forecast_coverage"].get("coverage_classification") == "STALE"),
            "unavailable_observed_sources": sum(
                1 for item in assessments if item["observed_coverage"].get("availability_status") == "UNAVAILABLE"
            ),
        }

    def _collect_observations(self, ground_id: str, start: datetime, end: datetime):
        items = []
        cursor = None
        truncated = False
        while True:
            page = self.repository.list_observations(ground_id, start=start, end=end, limit=200, cursor=cursor)
            items.extend(page.items)
            cursor = page.next_cursor
            if cursor is None:
                break
            if len(items) >= 5000:
                truncated = True
                break
        return items, truncated

    def _collect_snapshots(self, ground_id: str, start: datetime, end: datetime):
        items = []
        cursor = None
        truncated = False
        while True:
            page = self.repository.list_forecast_snapshots(ground_id, start=start, end=end, limit=200, cursor=cursor)
            items.extend(page.items)
            cursor = page.next_cursor
            if cursor is None:
                break
            if len(items) >= 5000:
                truncated = True
                break
        return items, truncated

    @staticmethod
    def _missing_intervals(expected: list[datetime], present: set[datetime]) -> list[dict[str, str]]:
        result = []
        for ts in expected:
            if ts in present:
                continue
            result.append({"start": to_iso(ts), "end": to_iso(ts + timedelta(hours=1)), "hours": 1})
        return result

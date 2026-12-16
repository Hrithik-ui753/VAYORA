"""Orchestration for comparisons, practice windows, city recommendations and air-quality views."""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta
from typing import Any

from app.config import Settings
from app.errors import NotFoundError
from app.models.air_quality import POLLUTANT_UNITS, ValidationStatus
from app.models.ground import Ground, normalize_city
from app.models.recommendation import (
    CityRecommendationItem,
    CityRecommendationsResult,
    GroundComparisonResult,
    GroundScore,
    PracticeWindowsResult,
)
from app.repositories.base import Repository
from app.services.data_validator import DataValidator, apply_staleness
from app.services.notification_service import planning_status_for
from app.services.practice_window_engine import PracticeWindowEngine
from app.services.ranking_engine import RankingEngine
from app.utils.datetime_utils import (
    age_minutes,
    epoch_seconds,
    floor_hour,
    to_iso,
    utc_now,
)
from app.utils.logging import get_logger

logger = get_logger(__name__)


class IntelligenceService:
    def __init__(
        self,
        repository: Repository,
        settings: Settings,
        ranking_engine: RankingEngine,
        window_engine: PracticeWindowEngine,
        *,
        validator: DataValidator | None = None,
        now_fn=utc_now,
    ) -> None:
        self.repository = repository
        self.settings = settings
        self.ranking_engine = ranking_engine
        self.window_engine = window_engine
        self.validator = validator or DataValidator(settings.default_timezone)
        self.now_fn = now_fn

    # ------------------------------------------------------------------ cache helper
    def _save(self, recommendation_type: str, key: str, payload: dict[str, Any], now: datetime) -> None:
        expires_at = epoch_seconds(now) + self.settings.recommendation_ttl_hours * 3600
        try:
            self.repository.save_recommendation(
                recommendation_key=key,
                recommendation_type=recommendation_type,
                payload=payload,
                computed_at=now,
                expires_at=expires_at,
            )
        except Exception as exc:  # noqa: BLE001 - a cache write must not break an API response
            logger.warning(
                "recommendation_cache_write_failed",
                extra={
                    "event": "recommendation_cache_write_failed",
                    "recommendation_type": recommendation_type,
                    "recommendation_key": key,
                    "error": str(exc),
                },
            )

    # ------------------------------------------------------------------ comparison
    def compare_grounds(
        self,
        grounds: list[Ground],
        *,
        now: datetime | None = None,
        save: bool = True,
    ) -> GroundComparisonResult:
        current = now or self.now_fn()
        forecasts = {ground.ground_id: self.repository.get_forecast_series(ground.ground_id) for ground in grounds}
        observed = {ground.ground_id: self.repository.get_latest_observed(ground.ground_id) for ground in grounds}
        result = self.ranking_engine.compare_grounds(grounds, forecasts, observed, now=current, horizon_hours=24)
        if save:
            digest = hashlib.sha256(",".join(sorted(ground.ground_id for ground in grounds)).encode("utf-8")).hexdigest()[:24]
            self._save("ground_comparison", f"comparison:{digest}", result.model_dump(mode="json"), current)
        return result

    # ------------------------------------------------------------------ practice windows
    def practice_windows(
        self,
        ground: Ground,
        *,
        horizon_hours: int | None = None,
        window_hours: int | None = None,
        limit: int | None = None,
        now: datetime | None = None,
        save: bool = True,
    ) -> PracticeWindowsResult:
        current = now or self.now_fn()
        horizon = self.settings.default_practice_horizon_hours if horizon_hours is None else horizon_hours
        window_length = self.settings.default_window_hours if window_hours is None else window_hours
        top_n = self.settings.default_window_limit if limit is None else limit
        series = self.repository.get_forecast_series(ground.ground_id)
        result = self.window_engine.predict(
            ground,
            series,
            horizon_hours=horizon,
            window_hours=window_length,
            limit=top_n,
            now=current,
        )
        if save:
            key = f"practice:{ground.ground_id}:{horizon}:{window_length}:{top_n}"
            self._save("practice_windows", key, result.model_dump(mode="json"), current)
        return result

    # ------------------------------------------------------------------ alerts
    def evaluate_ground_for_alerts(
        self, ground: Ground, *, now: datetime | None = None
    ) -> tuple[GroundScore, PracticeWindowsResult]:
        current = now or self.now_fn()
        series = self.repository.get_forecast_series(ground.ground_id)
        observed = self.repository.get_latest_observed(ground.ground_id)
        comparison = self.ranking_engine.compare_grounds(
            [ground],
            {ground.ground_id: series},
            {ground.ground_id: observed},
            now=current,
            horizon_hours=24,
        )
        windows = self.window_engine.predict(ground, series, now=current)
        return comparison.grounds[0], windows

    # ------------------------------------------------------------------ city recommendations
    def city_recommendations(self, city: str, *, now: datetime | None = None, save: bool = True) -> CityRecommendationsResult:
        current = now or self.now_fn()
        city_key = normalize_city(city)
        grounds = self.repository.list_grounds(city=city_key)
        if not grounds:
            raise NotFoundError(
                f"No grounds are registered in city '{city_key}'.",
                details={"city": city_key},
                code="NO_GROUNDS_FOUND",
            )
        comparison = self.compare_grounds(grounds, now=current, save=False)
        grounds_by_id = {ground.ground_id: ground for ground in grounds}
        items: list[CityRecommendationItem] = []
        for score in comparison.grounds:
            ground = grounds_by_id[score.ground_id]
            windows = self.practice_windows(ground, now=current, save=False)
            best_window = windows.best_windows[0] if windows.available and windows.best_windows else None
            status = planning_status_for(score)
            explanation = score.explanation
            if best_window is not None:
                explanation += (
                    f" Best {windows.window_hours}-hour forecast window in the next {windows.horizon_hours} hours starts "
                    f"at {to_iso(best_window.start)} with score {best_window.score:.2f}/100."
                )
            items.append(
                CityRecommendationItem(
                    ground_id=score.ground_id,
                    ground_name=score.ground_name,
                    rank=score.rank,
                    score=score.score,
                    available=score.available,
                    planning_status=status,
                    forecast_only=score.forecast_only,
                    best_window=best_window,
                    confidence=score.confidence,
                    explanation=explanation,
                    limitations=score.limitations,
                )
            )
        result = CityRecommendationsResult(
            city=city_key,
            generated_at=current,
            count=len(items),
            grounds=items,
            notes=[
                "Grounds are ranked by comparative planning suitability, not by medical safety.",
                "Forecast-only grounds use re-normalized weights and are marked forecast_only=true.",
                "Best windows use modelled hourly forecast data; they are not medical safety claims.",
            ],
        )
        if save:
            self._save("city_recommendations", f"city:{city_key.lower()}", result.model_dump(mode="json"), current)
        return result

    # ------------------------------------------------------------------ air quality view
    def get_air_quality(self, ground: Ground, *, hours: int = 48, now: datetime | None = None) -> dict[str, Any]:
        current = now or self.now_fn()
        series = self.repository.get_forecast_series(ground.ground_id)
        latest_observed = self.repository.get_latest_observed(ground.ground_id)

        notes = [
            "Forecast pollutant values are modelled Open-Meteo estimates, not measured ground-level readings.",
            "Observed CPCB/OGD AQI uses the Indian CPCB AQI scale (0-500). It is never mixed with forecast concentrations.",
            "Missing values stay null and are never replaced with zero.",
        ]
        if self.settings.mock_mode:
            notes.insert(0, "Mock mode is on. Some or all data may be synthetic; check each section's is_mock flag.")

        # Observed section: stale data is still reported, but marked not usable for scoring.
        if latest_observed is None:
            observed_section: dict[str, Any] = {
                "available": False,
                "usable_for_scoring": False,
                "effective_status": ValidationStatus.UNAVAILABLE.value,
                "record": None,
                "warnings": ["No CPCB/OGD observed AQI reading is stored for this ground."],
                "note": "Observed CPCB AQI is kept separate from modelled forecast concentrations.",
            }
        else:
            observed_status, stale_notes = apply_staleness(
                latest_observed.validation_status,
                latest_observed.observed_at,
                current,
                self.settings.observed_stale_after_minutes,
                label="Latest observed CPCB reading",
            )
            warnings = list(dict.fromkeys([*latest_observed.warnings, *stale_notes]))
            if latest_observed.is_mock and not any("synthetic mock" in item.lower() for item in warnings):
                warnings.insert(0, "Synthetic mock observation; not a real CPCB station reading.")
            observed_section = {
                "available": True,
                "usable_for_scoring": observed_status in (ValidationStatus.VALID, ValidationStatus.PARTIALLY_VALID),
                "effective_status": observed_status.value,
                "data_age_minutes": round(max(0.0, age_minutes(current, latest_observed.observed_at)), 2),
                "record": latest_observed.model_dump(mode="json"),
                "warnings": warnings,
                "note": (
                    "Observed CPCB AQI uses the Indian CPCB AQI scale (0-500). "
                    "Stale observed data is reported but not used for scoring."
                ),
            }

        # Forecast section
        if series is None:
            forecast_section: dict[str, Any] = {
                "available": False,
                "source": None,
                "source_type": None,
                "is_mock": False,
                "fetched_at": None,
                "timezone": self.settings.default_timezone,
                "latitude": ground.latitude,
                "longitude": ground.longitude,
                "hourly_units": dict(POLLUTANT_UNITS),
                "model_metadata": {},
                "validation_status": ValidationStatus.UNAVAILABLE.value,
                "effective_status": ValidationStatus.UNAVAILABLE.value,
                "is_stale": False,
                "data_age_minutes": None,
                "returned_hours": hours,
                "slot_count": 0,
                "warnings": ["No stored forecast is available for this ground."],
                "slots": [],
            }
        else:
            effective_status, stale_notes = apply_staleness(
                series.validation_status,
                series.fetched_at,
                current,
                self.settings.forecast_stale_after_minutes,
                label="Forecast fetch",
            )
            is_stale = effective_status == ValidationStatus.STALE
            start = floor_hour(current)
            end = start + timedelta(hours=hours)
            selected = [slot for slot in series.slots if start <= slot.forecast_at < end]
            warnings = [*series.warnings, *stale_notes]
            if series.is_mock:
                warnings.insert(0, "Synthetic mock forecast; not live modelled forecast data.")
            if not selected:
                warnings.append(f"No stored forecast slots fall within the next {hours} hours.")
                effective_status = ValidationStatus.UNAVAILABLE
            forecast_section = {
                "available": bool(selected),
                "source": series.source,
                "source_type": series.source_type,
                "is_mock": series.is_mock,
                "fetched_at": to_iso(series.fetched_at),
                "timezone": series.timezone,
                "latitude": series.latitude,
                "longitude": series.longitude,
                "hourly_units": series.hourly_units or dict(POLLUTANT_UNITS),
                "model_metadata": series.model_metadata,
                "validation_status": series.validation_status.value,
                "effective_status": effective_status.value,
                "is_stale": is_stale,
                "data_age_minutes": round(max(0.0, age_minutes(current, series.fetched_at)), 2),
                "returned_hours": hours,
                "slot_count": len(selected),
                "warnings": list(dict.fromkeys(warnings)),
                "slots": [slot.model_dump(mode="json") for slot in selected],
            }

        return {
            "ground": ground.model_dump(mode="json"),
            "observed": observed_section,
            "forecast": forecast_section,
            "notes": notes,
        }

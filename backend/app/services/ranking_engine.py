"""Ground comparison and Ground Intelligence Score engine.

The score is a comparative planning-suitability indicator (0-100), not a
medical safety rating. Weights are configurable and re-normalized when a
component is unavailable. Observed CPCB AQI and Open-Meteo forecast
concentrations stay on their own scales and are never mixed.
"""

from __future__ import annotations

from datetime import datetime
from typing import Mapping

from app.config import Settings
from app.models.air_quality import (
    POLLUTANT_FIELDS,
    ForecastSeries,
    ObservedAQIRecord,
    ValidationStatus,
)
from app.models.ground import Ground
from app.models.recommendation import GroundComparisonResult, GroundScore
from app.services.confidence_engine import ConfidenceEngine, ConfidenceInputs
from app.services.data_validator import DataValidator
from app.services.scoring import (
    freshness_score,
    observed_aqi_score,
    pollutant_labels,
    proximity_score,
    score_slot,
)
from app.utils.datetime_utils import age_minutes, aligned_horizon_bounds, utc_now


def _round(value: float | None, digits: int = 2) -> float | None:
    return round(value, digits) if value is not None else None


class RankingEngine:
    def __init__(
        self,
        settings: Settings,
        *,
        confidence_engine: ConfidenceEngine | None = None,
        validator: DataValidator | None = None,
        now_fn=utc_now,
    ) -> None:
        self.settings = settings
        self.confidence_engine = confidence_engine or ConfidenceEngine(settings)
        self.validator = validator or DataValidator(settings.default_timezone)
        self.now_fn = now_fn

    # ------------------------------------------------------------------ public
    def compare_grounds(
        self,
        grounds: list[Ground],
        forecasts: Mapping[str, ForecastSeries | None],
        observed: Mapping[str, ObservedAQIRecord | None],
        *,
        now: datetime | None = None,
        horizon_hours: int = 24,
    ) -> GroundComparisonResult:
        current = now or self.now_fn()
        evaluated: list[GroundScore] = []
        metrics_by_ground: dict[str, dict] = {}

        for ground in grounds:
            score, metrics = self._evaluate_ground(
                ground,
                forecasts.get(ground.ground_id),
                observed.get(ground.ground_id),
                current,
                horizon_hours,
            )
            evaluated.append(score)
            metrics_by_ground[ground.ground_id] = metrics

        ranked = sorted(
            [item for item in evaluated if item.available and item.score is not None],
            key=lambda item: (-(item.score or 0.0), item.ground_name.lower(), item.ground_id),
        )
        available_count = len(ranked)
        for index, item in enumerate(ranked, start=1):
            item.rank = index
            item.explanation = self._explain(item, metrics_by_ground[item.ground_id], index, available_count)

        ranked_ids = [item.ground_id for item in ranked]
        ranked_set = set(ranked_ids)
        unavailable = [item for item in evaluated if item.ground_id not in ranked_set]
        ordered = ranked + unavailable
        for item in unavailable:
            item.explanation = self._explain_unavailable(item, metrics_by_ground[item.ground_id])

        return GroundComparisonResult(
            generated_at=current,
            forecast_only=any(item.forecast_only for item in ranked),
            grounds=ordered,
            ranking=ranked_ids,
            weights_configured={
                "observed": self.settings.weight_observed,
                "forecast": self.settings.weight_forecast,
                "freshness": self.settings.weight_freshness,
                "station_proximity": self.settings.weight_station,
            },
            notes=[
                "Scores compare grounds within this request only. They are not a medical safety rating.",
                "Weights are configurable product-design settings, not health thresholds.",
                "Effective weights are re-normalized when a component is unavailable.",
                "Forecast concentrations (Open-Meteo, modelled) and observed CPCB AQI (Indian CPCB scale)"
                " are scored separately and never mixed on one scale.",
            ],
        )

    # ------------------------------------------------------------------ internals
    def _evaluate_ground(
        self,
        ground: Ground,
        forecast: ForecastSeries | None,
        observed: ObservedAQIRecord | None,
        now: datetime,
        horizon_hours: int,
    ) -> tuple[GroundScore, dict]:
        limitations: list[str] = []
        source_information: list[str] = []
        confidence_sources: list[str] = []
        raw_weights = self.settings.weights

        slot_times = [slot.forecast_at for slot in forecast.usable_slots()] if forecast is not None else []
        start, end = aligned_horizon_bounds(now, slot_times, horizon_hours)

        # ---------------------------------------------------------- forecast
        forecast_used = False
        forecast_stale = False
        forecast_component: float | None = None
        coverage_score: float | None = None
        completeness_score: float | None = None
        forecast_age: float | None = None
        forecast_fresh: float | None = None
        used_fields: set[str] = set()
        used_slot_count = 0
        missing_values = 0

        if forecast is not None:
            if forecast.is_mock:
                limitations.append("Forecast data is synthetic mock data, not live modelled forecast data.")
                forecast_source = "MOCK forecast data (synthetic, not live)"
                confidence_sources.append("MOCK forecast (synthetic)")
            else:
                forecast_source = "Open-Meteo Air Quality API (modelled hourly forecast)"
                confidence_sources.append("Open-Meteo Air Quality API (modelled forecast)")

            selected = [slot for slot in forecast.usable_slots() if start <= slot.forecast_at < end]
            slot_scores = []
            for slot in selected:
                result = score_slot(slot)
                if result.score is None:
                    continue
                slot_scores.append(result.score)
                used_fields.update(result.used)
                used_slot_count += 1
                missing_values += len(result.missing)
            if slot_scores:
                forecast_used = True
                forecast_component = sum(slot_scores) / len(slot_scores)
                coverage_score = 100.0 * len(slot_scores) / float(horizon_hours)
                total_expected_values = len(POLLUTANT_FIELDS) * len(slot_scores)
                present_values = total_expected_values - missing_values
                completeness_score = 100.0 * present_values / float(total_expected_values)
                forecast_age = max(0.0, age_minutes(now, forecast.fetched_at))
                forecast_fresh = freshness_score(forecast_age, self.settings.forecast_stale_after_minutes)
                forecast_stale, stale_note = self.validator.staleness_note(
                    forecast.fetched_at, now, self.settings.forecast_stale_after_minutes, "Forecast fetch"
                )
                if forecast_stale and stale_note:
                    limitations.append(stale_note + " The forecast is still shown, but its freshness score is zero.")
                if forecast_stale:
                    limitations.append("Forecast data is stale; treat the comparison with caution.")
            else:
                limitations.append(
                    f"The stored forecast has no usable hourly slots for the next {horizon_hours} hours."
                )
                source_information.append(
                    f"{forecast_source}: no usable hourly slots in the next {horizon_hours} hours."
                )
            if forecast_used:
                source_information.append(
                    f"{forecast_source}: {used_slot_count} of {horizon_hours} hourly slots used for the next "
                    f"{horizon_hours} hours (fetched {forecast.fetched_at.isoformat()})."
                )
                if coverage_score is not None and coverage_score < 99.999:
                    limitations.append(
                        f"Forecast covers {used_slot_count} of {horizon_hours} hourly slots in the next "
                        f"{horizon_hours} hours."
                    )
                if completeness_score is not None and completeness_score < 99.999:
                    limitations.append("Some forecast pollutant values are missing; available pollutants were used.")
        else:
            limitations.append("No stored forecast is available for this ground.")
            source_information.append("Forecast: none stored for this ground.")

        # ---------------------------------------------------------- observed
        observed_used = False
        observed_stale = False
        observed_invalid = False
        observed_component: float | None = None
        observed_fresh: float | None = None
        observed_age: float | None = None
        proximity_component: float | None = None
        station_distance_km: float | None = None
        observed_scale: str | None = None

        if observed is not None:
            stale_note: str | None = None
            if observed.validation_status not in (ValidationStatus.VALID, ValidationStatus.PARTIALLY_VALID):
                observed_invalid = True
            else:
                observed_stale, stale_note = self.validator.staleness_note(
                    observed.observed_at, now, self.settings.observed_stale_after_minutes, "Latest observed CPCB reading"
                )
            source_label = "MOCK observed data (synthetic, not live)" if observed.is_mock else "CPCB/OGD observed AQI"
            if observed_invalid:
                limitations.append(
                    f"The latest observed CPCB reading from station '{observed.station_name}' failed validation "
                    f"(status {observed.validation_status.value}) and was not used in scoring; "
                    "the score uses forecast data only."
                )
                source_information.append(
                    f"{source_label}: latest reading from station '{observed.station_name}' is invalid and was not used."
                )
            elif observed_stale:
                limitations.append(
                    (stale_note or "Latest observed CPCB reading is stale.")
                    + " Stale observed data is reported, but it is not used in scoring; the score uses forecast data only."
                )
                source_information.append(
                    f"{source_label}: latest reading from station '{observed.station_name}' is stale and was not used."
                )
            else:
                observed_used = True
                observed_component = observed_aqi_score(observed.cpcb_aqi)
                observed_age = max(0.0, age_minutes(now, observed.observed_at))
                observed_fresh = freshness_score(observed_age, self.settings.observed_stale_after_minutes)
                station_distance_km = observed.station_distance_km
                proximity_component = proximity_score(station_distance_km, self.settings.proximity_radius_km)
                observed_scale = "Indian CPCB AQI (0-500 scale)"
                if observed.is_mock:
                    limitations.append("Observed data is synthetic mock data, not a real CPCB station reading.")
                    confidence_sources.append("MOCK observed AQI (synthetic)")
                    source_label = "MOCK observed AQI (synthetic, Indian CPCB-style 0-500 scale)"
                else:
                    confidence_sources.append("CPCB/OGD observed AQI (Indian CPCB scale)")
                distance_text = (
                    f"{station_distance_km:.1f} km from the ground" if station_distance_km is not None else "distance unknown"
                )
                source_information.append(
                    f"{source_label}: CPCB AQI {observed.cpcb_aqi:.0f} from station '{observed.station_name}' "
                    f"observed at {observed.observed_at.isoformat()} ({distance_text})."
                )
                if station_distance_km is None:
                    limitations.append(
                        "Monitoring station distance is unknown; station proximity was left out and weights were re-normalized."
                    )
                elif (
                    proximity_component is not None
                    and station_distance_km > self.settings.proximity_radius_km
                ):
                    limitations.append(
                        f"The monitoring station is {station_distance_km:.1f} km away, beyond the "
                        f"{self.settings.proximity_radius_km:.0f} km proximity scale; proximity scores zero."
                    )
            if observed_stale:
                source_information.append("Stale observed readings are never used to fabricate a current observed AQI.")
        else:
            source_information.append("Observed CPCB/OGD AQI: none available.")

        if forecast_used or observed_used:
            if not observed_used:
                limitations.append("No current observed CPCB/OGD AQI was used; this is a forecast-only result.")
                limitations.append("Forecast values are modelled estimates, not ground-level sensor readings.")
            limitations.append("This score is a comparative planning indicator, not a medical safety rating.")
        else:
            limitations.append("No usable forecast or current observed data is available; the ground is not ranked.")

        # ---------------------------------------------------------- combine
        freshness_parts: list[tuple[float, float]] = []
        if observed_used and observed_fresh is not None:
            freshness_parts.append((raw_weights["observed"], observed_fresh))
        if forecast_used and forecast_fresh is not None:
            freshness_parts.append((raw_weights["forecast"], forecast_fresh))
        if freshness_parts:
            total_fresh_weight = sum(weight for weight, _ in freshness_parts)
            if total_fresh_weight <= 0:
                combined_freshness = sum(value for _, value in freshness_parts) / len(freshness_parts)
            else:
                combined_freshness = sum(weight * value for weight, value in freshness_parts) / total_fresh_weight
        else:
            combined_freshness = None

        components: dict[str, float | None] = {
            "observed": _round(observed_component),
            "forecast": _round(forecast_component),
            "freshness": _round(combined_freshness),
            "station_proximity": _round(proximity_component),
        }
        available_keys = [key for key, value in components.items() if value is not None]
        if available_keys:
            total_weight = sum(raw_weights[key] for key in available_keys)
            if total_weight <= 0:
                # All weights for available components are zero: fall back to equal weights.
                weights_used = {key: (1.0 / len(available_keys) if key in available_keys else 0.0) for key in raw_weights}
            else:
                weights_used = {
                    key: (raw_weights[key] / total_weight if key in available_keys else 0.0) for key in raw_weights
                }
            final_score = sum(weights_used[key] * float(components[key] or 0.0) for key in available_keys)
            final_score = round(max(0.0, min(100.0, final_score)), 2)
        else:
            weights_used = {key: 0.0 for key in raw_weights}
            final_score = None

        available = final_score is not None
        forecast_only = not observed_used

        # ---------------------------------------------------------- confidence
        reliability = self.confidence_engine.source_reliability(
            observed_used=observed_used,
            forecast_used=forecast_used,
            observed_is_mock=bool(observed.is_mock) if observed else False,
            forecast_is_mock=bool(forecast.is_mock) if forecast else False,
        )
        last_updated_candidates: list[datetime] = []
        if forecast_used and forecast is not None:
            last_updated_candidates.append(forecast.fetched_at)
        if observed_used and observed is not None:
            last_updated_candidates.append(observed.observed_at)
        last_updated = max(last_updated_candidates) if last_updated_candidates else None

        confidence_limitations = list(limitations)
        confidence = self.confidence_engine.build(
            ConfidenceInputs(
                sources=confidence_sources,
                source_reliability=reliability,
                freshness_score=combined_freshness,
                proximity_score=proximity_component if observed_used else None,
                forecast_coverage=coverage_score if forecast_used else None,
                forecast_completeness=completeness_score if forecast_used else None,
                observed_used=observed_used,
                last_updated=last_updated,
                station_distance_km=station_distance_km,
                limitations=confidence_limitations,
            )
        )

        sorted_pollutants = [field for field in POLLUTANT_FIELDS if field in used_fields]
        data_freshness: dict[str, float | str | None] = {
            "observed_age_minutes": _round(observed_age),
            "forecast_age_minutes": _round(forecast_age),
            "observed_status": (
                "invalid" if observed_invalid else ("stale" if observed_stale else ("current" if observed_used else None))
            ),
            "forecast_status": (
                "stale" if forecast_stale else ("current" if forecast_used else None)
            ),
            "combined_freshness_score": _round(combined_freshness),
        }

        ground_score = GroundScore(
            ground_id=ground.ground_id,
            ground_name=ground.ground_name,
            city=ground.city,
            score=final_score,
            rank=None,
            available=available,
            forecast_only=forecast_only,
            pollutants_considered=pollutant_labels(sorted_pollutants),
            data_freshness=data_freshness,
            observed_aqi=round(observed.cpcb_aqi, 2) if observed_used and observed is not None else None,
            observed_scale=observed_scale if observed_used else None,
            forecast_score=_round(forecast_component),
            station_distance_km=_round(station_distance_km, 3),
            weights_used={key: round(value, 4) for key, value in weights_used.items()},
            component_scores=components,
            source_information=source_information,
            explanation="",
            limitations=list(dict.fromkeys(limitations)),
            confidence=confidence,
        )
        metrics = {
            "observed_component": observed_component,
            "observed_aqi": observed.cpcb_aqi if observed_used and observed else None,
            "forecast_component": forecast_component,
            "used_slot_count": used_slot_count,
            "horizon_hours": horizon_hours,
            "forecast_stale": forecast_stale,
            "observed_stale": observed_stale,
            "observed_invalid": observed_invalid,
            "proximity_component": proximity_component,
            "station_distance_km": station_distance_km,
            "has_forecast": forecast_used,
            "has_observed": observed_used,
        }
        return ground_score, metrics

    def _explain(self, item: GroundScore, metrics: dict, rank: int, available_count: int) -> str:
        headline = (
            f"Rank {rank} of {available_count} available ground(s) with a comparative score of {item.score:.2f}/100."
            if available_count > 1
            else f"Comparative score {item.score:.2f}/100 (only available ground in this comparison)."
        )
        parts: list[str] = []
        if metrics["has_observed"]:
            parts.append(
                f"Observed CPCB AQI {metrics['observed_aqi']:.0f} on the Indian 0-500 scale gives an observed component "
                f"of {metrics['observed_component']:.1f}."
            )
        else:
            if metrics["observed_invalid"]:
                parts.append("Observed CPCB data failed validation and was not used, so the score is forecast-only.")
            elif metrics["observed_stale"]:
                parts.append("Observed CPCB data is stale and was not used, so the score is forecast-only.")
            else:
                parts.append("No current observed CPCB AQI was available, so the score is forecast-only.")
        if metrics["has_forecast"]:
            parts.append(
                f"Modelled forecast conditions for the next {metrics['horizon_hours']} hours give a forecast component "
                f"of {metrics['forecast_component']:.1f}."
            )
        else:
            parts.append(f"No usable forecast was available for the next {metrics['horizon_hours']} hours.")
        parts.append(
            f"Freshness contributes {item.component_scores['freshness']:.1f}, and effective weights are "
            + ", ".join(f"{key} {value * 100:.1f}%" for key, value in item.weights_used.items() if value > 0)
            + "."
        )
        if metrics["has_observed"] and metrics["proximity_component"] is not None:
            parts.append(
                f"The monitoring station is {metrics['station_distance_km']:.1f} km away, giving a station-proximity "
                f"component of {metrics['proximity_component']:.1f}."
            )
        if item.pollutants_considered:
            parts.append("Forecast pollutants considered: " + ", ".join(item.pollutants_considered) + ".")
        parts.append(f"Data confidence is {item.confidence.confidence_level} ({item.confidence.confidence_score:.1f}/100).")
        parts.append("This is a comparative planning indicator, not a medical safety rating.")
        return " ".join([headline, *parts])

    def _explain_unavailable(self, item: GroundScore, metrics: dict) -> str:
        reasons: list[str] = []
        if not metrics["has_forecast"]:
            if metrics["forecast_stale"]:
                reasons.append("the stored forecast is stale or has no usable slots for the next 24 hours")
            else:
                reasons.append("there is no usable forecast for the next 24 hours")
        if not metrics["has_observed"]:
            if metrics.get("observed_invalid"):
                reasons.append("the latest observed CPCB AQI reading failed validation")
            else:
                reasons.append("there is no current observed CPCB AQI reading")
        return (
            f"Not ranked (score unavailable): {' and '.join(reasons)}. "
            "No score was invented. Data confidence is unknown because no usable data source exists."
        )

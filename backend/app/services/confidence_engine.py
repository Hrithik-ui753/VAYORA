"""Trust and confidence engine.

Confidence describes how reliable the data behind a recommendation is.
It is deliberately separate from the Ground Intelligence Score and is never
a safety rating.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from app.config import Settings
from app.models.recommendation import DataConfidence
from app.utils.datetime_utils import ensure_utc

FORECAST_RELIABILITY = 55.0
OBSERVED_RELIABILITY = 95.0
MOCK_RELIABILITY = 25.0

# Evidence weights used only to combine source reliability values.
_EVIDENCE_WEIGHTS = {"observed": 0.40, "forecast": 0.30}


@dataclass
class ConfidenceInputs:
    sources: list[str] = field(default_factory=list)
    source_reliability: float | None = None
    freshness_score: float | None = None
    proximity_score: float | None = None
    forecast_coverage: float | None = None
    forecast_completeness: float | None = None
    observed_used: bool = False
    last_updated: datetime | None = None
    station_distance_km: float | None = None
    limitations: list[str] = field(default_factory=list)


class ConfidenceEngine:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def source_reliability(
        self,
        *,
        observed_used: bool,
        forecast_used: bool,
        observed_is_mock: bool = False,
        forecast_is_mock: bool = False,
    ) -> float | None:
        components: list[tuple[float, float]] = []
        if observed_used:
            reliability = MOCK_RELIABILITY if observed_is_mock else OBSERVED_RELIABILITY
            components.append((_EVIDENCE_WEIGHTS["observed"], reliability))
        if forecast_used:
            reliability = MOCK_RELIABILITY if forecast_is_mock else FORECAST_RELIABILITY
            components.append((_EVIDENCE_WEIGHTS["forecast"], reliability))
        if not components:
            return None
        total_weight = sum(weight for weight, _ in components)
        if total_weight <= 0:
            return None
        return sum(weight * value for weight, value in components) / total_weight

    def build(self, inputs: ConfidenceInputs) -> DataConfidence:
        limitations = list(dict.fromkeys(inputs.limitations))
        data_source = " + ".join(inputs.sources) if inputs.sources else "No usable data source"

        if inputs.source_reliability is None or inputs.freshness_score is None:
            return DataConfidence(
                confidence_level="unknown",
                confidence_score=0.0,
                data_source=data_source,
                sources=list(inputs.sources),
                last_updated=inputs.last_updated,
                station_distance_km=inputs.station_distance_km,
                limitations=limitations,
                factors={
                    "source_reliability": inputs.source_reliability,
                    "freshness": inputs.freshness_score,
                    "station_proximity": inputs.proximity_score,
                    "forecast_coverage": inputs.forecast_coverage,
                    "missing_data": None,
                },
            )

        missing_factor = (inputs.forecast_completeness if inputs.forecast_completeness is not None else 0.0)
        if not inputs.observed_used:
            # Forecast-only evidence lacks an observed reference, so this factor is discounted.
            missing_factor *= 0.75

        factors: dict[str, float | None] = {
            "source_reliability": inputs.source_reliability,
            "freshness": inputs.freshness_score,
            "station_proximity": inputs.proximity_score,
            "forecast_coverage": inputs.forecast_coverage if inputs.forecast_coverage is not None else 0.0,
            "missing_data": missing_factor,
        }

        raw_weights = self.settings.confidence_weights
        factor_by_weight_key = {
            "source": "source_reliability",
            "freshness": "freshness",
            "station_proximity": "station_proximity",
            "forecast_coverage": "forecast_coverage",
            "missing_data": "missing_data",
        }
        active_keys = ["source", "freshness"]
        if inputs.proximity_score is not None:
            active_keys.append("station_proximity")
        active_keys.extend(["forecast_coverage", "missing_data"])

        total_weight = sum(raw_weights[key] for key in active_keys)
        if total_weight <= 0:
            weighted_score = 0.0
        else:
            weighted_score = (
                sum(
                    raw_weights[key] * float(factors[factor_by_weight_key[key]] or 0.0)
                    for key in active_keys
                )
                / total_weight
            )

        confidence_score = round(max(0.0, min(100.0, weighted_score)), 2)
        if confidence_score >= 88.0:
            level = "high"
        elif confidence_score >= 65.0:
            level = "medium"
        elif confidence_score >= 40.0:
            level = "low"
        else:
            level = "very_low"

        last_updated = ensure_utc(inputs.last_updated) if inputs.last_updated is not None else None
        return DataConfidence(
            confidence_level=level,
            confidence_score=confidence_score,
            data_source=data_source,
            sources=list(inputs.sources),
            last_updated=last_updated,
            station_distance_km=inputs.station_distance_km,
            limitations=limitations,
            factors={key: (round(value, 2) if value is not None else None) for key, value in factors.items()},
        )

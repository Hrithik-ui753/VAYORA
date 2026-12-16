"""Transparent relative scoring helpers shared by the ranking and window engines.

The scale ceilings below are product-design anchors for a 0-100 relative index.
They are NOT official health standards or safe/unsafe thresholds.
A pollutant at 0 scores 100; at the ceiling it scores 0.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.models.air_quality import POLLUTANT_FIELDS, POLLUTANT_LABELS, ForecastSlot

# Relative score reaches zero at these concentrations (µg/m³ as returned by the provider).
POLLUTANT_SCORE_CEILINGS: dict[str, float] = {
    "pm2_5": 120.0,
    "pm10": 250.0,
    "ozone": 200.0,
    "nitrogen_dioxide": 100.0,
}

# Relative importance of each pollutant inside one slot score.
POLLUTANT_SCORE_WEIGHTS: dict[str, float] = {
    "pm2_5": 0.40,
    "pm10": 0.25,
    "ozone": 0.20,
    "nitrogen_dioxide": 0.15,
}

CPCB_AQI_SCALE_MAX = 500.0


@dataclass
class SlotScore:
    score: float | None
    used: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    sub_scores: dict[str, float] = field(default_factory=dict)


def clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))


def pollutant_subscore(field: str, value: float) -> float:
    ceiling = POLLUTANT_SCORE_CEILINGS[field]
    return clamp(100.0 * (1.0 - value / ceiling))


def score_pollutant_values(values: dict[str, float | None]) -> SlotScore:
    """Score one hourly slot using only available pollutants, re-normalized."""
    used: list[str] = []
    missing: list[str] = []
    sub_scores: dict[str, float] = {}
    for field in POLLUTANT_FIELDS:
        value = values.get(field)
        if value is None:
            missing.append(field)
            continue
        used.append(field)
        sub_scores[field] = round(pollutant_subscore(field, float(value)), 4)

    if not used:
        return SlotScore(score=None, used=used, missing=missing, sub_scores=sub_scores)

    weight_total = sum(POLLUTANT_SCORE_WEIGHTS[field] for field in used)
    score = sum(POLLUTANT_SCORE_WEIGHTS[field] * sub_scores[field] for field in used) / weight_total
    return SlotScore(score=round(score, 4), used=used, missing=missing, sub_scores=sub_scores)


def score_slot(slot: ForecastSlot) -> SlotScore:
    return score_pollutant_values(slot.pollutant_map())


def pollutant_labels(fields: list[str]) -> list[str]:
    return [POLLUTANT_LABELS.get(field, field) for field in fields]


def observed_aqi_score(aqi: float) -> float:
    """Map CPCB AQI (0-500, lower is better) to a relative 0-100 component."""
    return clamp(100.0 * (1.0 - aqi / CPCB_AQI_SCALE_MAX))


def freshness_score(age_minutes: float, stale_after_minutes: int) -> float:
    if age_minutes <= 0:
        return 100.0
    if stale_after_minutes <= 0:
        return 0.0
    return clamp(100.0 * (1.0 - age_minutes / stale_after_minutes))


def proximity_score(distance_km: float | None, radius_km: float) -> float | None:
    if distance_km is None:
        return None
    if radius_km <= 0:
        return 100.0 if distance_km == 0 else 0.0
    return clamp(100.0 * (1.0 - distance_km / radius_km))

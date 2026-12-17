"""Qualitative microclimate and dew intelligence per ground.

This module intentionally separates three things that are often conflated:

1. Regional atmospheric dew potential: a qualitative screening of provider-grid
   weather fields (relative humidity and dew-point depression). Regional weather
   can be identical for several grounds in one provider grid cell and is never
   adjusted to make grounds look different.
2. Ground-specific dew susceptibility: a transparent, evidence-only checklist of
   optional ground characteristics. It is marked limited when characteristics
   are missing and never produces a numerical score.
3. Actual ground moisture: only real surface/root-zone observations may populate
   this section. No such observations are integrated yet, so it always reports
   that ground moisture has not been measured.

Before a numerical ground-specific dew score can be computed, the target
variable must be defined, ground observations collected, the model validated
across grounds and seasons, and uncertainty documented.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app.config import Settings
from app.models.air_quality import ALL_WEATHER_FIELDS, ValidationStatus
from app.models.ground import Ground
from app.repositories.base import Repository
from app.services.data_validator import apply_staleness
from app.utils.datetime_utils import aligned_horizon_bounds, to_iso, utc_now

WEATHER_NEAR_RH = 90.0
WEATHER_NEAR_DEPRESSION_C = 2.0
WEATHER_ELEVATED_RH = 75.0
WEATHER_ELEVATED_DEPRESSION_C = 5.0

# Optional ground metadata fields, in stable display order.
CHARACTERISTIC_FIELDS: tuple[str, ...] = (
    "surface_type",
    "grass_type",
    "grass_density",
    "ground_elevation_m",
    "open_sky_exposure",
    "building_density",
    "tree_cover",
    "shade_level",
    "wind_exposure",
    "irrigation_status",
    "last_irrigated_at",
    "soil_type",
    "soil_drainage",
)

CHARACTERISTIC_LABELS: dict[str, str] = {
    "surface_type": "Surface type",
    "grass_type": "Grass type",
    "grass_density": "Grass density / cover",
    "ground_elevation_m": "Ground elevation (m)",
    "open_sky_exposure": "Open-sky exposure",
    "building_density": "Building density",
    "tree_cover": "Tree cover",
    "shade_level": "Shade level",
    "wind_exposure": "Wind exposure / shelter",
    "irrigation_status": "Irrigation status",
    "last_irrigated_at": "Last reported irrigation time",
    "soil_type": "Soil type",
    "soil_drainage": "Soil drainage",
}

FUTURE_DATA_SOURCES: list[dict[str, Any]] = [
    {
        "source": "grass_temperature_sensor",
        "label": "Grass / surface temperature sensor",
        "status": "not_integrated",
        "intended_use": "Ground-level grass or surface temperature observations for future dew validation.",
        "required_fields": ["ground_id", "sensor_id", "measured_at", "value_c", "provenance"],
    },
    {
        "source": "surface_moisture_sensor",
        "label": "Surface moisture sensor",
        "status": "not_integrated",
        "intended_use": "Measured actual ground moisture rather than an inferred value.",
        "required_fields": ["ground_id", "sensor_id", "measured_at", "value", "unit", "provenance"],
    },
    {
        "source": "local_weather_station",
        "label": "Local weather station",
        "status": "not_integrated",
        "intended_use": "Local temperature, humidity, dew point and wind observations near a ground.",
        "required_fields": ["ground_id", "station_id", "measured_at", "variables", "provenance"],
    },
    {
        "source": "owner_irrigation_report",
        "label": "Owner-reported irrigation event",
        "status": "not_integrated",
        "intended_use": "Reported irrigation events, clearly separated from sensor measurements.",
        "required_fields": ["ground_id", "reported_at", "irrigated_at", "reporter_role", "provenance"],
    },
    {
        "source": "verified_inspection",
        "label": "Verified ground inspection",
        "status": "not_integrated",
        "intended_use": "Inspection observations of surface wetness or dew, with inspector verification.",
        "required_fields": ["ground_id", "inspected_at", "observed_condition", "inspector", "provenance"],
    },
]

SCORE_POLICY: dict[str, Any] = {
    "status": "deferred_until_validated",
    "required_steps": [
        "Define the target variable (for example measured surface wetness, dew occurrence, or grass temperature).",
        "Obtain ground-level observations from sensors, inspections or other verified sources.",
        "Validate any ground-specific factors across multiple grounds and seasons.",
        "Document uncertainty and validate that the score adds information beyond regional weather.",
    ],
    "note": (
        "No numerical ground-specific dew score is computed. Until the steps above are completed, "
        "only transparent qualitative regional screening and evidence-based ground susceptibility "
        "checklists are returned."
    ),
}

REGIONAL_THRESHOLDS: dict[str, Any] = {
    "near_saturation": {
        "relative_humidity_2m_min_percent": WEATHER_NEAR_RH,
        "dew_point_depression_c_max": WEATHER_NEAR_DEPRESSION_C,
        "rule": "Relative humidity >= 90% OR (temperature - dew point) <= 2 °C",
    },
    "elevated": {
        "relative_humidity_2m_min_percent": WEATHER_ELEVATED_RH,
        "dew_point_depression_c_max": WEATHER_ELEVATED_DEPRESSION_C,
        "rule": "Relative humidity >= 75% OR (temperature - dew point) <= 5 °C",
    },
    "note": (
        "Screening thresholds are transparent meteorological screening cut-offs. "
        "They are not a ground-level dew measurement and not a ground-specific score."
    ),
}


def _clean_value(value: Any) -> Any:
    """Convert model values into JSON-friendly deterministic values."""
    if isinstance(value, datetime):
        return to_iso(value)
    if hasattr(value, "value"):
        return value.value
    return value


def _value_text(value: Any) -> str:
    text = str(value)
    return text.replace("_", " ")


class MicroclimateService:
    def __init__(self, repository: Repository, settings: Settings, *, now_fn=utc_now) -> None:
        self.repository = repository
        self.settings = settings
        self.now_fn = now_fn

    # ------------------------------------------------------------------ grounding
    @staticmethod
    def _ground_characteristics(ground: Ground) -> dict[str, Any]:
        values = {field: _clean_value(getattr(ground, field, None)) for field in CHARACTERISTIC_FIELDS}
        provided_fields = [field for field in CHARACTERISTIC_FIELDS if values[field] is not None]
        missing_fields = [field for field in CHARACTERISTIC_FIELDS if values[field] is None]
        return {
            "values": values,
            "provided_fields": provided_fields,
            "missing_fields": missing_fields,
            "provided_count": len(provided_fields),
            "missing_count": len(missing_fields),
            "total_fields": len(CHARACTERISTIC_FIELDS),
            "source": "registered_ground_record",
            "updated_at": to_iso(ground.updated_at),
        }

    @staticmethod
    def _susceptibility_factors(values: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
        """Build evidence-only factor list and cautious indicator field names."""
        factors: list[dict[str, Any]] = []
        cautious_indicators: list[str] = []

        for field in CHARACTERISTIC_FIELDS:
            value = values.get(field)
            label = CHARACTERISTIC_LABELS[field]
            role = "context_dependent"
            cautious = False
            interpretation: str | None = None

            if field == "open_sky_exposure":
                role = "caution_indicator"
                if value == "open":
                    cautious = True
                    interpretation = (
                        "Reported open-sky exposure can allow stronger radiative cooling; "
                        "treated as a cautious qualitative indicator, not a measured dew outcome."
                    )
                elif value == "partially_obstructed":
                    interpretation = (
                        "Reported partially obstructed sky exposure. The effect is context-dependent."
                    )
                elif value == "enclosed":
                    interpretation = (
                        "Reported enclosed sky exposure. Reduced sky radiative cooling is possible, "
                        "but air movement and shade are context-dependent."
                    )
            elif field == "irrigation_status":
                role = "caution_indicator"
                if value in ("irrigated", "partially_irrigated"):
                    cautious = True
                    interpretation = (
                        f"Reported irrigation status is '{_value_text(value)}'. This is a report, "
                        "not a moisture measurement, and is treated as a cautious qualitative indicator."
                    )
                elif value == "not_irrigated":
                    interpretation = (
                        "Reported as not irrigated. This is a report, not a moisture measurement."
                    )
            elif field == "last_irrigated_at":
                role = "caution_indicator"
                if value is not None:
                    cautious = True
                    interpretation = (
                        "A last-irrigated time was reported. No conversion to surface moisture or "
                        "dew amount is made; recency is a cautious qualitative indicator only."
                    )
            elif field == "surface_type":
                interpretation = (
                    f"Reported surface type '{_value_text(value)}'. Its dew susceptibility effect "
                    "is context-dependent until validated with ground observations."
                )
            elif field == "grass_type":
                interpretation = (
                    f"Reported grass type '{_value_text(value)}'. Its effect is context-dependent "
                    "until validated with ground observations."
                )
            elif field == "grass_density":
                interpretation = (
                    f"Reported grass density/cover '{_value_text(value)}'. Moisture retention and "
                    "dew capture effects are context-dependent."
                )
            elif field == "ground_elevation_m":
                interpretation = (
                    f"Reported elevation {value} m. Local elevation effects are context-dependent "
                    "and require site observations."
                )
            elif field == "building_density":
                interpretation = (
                    f"Reported building density '{_value_text(value)}'. Urban heat and shelter "
                    "effects are context-dependent."
                )
            elif field == "tree_cover":
                interpretation = (
                    f"Reported tree cover '{_value_text(value)}'. Canopy and shelter effects are context-dependent."
                )
            elif field == "shade_level":
                interpretation = (
                    f"Reported shade level '{_value_text(value)}'. Shade effects on surface temperature "
                    "and dew are context-dependent."
                )
            elif field == "wind_exposure":
                interpretation = (
                    f"Reported wind exposure '{_value_text(value)}'. Mixing and ventilation effects "
                    "are context-dependent."
                )
            elif field == "soil_type":
                interpretation = (
                    f"Reported soil type '{_value_text(value)}'. Subsurface moisture behaviour is "
                    "context-dependent without observations."
                )
            elif field == "soil_drainage":
                interpretation = (
                    f"Reported soil drainage '{_value_text(value)}'. Drainage effects on surface "
                    "moisture are context-dependent."
                )

            if cautious:
                cautious_indicators.append(field)

            factors.append(
                {
                    "field": field,
                    "label": label,
                    "value": value,
                    "status": "reported" if value is not None else "not_provided",
                    "role": role,
                    "cautious_indicator_present": cautious,
                    "interpretation": interpretation
                    if value is not None
                    else "Not provided; no value is inferred.",
                    "source": "ground_metadata" if value is not None else None,
                }
            )

        return factors, cautious_indicators

    def _ground_susceptibility(self, ground: Ground, characteristics: dict[str, Any]) -> dict[str, Any]:
        values = characteristics["values"]
        factors, cautious_indicators = self._susceptibility_factors(values)
        missing_fields = characteristics["missing_fields"]
        assessment_limited = bool(missing_fields)

        # Only the cautious indicators contribute to the qualitative screening level.
        # Other characteristics are displayed as context-dependent evidence only.
        cautious_evidence_fields = {"open_sky_exposure", "irrigation_status", "last_irrigated_at"}
        cautious_evidence_present = any(values.get(field) is not None for field in cautious_evidence_fields)
        if not cautious_evidence_present:
            screening_level = "indeterminate"
        elif cautious_indicators:
            screening_level = "cautious_indicators_present"
        else:
            screening_level = "no_cautious_indicators_reported"

        if screening_level == "indeterminate":
            screening_summary = (
                "Insufficient cautious-indicator evidence (open-sky exposure and irrigation reports are missing) "
                "to assign a qualitative ground susceptibility screening level."
            )
        elif screening_level == "cautious_indicators_present":
            screening_summary = (
                "At least one cautious qualitative indicator is present: "
                + ", ".join(CHARACTERISTIC_LABELS[field] for field in cautious_indicators)
                + ". This is not a measured dew outcome or numerical score."
            )
        else:
            screening_summary = (
                "No cautious indicator was reported in the available cautious-indicator fields. "
                "This does not mean the ground is dry; missing characteristics and actual moisture are separate."
            )

        if assessment_limited:
            missing_labels = ", ".join(CHARACTERISTIC_LABELS[field] for field in missing_fields)
            missing_explanation = (
                f"{len(missing_fields)} of {len(CHARACTERISTIC_FIELDS)} optional ground characteristics "
                f"are missing: {missing_labels}. Regional dew potential is still shown; the ground-specific "
                "assessment is limited to the reported evidence and no missing value is inferred."
            )
            status = "limited"
        else:
            missing_explanation = (
                "All optional ground characteristics in the current schema are reported. They remain "
                "unverified metadata until field observations are available."
            )
            status = "qualitative_assessment_available"

        if not characteristics["provided_fields"]:
            confidence_level = "unknown"
            confidence_basis = ["No optional ground characteristics are reported."]
        elif assessment_limited:
            confidence_level = "low"
            confidence_basis = [
                f"{characteristics['provided_count']} of {characteristics['total_fields']} optional "
                "characteristics are reported; the rest are missing.",
                "Reported metadata is unverified ground metadata, not a field measurement.",
            ]
        else:
            confidence_level = "medium"
            confidence_basis = [
                "All optional characteristics in the current schema are reported.",
                "Reported metadata is unverified and there are no ground dew observations yet.",
            ]

        return {
            "assessment_type": "qualitative_ground_dew_susceptibility",
            "status": status,
            "assessment_limited": assessment_limited,
            "screening_level": screening_level,
            "screening_summary": screening_summary,
            "cautious_indicators_present": cautious_indicators,
            "cautious_evidence_fields_missing": [
                field for field in ("open_sky_exposure", "irrigation_status", "last_irrigated_at")
                if values.get(field) is None
            ],
            "factors": factors,
            "provided_fields": characteristics["provided_fields"],
            "missing_fields": missing_fields,
            "missing_data_explanation": missing_explanation,
            "numerical_score": None,
            "score_status": "not_computed",
            "score_policy": SCORE_POLICY,
            "confidence": {
                "level": confidence_level,
                "basis": confidence_basis,
            },
            "note": (
                "Qualitative, evidence-only susceptibility checklist. Missing characteristics are never "
                "filled in, other factors are context-dependent, and no numerical score is produced."
            ),
        }

    @staticmethod
    def _ground_moisture() -> dict[str, Any]:
        return {
            "assessment_type": "actual_ground_moisture",
            "measured": False,
            "status": "not_measured",
            "value": None,
            "unit": None,
            "observations": [],
            "measurement_count": 0,
            "last_measured_at": None,
            "source": None,
            "warnings": ["Ground moisture has not been measured for this ground."],
            "note": (
                "Ground moisture has not been measured for this ground. No surface moisture sensor, "
                "verified inspection or other measurement is stored; no value is estimated or defaulted to zero."
            ),
            "supported_future_sources": FUTURE_DATA_SOURCES,
            "confidence": {
                "level": "unknown",
                "basis": ["No ground moisture measurement exists."],
            },
        }

    # ------------------------------------------------------------------ regional weather
    @staticmethod
    def _screen_weather_slot(slot: Any) -> dict[str, Any]:
        rh = slot.relative_humidity_2m
        temp = slot.temperature_2m
        dew = slot.dew_point_2m
        depression = round(temp - dew, 2) if temp is not None and dew is not None else None

        reasons: list[str] = []
        near = False
        elevated = False
        if rh is not None and rh >= WEATHER_NEAR_RH:
            near = True
            reasons.append(f"relative_humidity_2m >= {WEATHER_NEAR_RH:g}%")
        if depression is not None and depression <= WEATHER_NEAR_DEPRESSION_C:
            near = True
            reasons.append(f"dew_point_depression_c <= {WEATHER_NEAR_DEPRESSION_C:g} °C")
        if not near:
            if rh is not None and rh >= WEATHER_ELEVATED_RH:
                elevated = True
                reasons.append(f"relative_humidity_2m >= {WEATHER_ELEVATED_RH:g}%")
            if depression is not None and depression <= WEATHER_ELEVATED_DEPRESSION_C:
                elevated = True
                reasons.append(f"dew_point_depression_c <= {WEATHER_ELEVATED_DEPRESSION_C:g} °C")

        if near:
            level = "near_saturation"
        elif elevated:
            level = "elevated"
        elif rh is not None or depression is not None:
            level = "low"
            reasons.append("RH below elevated threshold and dew-point depression above elevated threshold")
        else:
            level = "indeterminate"
            reasons.append("humidity and dew-point depression data are unavailable for this hour")

        return {
            "forecast_at": to_iso(slot.forecast_at),
            "temperature_2m": temp,
            "relative_humidity_2m": rh,
            "dew_point_2m": dew,
            "dew_point_depression_c": depression,
            "wind_speed_10m": slot.wind_speed_10m,
            "wind_direction_10m": getattr(slot, "wind_direction_10m", None),
            "cloud_cover": slot.cloud_cover,
            "precipitation": getattr(slot, "precipitation", None),
            "screening_level": level,
            "screening_basis": reasons,
            "slot_validation_status": slot.validation_status.value,
            "slot_warnings": list(slot.warnings),
        }

    def _regional_dew_potential(
        self,
        ground: Ground,
        *,
        hours: int,
        current: datetime,
    ) -> dict[str, Any]:
        series = self.repository.get_forecast_series(ground.ground_id)
        base: dict[str, Any] = {
            "assessment_type": "qualitative_regional_dew_screening",
            "ground_specific": False,
            "available": False,
            "screening_level": "indeterminate",
            "screening_label": "Regional dew potential unavailable",
            "summary": (
                "Regional dew potential cannot be screened because no stored regional weather "
                "fields are available for this ground."
            ),
            "hours_evaluated": 0,
            "near_saturation_hours": 0,
            "elevated_hours": 0,
            "low_hours": 0,
            "indeterminate_hours": 0,
            "thresholds": REGIONAL_THRESHOLDS,
            "hourly": [],
            "source": None,
            "source_type": None,
            "is_mock": False,
            "weather_provenance": {},
            "provider_grid": {},
            "location_resolution": "unknown",
            "fetched_at": None,
            "forecast_series_fetched_at": None,
            "validation_status": ValidationStatus.UNAVAILABLE.value,
            "effective_status": ValidationStatus.UNAVAILABLE.value,
            "warnings": ["No regional weather values are stored for this ground."],
            "note": (
                "Regional atmospheric dew potential is a provider-grid screening of humidity and "
                "dew-point depression. It is not a ground-level measurement and does not include "
                "ground-specific characteristics."
            ),
        }
        if series is None:
            return base

        provenance = dict(series.weather_provenance or {})
        all_weather_slots = series.weather_slots()
        weather_source = provenance.get("source") or (series.source if all_weather_slots else None)
        weather_source_type = provenance.get("source_type") or (
            series.source_type if all_weather_slots else None
        )
        weather_is_mock = bool(provenance.get("is_mock", series.is_mock)) if all_weather_slots else False
        provider_grid = dict(provenance.get("provider_grid") or {})
        location_resolution = str(provider_grid.get("location_resolution") or "unknown")
        weather_fetched_at = provenance.get("fetched_at") or (
            to_iso(series.fetched_at) if all_weather_slots else None
        )

        base.update(
            {
                "source": weather_source,
                "source_type": weather_source_type,
                "is_mock": weather_is_mock,
                "weather_provenance": provenance,
                "provider_grid": provider_grid,
                "location_resolution": location_resolution,
                "fetched_at": weather_fetched_at,
                "forecast_series_fetched_at": to_iso(series.fetched_at),
                "validation_status": series.validation_status.value,
            }
        )

        if not all_weather_slots:
            warnings = list(dict.fromkeys([*series.warnings]))
            if provenance.get("status") == "unavailable":
                reason = provenance.get("error") or provenance.get("reason")
                warnings.append(
                    "Regional weather fetch was unavailable"
                    + (f": {reason}" if reason else ".")
                )
            else:
                warnings.append("Stored forecast slots contain no regional weather fields.")
            base["warnings"] = warnings
            base["effective_status"] = (
                ValidationStatus.UNAVAILABLE.value
                if series.validation_status == ValidationStatus.INVALID
                else series.validation_status.value
            )
            return base

        effective_status, stale_notes = apply_staleness(
            series.validation_status,
            series.fetched_at,
            current,
            self.settings.forecast_stale_after_minutes,
            label="Forecast fetch",
        )
        slot_times = [slot.forecast_at for slot in all_weather_slots]
        start, end = aligned_horizon_bounds(current, slot_times, hours)
        selected = [slot for slot in all_weather_slots if start <= slot.forecast_at < end]

        warnings: list[str] = []
        if provenance.get("status") == "unavailable":
            warnings.append("Regional weather fetch was marked unavailable in weather provenance.")
        warnings.extend(provenance.get("weather_warnings") or [])
        warnings.extend(stale_notes)
        if series.is_mock or weather_is_mock:
            warnings.insert(0, "Synthetic mock regional weather; not live modelled forecast data.")
        if not selected:
            warnings.append(f"No stored regional weather slots fall within the next {hours} hours.")
            effective_status = ValidationStatus.UNAVAILABLE
            base.update(
                {
                    "effective_status": effective_status.value,
                    "warnings": list(dict.fromkeys(warnings)),
                }
            )
            return base

        hourly = [self._screen_weather_slot(slot) for slot in selected]
        counts = {
            "near_saturation": sum(1 for item in hourly if item["screening_level"] == "near_saturation"),
            "elevated": sum(1 for item in hourly if item["screening_level"] == "elevated"),
            "low": sum(1 for item in hourly if item["screening_level"] == "low"),
            "indeterminate": sum(1 for item in hourly if item["screening_level"] == "indeterminate"),
        }
        if counts["near_saturation"]:
            screening_level = "near_saturation"
            screening_label = "Near-saturation regional dew potential"
            summary = (
                f"{counts['near_saturation']} of {len(hourly)} forecast hour(s) meet the near-saturation "
                "screening rule (RH >= 90% or dew-point depression <= 2 °C)."
            )
        elif counts["elevated"]:
            screening_level = "elevated"
            screening_label = "Elevated regional dew potential"
            summary = (
                f"{counts['elevated']} of {len(hourly)} forecast hour(s) meet the elevated screening rule "
                "(RH >= 75% or dew-point depression <= 5 °C); none meet near-saturation."
            )
        elif counts["low"]:
            screening_level = "low"
            screening_label = "Low screened regional dew potential"
            summary = (
                f"{counts['low']} of {len(hourly)} forecast hour(s) are below the screening thresholds."
            )
        else:
            screening_level = "indeterminate"
            screening_label = "Regional dew potential indeterminate"
            summary = (
                "Regional weather slots are present but humidity and dew-point data are insufficient "
                "to screen dew potential."
            )
        if counts["indeterminate"] and screening_level != "indeterminate":
            warnings.append(
                f"{counts['indeterminate']} forecast hour(s) had insufficient humidity/dew-point data."
            )
        if weather_is_mock:
            note = (
                "Synthetic mock regional weather is shared by grounds in the same mock provider grid cell. "
                "It is not live modelled weather and not a ground measurement."
            )
        else:
            note = base["note"]

        base.update(
            {
                "available": True,
                "screening_level": screening_level,
                "screening_label": screening_label,
                "summary": summary,
                "hours_evaluated": len(hourly),
                "near_saturation_hours": counts["near_saturation"],
                "elevated_hours": counts["elevated"],
                "low_hours": counts["low"],
                "indeterminate_hours": counts["indeterminate"],
                "hourly": hourly,
                "effective_status": effective_status.value,
                "warnings": list(dict.fromkeys(warnings)),
                "note": note,
            }
        )
        return base

    @staticmethod
    def _regional_confidence(regional: dict[str, Any]) -> dict[str, Any]:
        if not regional.get("available"):
            return {"level": "unknown", "basis": ["No usable regional weather fields are stored."]}
        effective = regional.get("effective_status")
        basis = ["Provider-grid modelled weather forecast, not a ground-level measurement."]
        if regional.get("is_mock"):
            return {
                "level": "low",
                "basis": ["Synthetic mock regional weather, not live modelled forecast data."],
            }
        if effective in (ValidationStatus.PARTIALLY_VALID.value, ValidationStatus.STALE.value):
            basis.append(f"Forecast effective validation status is '{effective}'.")
            return {"level": "low", "basis": basis}
        if effective != ValidationStatus.VALID.value:
            basis.append(f"Forecast effective validation status is '{effective}'.")
            return {"level": "unknown", "basis": basis}
        return {"level": "medium", "basis": basis}

    # ------------------------------------------------------------------ public API
    def assess_ground(
        self, ground: Ground, *, hours: int = 48, now: datetime | None = None
    ) -> dict[str, Any]:
        current = now or self.now_fn()
        characteristics = self._ground_characteristics(ground)
        regional = self._regional_dew_potential(ground, hours=hours, current=current)
        susceptibility = self._ground_susceptibility(ground, characteristics)
        moisture = self._ground_moisture()
        series = self.repository.get_forecast_series(ground.ground_id)
        confidence = {
            "regional_dew_potential": self._regional_confidence(regional),
            "ground_dew_susceptibility": susceptibility["confidence"],
            "ground_moisture": moisture["confidence"],
        }
        notes = [
            "Regional dew potential, ground-specific susceptibility and actual ground moisture are shown separately and are not interchangeable.",
            "Regional weather can be identical across grounds in the same provider grid cell and is never altered per ground.",
            "Ground susceptibility is a qualitative, evidence-only checklist with no numerical score; missing characteristics are not inferred.",
            "Ground moisture has not been measured for this ground unless real surface/root-zone observations are stored.",
            "A numerical ground-specific dew score is deferred until a target variable is defined, ground observations are collected, cross-ground/season validation is completed and uncertainty is documented.",
        ]
        if self.settings.mock_mode:
            notes.insert(0, "Mock mode is on. Some or all data may be synthetic; check each section's is_mock flag.")
        return {
            "ground": ground.model_dump(mode="json"),
            "generated_at": to_iso(current),
            "horizon_hours": hours,
            "ground_characteristics": characteristics,
            "regional_dew_potential": regional,
            "ground_dew_susceptibility": susceptibility,
            "ground_moisture": moisture,
            "confidence": confidence,
            "numerical_score_policy": SCORE_POLICY,
            "provenance": {
                "forecast_series": (
                    {
                        "source": series.source,
                        "source_type": series.source_type,
                        "is_mock": series.is_mock,
                        "fetched_at": to_iso(series.fetched_at),
                        "validation_status": series.validation_status.value,
                        "location_resolution": series.model_metadata.get("location_resolution")
                        if isinstance(series.model_metadata, dict)
                        else None,
                    }
                    if series is not None
                    else None
                ),
                "regional_weather": {
                    "source": regional.get("source"),
                    "source_type": regional.get("source_type"),
                    "is_mock": regional.get("is_mock"),
                    "fetched_at": regional.get("fetched_at"),
                    "location_resolution": regional.get("location_resolution"),
                    "provider_grid": regional.get("provider_grid"),
                    "weather_provenance": regional.get("weather_provenance"),
                },
                "ground_metadata": {
                    "source": "registered_ground_record",
                    "updated_at": to_iso(ground.updated_at),
                    "provided_fields": characteristics["provided_fields"],
                    "missing_fields": characteristics["missing_fields"],
                },
                "ground_measurements": {
                    "status": "none_stored",
                    "note": "No ground moisture, grass temperature or site inspection measurements are integrated.",
                },
            },
            "notes": notes,
        }

    @staticmethod
    def _weather_group_key(assessment: dict[str, Any]) -> tuple[str, bool]:
        """Return deterministic weather-sharing key and whether provider grid is resolved."""
        regional = assessment["regional_dew_potential"]
        if not regional.get("available"):
            return "regional_weather_unavailable", False
        grid = regional.get("provider_grid") or {}
        lat = grid.get("provider_latitude")
        lon = grid.get("provider_longitude")
        source = regional.get("source") or "unknown_source"
        if lat is None or lon is None:
            return f"{source}:unresolved_provider_grid", False
        return f"{source}:{lat:.4f}:{lon:.4f}:mock={str(bool(regional.get('is_mock'))).lower()}", True

    @staticmethod
    def _weather_value_signature(assessment: dict[str, Any]) -> tuple[Any, ...]:
        regional = assessment["regional_dew_potential"]
        return tuple(
            (
                slot["forecast_at"],
                slot["temperature_2m"],
                slot["relative_humidity_2m"],
                slot["dew_point_2m"],
                slot["wind_speed_10m"],
                slot["cloud_cover"],
                slot.get("precipitation"),
                slot.get("wind_direction_10m"),
            )
            for slot in regional.get("hourly", [])
        )

    @staticmethod
    def _compact_regional(regional: dict[str, Any]) -> dict[str, Any]:
        return {key: value for key, value in regional.items() if key != "hourly"}

    def compare_grounds(
        self,
        grounds: list[Ground],
        *,
        hours: int = 48,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        current = now or self.now_fn()
        assessments = [self.assess_ground(ground, hours=hours, now=current) for ground in grounds]

        group_members: dict[str, list[str]] = {}
        group_by_ground: dict[str, str] = {}
        for assessment in assessments:
            ground_id = assessment["ground"]["ground_id"]
            raw_key, resolved = self._weather_group_key(assessment)
            # Unresolved or unavailable weather is never treated as shared between grounds.
            key = raw_key if resolved else f"{raw_key}:{ground_id}"
            group_by_ground[ground_id] = key
            group_members.setdefault(key, []).append(ground_id)

        shared_groups: list[dict[str, Any]] = []
        assessments_by_group: dict[str, list[dict[str, Any]]] = {}
        for assessment in assessments:
            ground_id = assessment["ground"]["ground_id"]
            assessments_by_group.setdefault(group_by_ground[ground_id], []).append(assessment)

        for key, members in assessments_by_group.items():
            representative = members[0]
            regional = representative["regional_dew_potential"]
            signatures = {self._weather_value_signature(item) for item in members}
            weather_identical = len(signatures) == 1
            weather_available = bool(regional.get("available"))
            shared = weather_available and len(members) > 1 and weather_identical
            per_ground = []
            for item in members:
                reg = item["regional_dew_potential"]
                per_ground.append(
                    {
                        "ground_id": item["ground"]["ground_id"],
                        "available": reg["available"],
                        "screening_level": reg["screening_level"],
                        "screening_label": reg["screening_label"],
                        "hours_evaluated": reg["hours_evaluated"],
                        "near_saturation_hours": reg["near_saturation_hours"],
                        "elevated_hours": reg["elevated_hours"],
                    }
                )
            if weather_available and len(members) > 1 and weather_identical:
                note = (
                    "These grounds receive identical regional weather values for the selected horizon. "
                    "Shared weather is not a ground-specific measurement."
                )
            elif weather_available and len(members) > 1 and not weather_identical:
                note = (
                    "These grounds share a provider weather group key but returned different weather values "
                    "or horizons; regional screening is reported per ground."
                )
            elif weather_available:
                note = "Only one ground in this comparison uses this regional weather group."
            else:
                note = "No usable regional weather is available for this group."
            shared_groups.append(
                {
                    "weather_group_key": key,
                    "ground_ids": [item["ground"]["ground_id"] for item in members],
                    "shared_regional_weather": shared,
                    "regional_weather_available": weather_available,
                    "weather_values_identical": weather_identical if weather_available else False,
                    "regional_weather_source": regional.get("source"),
                    "regional_weather_source_type": regional.get("source_type"),
                    "regional_weather_is_mock": regional.get("is_mock"),
                    "regional_weather_fetched_at": regional.get("fetched_at"),
                    "location_resolution": regional.get("location_resolution"),
                    "provider_grid": regional.get("provider_grid"),
                    "weather_provenance": regional.get("weather_provenance"),
                    "regional_screening_summary": self._compact_regional(regional),
                    "per_ground_regional_screening": per_ground,
                    "note": note,
                }
            )

        comparison_items: list[dict[str, Any]] = []
        for assessment, ground in zip(assessments, grounds):
            ground_id = ground.ground_id
            key = group_by_ground[ground_id]
            members = [item["ground"]["ground_id"] for item in assessments if group_by_ground[item["ground"]["ground_id"]] == key]
            shares_with = [item for item in members if item != ground_id]
            regional = assessment["regional_dew_potential"]
            susceptibility = assessment["ground_dew_susceptibility"]
            moisture = assessment["ground_moisture"]
            characteristics = assessment["ground_characteristics"]
            comparison_items.append(
                {
                    "ground": assessment["ground"],
                    "ground_id": ground_id,
                    "ground_name": ground.ground_name,
                    "city": ground.city,
                    "weather_group_key": key,
                    "shares_regional_weather_with": shares_with,
                    "ground_characteristics": characteristics,
                    "regional_dew_potential": self._compact_regional(regional),
                    "ground_dew_susceptibility": susceptibility,
                    "ground_moisture": moisture,
                    "confidence": {
                        "regional_dew_potential": assessment["confidence"]["regional_dew_potential"],
                        "ground_dew_susceptibility": assessment["confidence"]["ground_dew_susceptibility"],
                        "ground_moisture": assessment["confidence"]["ground_moisture"],
                    },
                    "missing_information": {
                        "ground_characteristics": susceptibility["missing_fields"],
                        "ground_dew_observations": [
                            "No ground-level dew, grass-temperature or surface-wetness observations are stored."
                        ],
                        "ground_moisture_measurements": [
                            "Ground moisture has not been measured for this ground."
                        ],
                        "regional_weather": [] if regional.get("available") else regional.get("warnings", []),
                    },
                    "numerical_score": None,
                    "score_status": "not_computed",
                }
            )

        cities = sorted({ground.city for ground in grounds})
        same_city = len(cities) == 1
        notes = [
            "Comparison is qualitative only. No numerical ground-specific dew score or ranking is produced.",
            "Identical available evidence produces identical assessment fields; grounds are never made to look different artificially.",
            "Regional weather is shared when grounds map to the same provider grid cell and the stored weather values match.",
            "Ground moisture has not been measured for these grounds; no surface or root-zone observation is integrated.",
        ]
        if self.settings.mock_mode:
            notes.insert(0, "Mock mode is on. Some or all data may be synthetic; check each section's is_mock flag.")
        return {
            "generated_at": to_iso(current),
            "horizon_hours": hours,
            "count": len(comparison_items),
            "cities": cities,
            "same_city": same_city,
            "grounds": comparison_items,
            "shared_regional_weather_groups": shared_groups,
            "comparison_basis": "qualitative_evidence_only",
            "numerical_score_policy": SCORE_POLICY,
            "notes": notes,
        }

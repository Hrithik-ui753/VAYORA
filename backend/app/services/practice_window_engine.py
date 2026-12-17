"""Practice window predictor.

Evaluates each hourly forecast slot in the selected 24-48 hour horizon,
ranks usable slots, and ranks contiguous multi-hour practice windows.
Scores are relative and explainable. This engine never claims medical safety.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from app.config import Settings
from app.models.air_quality import POLLUTANT_FIELDS, ForecastSeries, ForecastSlot, ValidationStatus
from app.models.ground import Ground
from app.models.recommendation import (
    DataConfidence,
    HourlySlotScore,
    PracticeWindow,
    PracticeWindowsResult,
)
from app.services.confidence_engine import ConfidenceEngine, ConfidenceInputs
from app.services.data_validator import DataValidator
from app.services.scoring import (
    SlotScore,
    freshness_score,
    pollutant_labels,
    score_slot,
)
from app.utils.datetime_utils import (
    INDIA_TZ,
    age_minutes,
    aligned_horizon_start,
    ensure_utc,
    format_local,
    to_iso,
    utc_now,
)


@dataclass
class _SlotEvaluation:
    slot: ForecastSlot
    result: SlotScore
    low_confidence: bool
    warnings: list[str] = field(default_factory=list)


@dataclass
class _WindowCandidate:
    start: datetime
    end: datetime
    score: float
    evaluations: list[_SlotEvaluation]
    used_fields: list[str]
    warnings: list[str]
    confidence: DataConfidence


class PracticeWindowEngine:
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

    def predict(
        self,
        ground: Ground,
        series: ForecastSeries | None,
        *,
        horizon_hours: int | None = None,
        window_hours: int | None = None,
        limit: int | None = None,
        now: datetime | None = None,
        min_start_exclusive: datetime | None = None,
        exclude_starts: Iterable[datetime] | None = None,
    ) -> PracticeWindowsResult:
        current = now or self.now_fn()
        horizon = self.settings.default_practice_horizon_hours if horizon_hours is None else horizon_hours
        window_length = self.settings.default_window_hours if window_hours is None else window_hours
        top_n = self.settings.default_window_limit if limit is None else limit
        min_start = ensure_utc(min_start_exclusive) if min_start_exclusive is not None else None
        excluded_starts = {ensure_utc(value) for value in exclude_starts} if exclude_starts else set()

        if horizon < 1 or horizon > self.settings.max_practice_horizon_hours:
            raise ValueError(f"horizon_hours must be between 1 and {self.settings.max_practice_horizon_hours}.")
        if window_length < 1 or window_length > horizon:
            raise ValueError("window_hours must be between 1 and horizon_hours.")
        if top_n < 1:
            raise ValueError("limit must be at least 1.")

        base_limitations = [
            "Practice windows use hourly modelled forecast data only, not measured ground-level readings.",
            "No observed CPCB station reading is used at a specific hour; this is a forecast-only prediction.",
            "Suitability scores are relative planning indicators and do not claim that a time window is medically safe.",
        ]

        if series is None or not series.usable_slots():
            base_limitations.insert(0, "No stored forecast data is available for this ground.")
            return self._unavailable(
                ground, current, horizon, window_length, base_limitations
            )

        if series.is_mock:
            base_limitations.insert(0, "Forecast data is synthetic mock data, not live modelled forecast data.")
        stale, stale_note = self.validator.staleness_note(
            series.fetched_at,
            current,
            self.settings.forecast_stale_after_minutes,
            "Forecast fetch",
        )
        if stale and stale_note:
            base_limitations.insert(0, stale_note + " Windows are still evaluated, but confidence is reduced.")

        start = aligned_horizon_start(current, [slot.forecast_at for slot in series.usable_slots()])
        end = start + timedelta(hours=horizon)
        expected_times = [start + timedelta(hours=index) for index in range(horizon)]
        usable_by_time = {
            slot.forecast_at: slot
            for slot in series.usable_slots()
            if start <= slot.forecast_at < end
        }

        evaluations: dict[datetime, _SlotEvaluation] = {}
        for timestamp in expected_times:
            slot = usable_by_time.get(timestamp)
            if slot is None:
                continue
            result = score_slot(slot)
            if result.score is None:
                continue
            low_confidence = slot.validation_status != ValidationStatus.VALID or stale
            warnings: list[str] = []
            if result.missing:
                warnings.append(
                    "Missing pollutant values: " + ", ".join(pollutant_labels(result.missing)) + "."
                )
            if stale:
                warnings.append("Forecast fetch is stale.")
            if series.is_mock:
                warnings.append("Synthetic mock forecast data.")
            evaluations[timestamp] = _SlotEvaluation(
                slot=slot,
                result=result,
                low_confidence=low_confidence,
                warnings=warnings,
            )

        if not evaluations:
            base_limitations.insert(
                0, f"No usable forecast slots were found in the next {horizon} hours."
            )
            return self._unavailable(ground, current, horizon, window_length, base_limitations)

        # ---------------------------------------------------- overall confidence
        slot_scores = [item.result.score for item in evaluations.values() if item.result.score is not None]
        horizon_average = sum(slot_scores) / len(slot_scores)
        usable_count = len(evaluations)
        total_present = sum(len(item.result.used) for item in evaluations.values())
        total_possible = len(POLLUTANT_FIELDS) * usable_count
        completeness = 100.0 * total_present / float(total_possible) if total_possible else 0.0
        coverage = 100.0 * usable_count / float(horizon)
        forecast_age = max(0.0, age_minutes(current, series.fetched_at))
        series_freshness = freshness_score(forecast_age, self.settings.forecast_stale_after_minutes)

        if usable_count < horizon:
            base_limitations.append(
                f"Usable forecast data covers {usable_count} of {horizon} hourly slots in the horizon."
            )
        if completeness < 99.999:
            base_limitations.append(
                "Some forecast pollutant values are missing; affected slots use available pollutants and are flagged."
            )
        if any(item.low_confidence for item in evaluations.values()):
            base_limitations.append("One or more hourly slots have missing pollutants or stale forecast data.")

        source_label = (
            "MOCK forecast (synthetic, not live)" if series.is_mock
            else "Open-Meteo Air Quality API (modelled forecast, not measured)"
        )
        reliability = self.confidence_engine.source_reliability(
            observed_used=False, forecast_used=True, forecast_is_mock=series.is_mock
        )
        overall_confidence = self.confidence_engine.build(
            ConfidenceInputs(
                sources=[source_label],
                source_reliability=reliability,
                freshness_score=series_freshness,
                proximity_score=None,
                forecast_coverage=coverage,
                forecast_completeness=completeness,
                observed_used=False,
                last_updated=series.fetched_at,
                station_distance_km=None,
                limitations=base_limitations,
            )
        )

        # ---------------------------------------------------- hourly ranking
        hourly_entries = [
            HourlySlotScore(
                forecast_at=timestamp,
                score=round(item.result.score or 0.0, 2),
                rank=0,
                pollutants_available=pollutant_labels(item.result.used),
                pollutants_missing=pollutant_labels(item.result.missing),
                validation_status=ValidationStatus.STALE.value if stale else item.slot.validation_status.value,
                is_low_confidence=item.low_confidence,
            )
            for timestamp, item in evaluations.items()
        ]
        hourly_entries.sort(key=lambda entry: (-entry.score, entry.forecast_at))
        for rank, entry in enumerate(hourly_entries, start=1):
            entry.rank = rank

        # ---------------------------------------------------- windows
        candidates: list[_WindowCandidate] = []
        for offset in range(0, horizon - window_length + 1):
            window_times = [start + timedelta(hours=offset + step) for step in range(window_length)]
            # Eligibility filtering happens before ranking/non-overlap/top-N selection
            # so excluded (past or original-plan) candidates cannot crowd out future
            # alternatives or distort rank numbering and explanation counts.
            candidate_start = window_times[0]
            if min_start is not None and candidate_start <= min_start:
                continue
            if candidate_start in excluded_starts:
                continue
            if not all(timestamp in evaluations for timestamp in window_times):
                continue
            window_evals = [evaluations[timestamp] for timestamp in window_times]
            window_score = sum((item.result.score or 0.0) for item in window_evals) / window_length
            used_fields = [
                field for field in POLLUTANT_FIELDS
                if any(field in item.result.used for item in window_evals)
            ]
            present_fields = sum(len(item.result.used) for item in window_evals)
            possible_fields = len(POLLUTANT_FIELDS) * window_length
            window_completeness = 100.0 * present_fields / float(possible_fields)
            window_low_confidence = any(item.low_confidence for item in window_evals)

            window_limitations: list[str] = []
            if series.is_mock:
                window_limitations.append("Forecast data is synthetic mock data, not live modelled forecast data.")
                window_limitations.append("This window uses synthetic data, not measured or modelled live conditions.")
            else:
                window_limitations.append("This window uses modelled Open-Meteo forecast data, not measured readings.")
            if stale and stale_note:
                window_limitations.append(stale_note)
            window_limitations.extend(
                [
                    "Forecast-only window; no observed CPCB station reading is used at this hour.",
                    "Relative planning suitability only; not a medical safety claim.",
                ]
            )
            if window_completeness < 99.999:
                window_limitations.append(
                    "Some pollutant values are missing in this window; the score uses available pollutants only."
                )
            if window_low_confidence:
                window_limitations.append(
                    "Low-confidence window: at least one hour has missing pollutants or stale forecast data."
                )

            window_reliability = self.confidence_engine.source_reliability(
                observed_used=False, forecast_used=True, forecast_is_mock=series.is_mock
            )
            window_confidence = self.confidence_engine.build(
                ConfidenceInputs(
                    sources=[source_label],
                    source_reliability=window_reliability,
                    freshness_score=series_freshness,
                    proximity_score=None,
                    forecast_coverage=100.0,
                    forecast_completeness=window_completeness,
                    observed_used=False,
                    last_updated=series.fetched_at,
                    station_distance_km=None,
                    limitations=window_limitations,
                )
            )

            warnings: list[str] = []
            for item in window_evals:
                warnings.extend(item.warnings)
            if stale:
                warnings.append("Forecast fetch is stale.")
            if window_completeness < 99.999:
                warnings.append("This window has missing pollutant values; its score has lower confidence.")

            candidates.append(
                _WindowCandidate(
                    start=window_times[0],
                    end=window_times[-1] + timedelta(hours=1),
                    score=round(window_score, 2),
                    evaluations=window_evals,
                    used_fields=used_fields,
                    warnings=list(dict.fromkeys(warnings)),
                    confidence=window_confidence,
                )
            )

        candidates.sort(key=lambda item: (-item.score, item.start))
        windows: list[PracticeWindow] = []
        selected: list[_WindowCandidate] = []
        # Pick the best windows, then only non-overlapping alternatives so each
        # returned window is a genuinely different practice slot.
        for candidate in candidates:
            if len(selected) >= top_n:
                break
            if any(candidate.start < chosen.end and chosen.start < candidate.end for chosen in selected):
                continue
            selected.append(candidate)
            rank = len(selected)
            explanation = self._explain_window(
                candidate, rank, window_length, horizon, horizon_average
            )
            windows.append(
                PracticeWindow(
                    window_id=f"{ground.ground_id}:{to_iso(candidate.start)}:{window_length}h",
                    rank=rank,
                    start=candidate.start,
                    end=candidate.end,
                    score=candidate.score,
                    hourly_slot_count=window_length,
                    pollutants_considered=pollutant_labels(candidate.used_fields),
                    explanation=explanation,
                    warnings=candidate.warnings,
                    confidence=candidate.confidence,
                )
            )

        available = bool(windows)
        if available:
            best = windows[0]
            overall_explanation = (
                f"Best window starts {format_local(best.start, fmt='%d %b %H:%M %Z')} and ends "
                f"{format_local(best.end, fmt='%H:%M %Z')}, scoring {best.score:.2f}/100. "
                f"Evaluated {usable_count} usable hourly slot(s) across the next {horizon} hours and ranked "
                f"{len(candidates)} contiguous {window_length}-hour window(s); the top {len(windows)} non-overlapping "
                "window(s) are shown as alternative practice slots. "
                "Scores compare time slots for this ground using forecast pollutant concentrations only. "
                "They are relative planning indicators and not a medical safety claim."
            )
        else:
            base_limitations.append(
                f"No complete contiguous {window_length}-hour window is available in the next {horizon} hours."
            )
            overall_explanation = (
                f"No complete contiguous {window_length}-hour practice window could be formed from usable forecast "
                f"slots in the next {horizon} hours. No missing data was filled in."
            )

        return PracticeWindowsResult(
            ground_id=ground.ground_id,
            ground_name=ground.ground_name,
            generated_at=current,
            horizon_hours=horizon,
            window_hours=window_length,
            available=available,
            best_windows=windows,
            hourly_ranking=hourly_entries,
            confidence=overall_confidence,
            limitations=list(dict.fromkeys(base_limitations)),
            explanation=overall_explanation,
        )

    # ------------------------------------------------------------------ helpers
    def _unavailable(
        self,
        ground: Ground,
        current: datetime,
        horizon: int,
        window_length: int,
        limitations: list[str],
    ) -> PracticeWindowsResult:
        confidence = self.confidence_engine.build(
            ConfidenceInputs(
                sources=[],
                source_reliability=None,
                freshness_score=None,
                proximity_score=None,
                forecast_coverage=None,
                forecast_completeness=None,
                observed_used=False,
                last_updated=None,
                station_distance_km=None,
                limitations=limitations,
            )
        )
        return PracticeWindowsResult(
            ground_id=ground.ground_id,
            ground_name=ground.ground_name,
            generated_at=current,
            horizon_hours=horizon,
            window_hours=window_length,
            available=False,
            best_windows=[],
            hourly_ranking=[],
            confidence=confidence,
            limitations=list(dict.fromkeys(limitations)),
            explanation=(
                "No practice windows could be predicted because no usable forecast slots exist for this ground. "
                "No score was invented."
            ),
        )

    def _explain_window(
        self,
        candidate: _WindowCandidate,
        rank: int,
        window_length: int,
        horizon: int,
        horizon_average: float,
    ) -> str:
        start_local = format_local(candidate.start, fmt="%d %b %H:%M")
        end_local = format_local(candidate.end, fmt="%H:%M %Z")
        delta = candidate.score - horizon_average
        delta_text = (
            f"{delta:+.1f} points versus the {horizon}-hour average of {horizon_average:.1f}"
        )
        sub_means: dict[str, float] = {}
        for field in candidate.used_fields:
            values = [
                item.result.sub_scores[field]
                for item in candidate.evaluations
                if field in item.result.sub_scores
            ]
            if values:
                sub_means[field] = sum(values) / len(values)
        if sub_means:
            least = min(sub_means, key=sub_means.get)
            most = max(sub_means, key=sub_means.get)
            labels = dict(zip(candidate.used_fields, pollutant_labels(candidate.used_fields)))
            if least == most:
                pollutant_text = (
                    f"Only {labels[least]} contributed to this window score "
                    f"(mean relative sub-score {sub_means[least]:.0f}/100)."
                )
            else:
                pollutant_text = (
                    f"{labels[least]} is the least favourable component (mean relative sub-score "
                    f"{sub_means[least]:.0f}/100); {labels[most]} is the most favourable "
                    f"({sub_means[most]:.0f}/100)."
                )
        else:
            pollutant_text = "Pollutant contributions were unavailable."

        return (
            f"Rank {rank} {window_length}-hour window from {start_local} to {end_local} scored "
            f"{candidate.score:.2f}/100, {delta_text}. {pollutant_text} "
            f"Data confidence is {candidate.confidence.confidence_level} "
            f"({candidate.confidence.confidence_score:.1f}/100). "
            "This is a relative planning score, not a medical safety claim."
        )

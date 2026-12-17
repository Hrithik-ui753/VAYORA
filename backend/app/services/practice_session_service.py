"""Practice session planning, window evaluation and user-confirmed replanning.

All intelligence in this module is deterministic, rule-based decision logic built
on the existing practice-window engine, confidence engine and scoring helpers.
It is not machine learning. Every result is traceable to forecast inputs,
configured freshness/completeness rules and explicit product rules.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from uuid import uuid4

from app.config import Settings
from app.errors import BadRequestError, ConflictError, NotFoundError
from app.models.air_quality import POLLUTANT_FIELDS, ForecastSeries, ValidationStatus
from app.models.ground import Ground
from app.models.practice_session import (
    ConfirmReplanResult,
    CreatePracticeSessionResult,
    ForecastFreshness,
    PracticeReplanConfirmRequest,
    PracticeSession,
    PracticeSessionCreate,
    PracticeSessionList,
    PracticeSessionView,
    PracticeWindowRecommendations,
    ReplanAlternative,
    ReplanEvaluation,
    ReplanHistoryResponse,
    ReplanRecord,
    WindowEvaluation,
)
from app.models.recommendation import DataConfidence, PracticeWindow
from app.repositories.base import Repository
from app.services.confidence_engine import ConfidenceEngine, ConfidenceInputs
from app.services.data_validator import DataValidator
from app.services.ground_service import GroundService
from app.services.practice_window_engine import PracticeWindowEngine
from app.services.scoring import freshness_score, pollutant_labels, score_slot
from app.utils.datetime_utils import (
    age_minutes,
    aligned_horizon_start,
    ensure_utc,
    format_local,
    to_iso,
    utc_now,
)
from app.utils.logging import get_logger

logger = get_logger(__name__)

DEFAULT_REPLAN_REASON = "User confirmed the recommended alternative based on the current forecast evaluation."


class PracticeSessionService:
    def __init__(
        self,
        repository: Repository,
        settings: Settings,
        ground_service: GroundService,
        window_engine: PracticeWindowEngine,
        confidence_engine: ConfidenceEngine,
        *,
        validator: DataValidator | None = None,
        now_fn=utc_now,
    ) -> None:
        self.repository = repository
        self.settings = settings
        self.ground_service = ground_service
        self.window_engine = window_engine
        self.confidence_engine = confidence_engine
        self.validator = validator or DataValidator(settings.default_timezone)
        self.now_fn = now_fn

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _to_view(session: PracticeSession) -> PracticeSessionView:
        data = session.model_dump(exclude={"owner_sub"})
        data["replan_count"] = len(session.replan_history)
        return PracticeSessionView.model_validate(data)

    def _current(self, now: datetime | None) -> datetime:
        return ensure_utc(now) if now is not None else ensure_utc(self.now_fn())

    def _horizon_bounds(
        self, series: ForecastSeries | None, current: datetime
    ) -> tuple[datetime, datetime]:
        usable = series.usable_slots() if series is not None else []
        horizon = self.settings.max_practice_horizon_hours
        start = aligned_horizon_start(current, [slot.forecast_at for slot in usable])
        return start, start + timedelta(hours=horizon)

    def _stale_note(self, series: ForecastSeries | None, current: datetime) -> str | None:
        if series is None:
            return None
        stale, note = self.validator.staleness_note(
            series.fetched_at,
            current,
            self.settings.forecast_stale_after_minutes,
            "Forecast fetch",
        )
        if stale and note:
            return note
        if series.validation_status == ValidationStatus.STALE:
            return "Forecast fetch is marked stale."
        return None

    def _freshness(
        self,
        series: ForecastSeries | None,
        current: datetime,
        horizon_start: datetime | None,
        horizon_end: datetime | None,
    ) -> ForecastFreshness:
        stale_after = self.settings.forecast_stale_after_minutes
        if series is None:
            return ForecastFreshness(
                available=False,
                stale_after_minutes=stale_after,
                validation_status=ValidationStatus.UNAVAILABLE.value,
                horizon_start=horizon_start,
                horizon_end=horizon_end,
                usable_slot_count=0,
            )
        usable = series.usable_slots()
        usable_in_horizon = 0
        if horizon_start is not None and horizon_end is not None:
            usable_in_horizon = sum(
                1 for slot in usable if horizon_start <= slot.forecast_at < horizon_end
            )
        stale_note = self._stale_note(series, current)
        is_stale = stale_note is not None
        validation_status = (
            ValidationStatus.STALE.value if is_stale else series.validation_status.value
        )
        age = round(max(0.0, age_minutes(current, series.fetched_at)), 2)
        return ForecastFreshness(
            available=bool(usable),
            source=series.source,
            source_type=series.source_type,
            is_mock=series.is_mock,
            fetched_at=series.fetched_at,
            data_age_minutes=age,
            stale_after_minutes=stale_after,
            is_stale=is_stale,
            validation_status=validation_status,
            horizon_start=horizon_start,
            horizon_end=horizon_end,
            usable_slot_count=usable_in_horizon,
        )

    def _source_label(self, series: ForecastSeries | None) -> str:
        if series is None:
            return "No usable data source"
        if series.is_mock:
            return "MOCK forecast (synthetic, not live)"
        return "Open-Meteo Air Quality API (modelled forecast, not measured)"

    def _missing_data_for_horizon(
        self, series: ForecastSeries | None, horizon_start: datetime, horizon_end: datetime
    ) -> list[str]:
        if series is None:
            return ["No stored forecast data is available for this ground."]
        usable = series.usable_slots()
        if not usable:
            return ["No usable forecast slots are available for this ground."]
        horizon_hours = int((horizon_end - horizon_start).total_seconds() // 3600)
        horizon_slots = [
            slot for slot in usable if horizon_start <= slot.forecast_at < horizon_end
        ]
        messages: list[str] = []
        if len(horizon_slots) < horizon_hours:
            missing_slots = horizon_hours - len(horizon_slots)
            messages.append(
                f"Usable forecast data covers {len(horizon_slots)} of {horizon_hours} hourly slots "
                f"in the {horizon_hours}-hour horizon ({missing_slots} slot(s) missing)."
            )
        if horizon_slots:
            missing_fields = [
                field
                for field in POLLUTANT_FIELDS
                if any(getattr(slot, field) is None for slot in horizon_slots)
            ]
            if missing_fields:
                messages.append(
                    "Missing forecast pollutant values in some hours: "
                    + ", ".join(pollutant_labels(missing_fields))
                    + ". Missing values are kept as missing and were not replaced with zero."
                )
        return messages

    def _unavailable_confidence(self, limitations: list[str]) -> DataConfidence:
        # Uses the shared confidence engine so unavailable data always has an
        # explicit 'unknown' confidence rather than an invented score.
        return self.confidence_engine.build(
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

    def _build_confidence(
        self,
        *,
        series: ForecastSeries,
        current: datetime,
        coverage: float,
        completeness: float,
        limitations: list[str],
    ) -> DataConfidence:
        reliability = self.confidence_engine.source_reliability(
            observed_used=False,
            forecast_used=True,
            forecast_is_mock=series.is_mock,
        )
        forecast_age = max(0.0, age_minutes(current, series.fetched_at))
        window_freshness = freshness_score(
            forecast_age, self.settings.forecast_stale_after_minutes
        )
        return self.confidence_engine.build(
            ConfidenceInputs(
                sources=[self._source_label(series)],
                source_reliability=reliability,
                freshness_score=window_freshness,
                proximity_score=None,
                forecast_coverage=coverage,
                forecast_completeness=completeness,
                observed_used=False,
                last_updated=series.fetched_at,
                station_distance_km=None,
                limitations=limitations,
            )
        )

    # ------------------------------------------------------------------ window evaluation
    def _evaluate_window(
        self,
        ground: Ground,
        series: ForecastSeries | None,
        start: datetime,
        duration_hours: int,
        current: datetime,
    ) -> WindowEvaluation:
        start = ensure_utc(start)
        end = start + timedelta(hours=duration_hours)
        horizon_start, horizon_end = self._horizon_bounds(series, current)
        freshness = self._freshness(series, current, horizon_start, horizon_end)
        stale_note = self._stale_note(series, current)
        stale_data = [stale_note] if stale_note else []

        base_limitations = [
            "Practice windows use hourly modelled forecast data only, not measured ground-level readings.",
            "No observed CPCB station reading is used at a specific hour; this is a forecast-only evaluation.",
            "Suitability scores are relative planning indicators and do not claim that a time window is medically safe.",
        ]

        if series is None or not series.usable_slots():
            message = (
                "No stored forecast data is available for this ground."
                if series is None
                else "No usable forecast slots are available for this ground."
            )
            limitations = list(dict.fromkeys([message, *base_limitations]))
            confidence = self._unavailable_confidence(limitations)
            return WindowEvaluation(
                ground_id=ground.ground_id,
                ground_name=ground.ground_name,
                duration_hours=duration_hours,
                start=start,
                end=end,
                available=False,
                status="unavailable",
                score=None,
                confidence=confidence,
                data_freshness=freshness,
                missing_data=[message],
                stale_data=stale_data,
                warnings=list(dict.fromkeys([message, *stale_data])),
                explanation=f"{message} No score was invented for this window.",
            )

        if start < horizon_start or end > horizon_end:
            message = (
                f"The planned window is outside the current {self.settings.max_practice_horizon_hours}-hour "
                "forecast horizon. No forecast data was extrapolated or invented."
            )
            limitations = list(dict.fromkeys([message, *base_limitations, *stale_data]))
            confidence = self._build_confidence(
                series=series,
                current=current,
                coverage=0.0,
                completeness=0.0,
                limitations=limitations,
            )
            return WindowEvaluation(
                ground_id=ground.ground_id,
                ground_name=ground.ground_name,
                duration_hours=duration_hours,
                start=start,
                end=end,
                available=False,
                status="outside_forecast_horizon",
                score=None,
                confidence=confidence,
                data_freshness=freshness,
                missing_data=[message],
                stale_data=stale_data,
                warnings=list(dict.fromkeys([message, *stale_data])),
                explanation=message,
            )

        usable_by_time = {slot.forecast_at: slot for slot in series.usable_slots()}
        required_times = [start + timedelta(hours=index) for index in range(duration_hours)]
        present_slots = [
            usable_by_time[timestamp]
            for timestamp in required_times
            if timestamp in usable_by_time
        ]
        missing_times = [
            timestamp for timestamp in required_times if timestamp not in usable_by_time
        ]

        mock_warning = (
            "Forecast data is synthetic mock data, not live modelled forecast data."
            if series.is_mock
            else None
        )
        base_warnings = list(
            dict.fromkeys(
                item
                for item in [*stale_data, mock_warning] if item is not None
            )
        )

        if missing_times:
            coverage = 100.0 * len(present_slots) / float(duration_hours)
            total_present = sum(len(slot.present_pollutants()) for slot in present_slots)
            completeness = 100.0 * total_present / float(len(POLLUTANT_FIELDS) * duration_hours)
            missing_list = ", ".join(to_iso(timestamp) for timestamp in missing_times)
            missing_message = (
                f"Missing forecast slots: {len(missing_times)} of {duration_hours} required hour(s) "
                f"are unavailable ({missing_list}). No score was invented."
            )
            missing_data = [missing_message]
            limitations = list(
                dict.fromkeys([missing_message, *base_limitations, *base_warnings])
            )
            confidence = self._build_confidence(
                series=series,
                current=current,
                coverage=coverage,
                completeness=completeness,
                limitations=limitations,
            )
            explanation = (
                f"The {duration_hours}-hour window from {format_local(start, fmt='%d %b %H:%M %Z')} "
                f"to {format_local(end, fmt='%H:%M %Z')} cannot be scored because {len(missing_times)} "
                f"of {duration_hours} required hourly forecast slot(s) are missing. Missing data was not filled in."
            )
            return WindowEvaluation(
                ground_id=ground.ground_id,
                ground_name=ground.ground_name,
                duration_hours=duration_hours,
                start=start,
                end=end,
                available=False,
                status="incomplete",
                score=None,
                confidence=confidence,
                data_freshness=freshness,
                missing_data=missing_data,
                stale_data=stale_data,
                warnings=list(dict.fromkeys([*base_warnings, missing_message])),
                explanation=explanation,
            )

        slot_scores = [score_slot(slot) for slot in present_slots]
        if any(item.score is None for item in slot_scores):
            message = "All pollutant values were missing for at least one hour; no score was invented."
            limitations = list(dict.fromkeys([message, *base_limitations, *base_warnings]))
            confidence = self._build_confidence(
                series=series,
                current=current,
                coverage=100.0,
                completeness=0.0,
                limitations=limitations,
            )
            return WindowEvaluation(
                ground_id=ground.ground_id,
                ground_name=ground.ground_name,
                duration_hours=duration_hours,
                start=start,
                end=end,
                available=False,
                status="incomplete",
                score=None,
                confidence=confidence,
                data_freshness=freshness,
                missing_data=[message],
                stale_data=stale_data,
                warnings=list(dict.fromkeys([*base_warnings, message])),
                explanation=message,
            )

        scores = [float(item.score or 0.0) for item in slot_scores]
        score = round(sum(scores) / len(scores), 2)
        used_fields = [
            field
            for field in POLLUTANT_FIELDS
            if any(field in item.used for item in slot_scores)
        ]
        missing_fields = [
            field
            for field in POLLUTANT_FIELDS
            if any(field in item.missing for item in slot_scores)
        ]
        total_present = sum(len(item.used) for item in slot_scores)
        completeness = 100.0 * total_present / float(len(POLLUTANT_FIELDS) * duration_hours)

        missing_data: list[str] = []
        if missing_fields:
            message = (
                "Some forecast pollutant values are missing in this window: "
                + ", ".join(pollutant_labels(missing_fields))
                + ". The score uses available pollutants only; missing values were not replaced with zero."
            )
            missing_data.append(message)
            base_warnings.append(message)

        is_stale = bool(stale_data)
        status = "incomplete" if missing_fields else ("stale" if is_stale else "available")
        source_is_mock = series.is_mock
        window_limitations = list(
            dict.fromkeys(
                [
                    "Forecast-only window; uses hourly modelled forecast data, not measured ground-level readings."
                    if not source_is_mock
                    else "Forecast data is synthetic mock data, not measured or live modelled data.",
                    "No observed CPCB station reading is used at this hour.",
                    "Relative planning suitability only; not a medical safety claim.",
                    *base_warnings,
                ]
            )
        )
        confidence = self._build_confidence(
            series=series,
            current=current,
            coverage=100.0,
            completeness=completeness,
            limitations=window_limitations,
        )

        warnings = list(dict.fromkeys(base_warnings))
        explanation_parts = [
            f"The {duration_hours}-hour window from {format_local(start, fmt='%d %b %H:%M %Z')} "
            f"to {format_local(end, fmt='%H:%M %Z')} is covered by forecast slots and scores "
            f"{score:.2f}/100 on the relative planning scale.",
            f"Data confidence is {confidence.confidence_level} ({confidence.confidence_score:.1f}/100).",
            (
                "It uses synthetic mock forecast data."
                if source_is_mock
                else "It uses modelled Open-Meteo forecast data, not measured ground-level readings."
            ),
        ]
        if is_stale and stale_note:
            explanation_parts.append(f"{stale_note} Confidence is reduced.")
        if missing_fields:
            explanation_parts.append(
                "Some pollutant values were missing; the score uses available pollutants only."
            )
        explanation_parts.append("This is a relative planning indicator, not a medical safety claim.")

        return WindowEvaluation(
            ground_id=ground.ground_id,
            ground_name=ground.ground_name,
            duration_hours=duration_hours,
            start=start,
            end=end,
            available=True,
            status=status,
            score=score,
            confidence=confidence,
            data_freshness=freshness,
            missing_data=missing_data,
            stale_data=stale_data,
            warnings=warnings,
            pollutants_considered=pollutant_labels(used_fields),
            explanation=" ".join(explanation_parts),
        )

    # ------------------------------------------------------------------ recommendations
    def _build_recommendations(
        self,
        ground: Ground,
        series: ForecastSeries | None,
        duration_hours: int,
        current: datetime,
        engine_result,
        future_windows: list[PracticeWindow],
    ) -> PracticeWindowRecommendations:
        horizon = self.settings.max_practice_horizon_hours
        horizon_start, horizon_end = self._horizon_bounds(series, current)
        freshness = self._freshness(series, current, horizon_start, horizon_end)
        stale_note = self._stale_note(series, current)
        stale_data = [stale_note] if stale_note else []
        missing_data = self._missing_data_for_horizon(series, horizon_start, horizon_end)
        warnings: list[str] = []
        if series is not None and series.is_mock:
            warnings.append("Forecast data is synthetic mock data, not live modelled forecast data.")
        warnings.extend(stale_data)
        warnings = list(dict.fromkeys(warnings))

        # The engine now receives the future-start filter and any excluded starts
        # before ranking, so its explanation is built from the exact final window
        # list returned here. Only replace it when usable forecast data exists but
        # no eligible future candidate survived.
        explanation = engine_result.explanation
        limitations = list(engine_result.limitations)
        available = bool(engine_result.available and future_windows)
        if not future_windows and series is not None and series.usable_slots():
            message = (
                f"No future {duration_hours}-hour practice window could be formed from usable forecast "
                f"slots in the next {horizon} hours. No missing data was filled in."
            )
            limitations = list(dict.fromkeys([*limitations, message]))
            explanation = message

        notes = [
            "Recommendations are deterministic comparisons of modelled forecast pollutant concentrations for this ground; they are not predictions of measured ground-level readings.",
            "Observed CPCB AQI (Indian CPCB scale) is kept separate and is not used in these forecast-only window scores.",
            "Missing values are never replaced with zero.",
            "Scores are relative planning indicators, not medical safety claims.",
        ]
        return PracticeWindowRecommendations(
            ground_id=ground.ground_id,
            ground_name=ground.ground_name,
            generated_at=current,
            duration_hours=duration_hours,
            horizon_hours=horizon,
            available=available,
            windows=future_windows,
            confidence=engine_result.confidence,
            data_freshness=freshness,
            missing_data=missing_data,
            stale_data=stale_data,
            warnings=warnings,
            limitations=list(dict.fromkeys(limitations)),
            explanation=explanation,
            notes=notes,
        )

    def _predict_future_windows(
        self,
        ground: Ground,
        series: ForecastSeries | None,
        duration_hours: int,
        current: datetime,
        *,
        exclude_starts: tuple[datetime, ...] = (),
    ):
        engine_result = self.window_engine.predict(
            ground,
            series,
            horizon_hours=self.settings.max_practice_horizon_hours,
            window_hours=duration_hours,
            limit=self.settings.default_window_limit,
            now=current,
            min_start_exclusive=current,
            exclude_starts=exclude_starts,
        )
        # The engine applies the future/excluded-start filters before ranking and
        # non-overlap selection, so these are the final ranked windows with
        # contiguous ranks and matching explanations/counts.
        return engine_result, list(engine_result.best_windows)

    def get_recommendations(
        self,
        ground_id: str,
        *,
        duration_hours: int = 3,
        now: datetime | None = None,
    ) -> PracticeWindowRecommendations:
        if duration_hours < 1 or duration_hours > 6:
            raise BadRequestError(
                "duration_hours must be between 1 and 6.",
                details={"duration_hours": duration_hours},
                code="INVALID_DURATION",
            )
        ground = self.ground_service.get_ground(ground_id)
        series = self.repository.get_forecast_series(ground.ground_id)
        current = self._current(now)
        engine_result, future_windows = self._predict_future_windows(
            ground, series, duration_hours, current
        )
        return self._build_recommendations(
            ground, series, duration_hours, current, engine_result, future_windows
        )

    # ------------------------------------------------------------------ sessions
    def create_session(
        self,
        payload: PracticeSessionCreate,
        *,
        owner_sub: str,
        now: datetime | None = None,
    ) -> CreatePracticeSessionResult:
        if payload.duration_hours < 1 or payload.duration_hours > 6:
            raise BadRequestError(
                "duration_hours must be between 1 and 6.",
                details={"duration_hours": payload.duration_hours},
                code="INVALID_DURATION",
            )
        current = self._current(now)
        ground = self.ground_service.get_ground(payload.ground_id)
        planned_start = ensure_utc(payload.planned_start)
        if planned_start <= current:
            raise BadRequestError(
                "planned_start must be in the future. Past practice sessions cannot be created.",
                details={"planned_start": to_iso(planned_start), "now": to_iso(current)},
                code="PLANNED_START_IN_PAST",
            )
        max_start = current + timedelta(days=self.settings.practice_session_max_days_ahead)
        if planned_start > max_start:
            raise BadRequestError(
                f"planned_start must be within {self.settings.practice_session_max_days_ahead} days of the current time.",
                details={
                    "planned_start": to_iso(planned_start),
                    "latest_allowed_start": to_iso(max_start),
                },
                code="PLANNED_START_TOO_FAR",
            )
        series = self.repository.get_forecast_series(ground.ground_id)
        if series is not None and series.usable_slots():
            grid_anchor = aligned_horizon_start(
                planned_start, [slot.forecast_at for slot in series.usable_slots()]
            )
            actual_offset = (planned_start.minute, planned_start.second, planned_start.microsecond)
            grid_offset = (grid_anchor.minute, grid_anchor.second, 0)
            if actual_offset != grid_offset:
                expected_ist_minute = (grid_anchor.minute + 30) % 60
                raise BadRequestError(
                    "planned_start must align to an hourly forecast slot boundary for this ground "
                    f"(minutes :{expected_ist_minute:02d} in IST for the stored forecast grid). "
                    "Choose a supported hourly start time.",
                    details={
                        "planned_start": to_iso(planned_start),
                        "required_minute_in_ist": expected_ist_minute,
                        "required_minute_in_utc": grid_anchor.minute,
                    },
                    code="PLANNED_START_NOT_ALIGNED",
                )
        planned_end = planned_start + timedelta(hours=payload.duration_hours)
        session = PracticeSession(
            session_id=f"ps_{uuid4().hex}",
            owner_sub=owner_sub,
            ground_id=ground.ground_id,
            ground_name=ground.ground_name,
            planned_start=planned_start,
            planned_end=planned_end,
            original_planned_start=planned_start,
            original_planned_end=planned_end,
            duration_hours=payload.duration_hours,
            practice_type=payload.practice_type,
            status="planned",
            version=1,
            created_at=current,
            updated_at=current,
            last_replanned_at=None,
            replan_history=[],
        )
        created = self.repository.create_practice_session(session)
        if not created:
            raise ConflictError(
                "A practice session with this identifier already exists.",
                details={"session_id": session.session_id},
                code="SESSION_ALREADY_EXISTS",
            )
        evaluation = self._evaluate_window(
            ground, series, planned_start, payload.duration_hours, current
        )
        engine_result, future_windows = self._predict_future_windows(
            ground, series, payload.duration_hours, current
        )
        recommendations = self._build_recommendations(
            ground, series, payload.duration_hours, current, engine_result, future_windows
        )
        logger.info(
            "practice_session_created",
            extra={
                "event": "practice_session_created",
                "session_id": session.session_id,
                "ground_id": ground.ground_id,
                "duration_hours": payload.duration_hours,
            },
        )
        return CreatePracticeSessionResult(
            session=self._to_view(session),
            evaluation=evaluation,
            recommendations=recommendations,
        )

    def _require_session(self, owner_sub: str, session_id: str) -> PracticeSession:
        session = self.repository.get_practice_session(owner_sub, session_id)
        if session is None:
            # Owner-scoped lookups return 404 for both unknown and non-owned ids,
            # so another user's session existence is not disclosed.
            raise NotFoundError(
                "Practice session was not found.",
                details={"session_id": session_id},
                code="SESSION_NOT_FOUND",
            )
        return session

    def list_sessions(self, *, owner_sub: str) -> PracticeSessionList:
        sessions = self.repository.list_practice_sessions(owner_sub)
        views = [self._to_view(session) for session in sessions]
        return PracticeSessionList(count=len(views), sessions=views)

    def get_session(self, owner_sub: str, session_id: str) -> PracticeSessionView:
        session = self._require_session(owner_sub, session_id)
        return self._to_view(session)

    def get_replan_history(self, owner_sub: str, session_id: str) -> ReplanHistoryResponse:
        session = self._require_session(owner_sub, session_id)
        return ReplanHistoryResponse(
            session_id=session.session_id,
            ground_id=session.ground_id,
            ground_name=session.ground_name,
            status=session.status,
            version=session.version,
            original_planned_start=session.original_planned_start,
            original_planned_end=session.original_planned_end,
            current_planned_start=session.planned_start,
            current_planned_end=session.planned_end,
            last_replanned_at=session.last_replanned_at,
            count=len(session.replan_history),
            history=list(session.replan_history),
        )

    # ------------------------------------------------------------------ replanning
    @staticmethod
    def _comparison_summary(
        original: WindowEvaluation,
        alternative: PracticeWindow,
        duration_hours: int,
    ) -> tuple[str, float | None]:
        confidence_text = (
            f"{alternative.confidence.confidence_level} "
            f"({alternative.confidence.confidence_score:.1f}/100)"
        )
        if original.available and original.score is not None:
            delta = round(alternative.score - original.score, 2)
            direction = "higher" if delta > 0 else "lower" if delta < 0 else "equal"
            summary = (
                f"Alternative scores {alternative.score:.2f}/100 versus the original window's "
                f"{original.score:.2f}/100 ({delta:+.2f} points, {direction}). "
                f"Same ground and {duration_hours}-hour duration. Alternative confidence is "
                f"{confidence_text}; original confidence is {original.confidence.confidence_level} "
                f"({original.confidence.confidence_score:.1f}/100). "
                "Scores are relative planning indicators, not medical safety claims."
            )
            return summary, delta
        summary = (
            f"The original window could not be scored (status: {original.status}); "
            f"this alternative is fully covered and scores {alternative.score:.2f}/100 with "
            f"{confidence_text} confidence. Same ground and {duration_hours}-hour duration. "
            "Scores are relative planning indicators, not medical safety claims."
        )
        return summary, None

    def _build_replan_evaluation(
        self,
        session: PracticeSession,
        ground: Ground,
        series: ForecastSeries | None,
        current: datetime,
    ) -> ReplanEvaluation:
        original_evaluation = self._evaluate_window(
            ground,
            series,
            session.planned_start,
            session.duration_hours,
            current,
        )
        engine_result, future_windows = self._predict_future_windows(
            ground,
            series,
            session.duration_hours,
            current,
            exclude_starts=(session.planned_start,),
        )
        recommendation_meta = self._build_recommendations(
            ground, series, session.duration_hours, current, engine_result, future_windows
        )
        candidate_windows = future_windows

        alternatives: list[ReplanAlternative] = []
        for window in candidate_windows:
            alt_eval = self._evaluate_window(
                ground, series, window.start, session.duration_hours, current
            )
            comparison_summary, delta = self._comparison_summary(
                original_evaluation, window, session.duration_hours
            )
            alt_warnings = list(dict.fromkeys([*window.warnings, *alt_eval.stale_data]))
            alternatives.append(
                ReplanAlternative(
                    alternative_id=window.window_id,
                    rank=window.rank,
                    start=window.start,
                    end=window.end,
                    score=window.score,
                    confidence=window.confidence,
                    data_freshness=alt_eval.data_freshness,
                    pollutants_considered=window.pollutants_considered,
                    warnings=alt_warnings,
                    missing_data=alt_eval.missing_data,
                    stale_data=alt_eval.stale_data,
                    explanation=window.explanation,
                    comparison_summary=comparison_summary,
                    score_delta_vs_original=delta,
                )
            )

        no_alternative_reason: str | None = None
        if not alternatives:
            if series is None or not series.usable_slots():
                no_alternative_reason = (
                    "No usable forecast data is available for this ground, so no alternative window can be generated."
                )
            elif not engine_result.available:
                no_alternative_reason = (
                    f"No complete contiguous {session.duration_hours}-hour alternative practice window "
                    f"is available in the next {self.settings.max_practice_horizon_hours} hours at this "
                    "ground (the original planned start is excluded from alternatives)."
                )
            elif not future_windows:
                no_alternative_reason = (
                    "Forecast windows exist, but none start in the future within the current forecast horizon."
                )
            else:
                no_alternative_reason = (
                    "No alternative window differing from the original planned window was found at this ground."
                )

        if alternatives:
            best = alternatives[0]
            original_text = (
                f"scored {original_evaluation.score:.2f}/100"
                if original_evaluation.score is not None
                else "has no score"
            )
            explanation = (
                f"Evaluated the original {session.duration_hours}-hour window at {ground.ground_name} "
                f"against current forecast data: it is {original_evaluation.status} and {original_text}. "
                f"Found {len(alternatives)} future alternative window(s) at the same ground with the same "
                f"duration. Best alternative starts {format_local(best.start, fmt='%d %b %H:%M %Z')} "
                f"and scores {best.score:.2f}/100. The stored session has not been changed; explicit "
                "confirmation is required."
            )
        else:
            explanation = f"{no_alternative_reason} The stored session has not been changed."

        notes = [
            "Alternatives are evaluated only at the session's current ground and duration.",
            "Observed CPCB AQI (Indian CPCB scale) is kept separate and is not used in forecast window scoring.",
            "No session is modified until you explicitly confirm a replacement.",
            "Missing values are never replaced with zero; stale or incomplete data is flagged and reduces confidence.",
        ]
        return ReplanEvaluation(
            session_id=session.session_id,
            ground_id=ground.ground_id,
            ground_name=ground.ground_name,
            evaluated_at=current,
            session_version=session.version,
            requires_confirmation=True,
            available=bool(alternatives),
            original_evaluation=original_evaluation,
            alternatives=alternatives,
            no_alternative_reason=no_alternative_reason,
            confidence=engine_result.confidence,
            data_freshness=recommendation_meta.data_freshness,
            missing_data=recommendation_meta.missing_data,
            stale_data=recommendation_meta.stale_data,
            warnings=recommendation_meta.warnings,
            limitations=recommendation_meta.limitations,
            explanation=explanation,
            notes=notes,
        )

    def evaluate_replan(
        self,
        owner_sub: str,
        session_id: str,
        *,
        now: datetime | None = None,
    ) -> ReplanEvaluation:
        session = self._require_session(owner_sub, session_id)
        current = self._current(now)
        if session.planned_start <= current:
            raise BadRequestError(
                "Only future practice sessions can be replanned.",
                details={
                    "session_id": session.session_id,
                    "planned_start": to_iso(session.planned_start),
                    "now": to_iso(current),
                },
                code="SESSION_IN_PAST",
            )
        ground = self.ground_service.get_ground(session.ground_id)
        series = self.repository.get_forecast_series(ground.ground_id)
        return self._build_replan_evaluation(session, ground, series, current)

    def confirm_replan(
        self,
        owner_sub: str,
        session_id: str,
        payload: PracticeReplanConfirmRequest,
        *,
        now: datetime | None = None,
    ) -> ConfirmReplanResult:
        session = self._require_session(owner_sub, session_id)
        current = self._current(now)
        if session.version != payload.expected_version:
            raise ConflictError(
                "The practice session has already been updated or already has a replanning decision. "
                "Reload the session before evaluating or confirming another replan.",
                details={
                    "session_id": session.session_id,
                    "expected_version": payload.expected_version,
                    "current_version": session.version,
                },
                code="SESSION_VERSION_CONFLICT",
            )
        if session.planned_start <= current:
            raise BadRequestError(
                "Only future practice sessions can be replanned.",
                details={
                    "session_id": session.session_id,
                    "planned_start": to_iso(session.planned_start),
                    "now": to_iso(current),
                },
                code="SESSION_IN_PAST",
            )
        ground = self.ground_service.get_ground(session.ground_id)
        series = self.repository.get_forecast_series(ground.ground_id)
        fresh_evaluation = self._build_replan_evaluation(session, ground, series, current)
        selected_start = ensure_utc(payload.replacement_start)
        selected = next(
            (alt for alt in fresh_evaluation.alternatives if alt.start == selected_start),
            None,
        )
        if selected is not None and payload.alternative_window_id is not None:
            if payload.alternative_window_id != selected.alternative_id:
                raise BadRequestError(
                    "The selected alternative does not match the replacement start.",
                    details={
                        "replacement_start": to_iso(selected_start),
                        "alternative_window_id": payload.alternative_window_id,
                        "matched_alternative_id": selected.alternative_id,
                    },
                    code="INVALID_REPLAN_SELECTION",
                )
        if selected is None:
            raise ConflictError(
                "The selected replacement window is not available from the current forecast evaluation. "
                "Re-evaluate alternatives before confirming.",
                details={
                    "session_id": session.session_id,
                    "selected_start": to_iso(selected_start),
                    "available_starts": [to_iso(alt.start) for alt in fresh_evaluation.alternatives],
                },
                code="REPLACEMENT_UNAVAILABLE",
            )
        replacement_evaluation = self._evaluate_window(
            ground, series, selected.start, session.duration_hours, current
        )
        if not replacement_evaluation.available or replacement_evaluation.score is None:
            raise ConflictError(
                "The selected replacement window is not currently evaluable. "
                "Re-evaluate alternatives before confirming.",
                details={
                    "session_id": session.session_id,
                    "selected_start": to_iso(selected_start),
                    "status": replacement_evaluation.status,
                },
                code="REPLACEMENT_UNAVAILABLE",
            )
        reason = payload.reason or DEFAULT_REPLAN_REASON
        record = ReplanRecord(
            replan_id=f"rp_{uuid4().hex}",
            sequence=len(session.replan_history) + 1,
            decided_at=current,
            selected_alternative_id=selected.alternative_id,
            original_window=fresh_evaluation.original_evaluation,
            replacement_window=replacement_evaluation,
            reason=reason,
            comparison_summary=selected.comparison_summary,
            session_version_before=session.version,
        )
        updated = session.model_copy(
            update={
                "planned_start": selected.start,
                "planned_end": selected.end,
                "status": "replanned",
                "updated_at": current,
                "last_replanned_at": current,
                "replan_history": [*session.replan_history, record],
            }
        )
        persisted = self.repository.update_practice_session(
            updated, expected_version=session.version
        )
        if not persisted:
            raise ConflictError(
                "The practice session was updated by another request. Reload and review it before confirming.",
                details={"session_id": session.session_id, "expected_version": session.version},
                code="SESSION_VERSION_CONFLICT",
            )
        updated = updated.model_copy(update={"version": session.version + 1})
        logger.info(
            "practice_session_replanned",
            extra={
                "event": "practice_session_replanned",
                "session_id": session.session_id,
                "version": updated.version,
                "sequence": record.sequence,
            },
        )
        return ConfirmReplanResult(session=self._to_view(updated), decision=record)

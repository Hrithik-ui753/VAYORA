"""Practice session planning, window evaluation and replanning models."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator

from app.models.ground import GROUND_ID_PATTERN
from app.models.recommendation import DataConfidence, PracticeWindow
from app.utils.datetime_utils import INDIA_TZ, ensure_utc

SESSION_ID_PATTERN = re.compile(r"^ps_[a-f0-9]{16,64}$")
PRACTICE_SESSION_KEY_PREFIX = "practice_session#"

PracticeType = Literal["batting", "bowling", "fielding", "general_practice"]
SessionStatus = Literal["planned", "replanned"]

WindowEvaluationStatus = Literal[
    "available",
    "stale",
    "incomplete",
    "unavailable",
    "outside_forecast_horizon",
]


def practice_session_partition(owner_sub: str) -> str:
    """DynamoDB partition key for one owner's practice sessions."""
    return f"{PRACTICE_SESSION_KEY_PREFIX}{owner_sub}"


def _aware_utc(value: datetime) -> datetime:
    return ensure_utc(value)


class ForecastFreshness(BaseModel):
    """Freshness metadata for the modelled forecast data behind a decision."""

    available: bool = False
    source: str | None = None
    source_type: str | None = None
    is_mock: bool = False
    fetched_at: datetime | None = None
    data_age_minutes: float | None = None
    stale_after_minutes: int
    is_stale: bool = False
    validation_status: str = "unavailable"
    horizon_start: datetime | None = None
    horizon_end: datetime | None = None
    usable_slot_count: int = 0

    @field_validator("fetched_at", "horizon_start", "horizon_end")
    @classmethod
    def _utc_optional(cls, value: datetime | None) -> datetime | None:
        return _aware_utc(value) if value is not None else None


class PracticeSessionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ground_id: str = Field(min_length=2, max_length=64, pattern=GROUND_ID_PATTERN.pattern)
    planned_start: datetime = Field(
        description="Planned date and preferred start time as an ISO-8601 timestamp with timezone offset."
    )
    duration_hours: int = Field(ge=1, le=6, description="Practice duration in whole hours (1 to 6).")
    practice_type: PracticeType = "general_practice"

    @field_validator("planned_start")
    @classmethod
    def _utc(cls, value: datetime) -> datetime:
        return _aware_utc(value)


class PracticeReplanConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    replacement_start: datetime
    alternative_window_id: str | None = Field(default=None, max_length=200)
    reason: str | None = Field(default=None, max_length=500)

    @field_validator("replacement_start")
    @classmethod
    def _utc(cls, value: datetime) -> datetime:
        return _aware_utc(value)

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class WindowEvaluation(BaseModel):
    """Deterministic evaluation of one exact planned practice window."""

    ground_id: str
    ground_name: str
    duration_hours: int
    start: datetime
    end: datetime
    available: bool
    status: WindowEvaluationStatus
    score: float | None = Field(default=None, ge=0.0, le=100.0)
    confidence: DataConfidence
    data_freshness: ForecastFreshness
    missing_data: list[str] = Field(default_factory=list)
    stale_data: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    pollutants_considered: list[str] = Field(default_factory=list)
    explanation: str

    @field_validator("start", "end")
    @classmethod
    def _utc(cls, value: datetime) -> datetime:
        return _aware_utc(value)


class PracticeWindowRecommendations(BaseModel):
    """Duration-aware practice-window recommendations from the shared window engine."""

    ground_id: str
    ground_name: str
    generated_at: datetime
    duration_hours: int
    horizon_hours: int
    available: bool
    windows: list[PracticeWindow] = Field(default_factory=list)
    confidence: DataConfidence
    data_freshness: ForecastFreshness
    missing_data: list[str] = Field(default_factory=list)
    stale_data: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    explanation: str
    notes: list[str] = Field(default_factory=list)

    @field_validator("generated_at")
    @classmethod
    def _utc(cls, value: datetime) -> datetime:
        return _aware_utc(value)


class ReplanAlternative(BaseModel):
    alternative_id: str
    rank: int
    start: datetime
    end: datetime
    score: float = Field(ge=0.0, le=100.0)
    confidence: DataConfidence
    data_freshness: ForecastFreshness
    pollutants_considered: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    missing_data: list[str] = Field(default_factory=list)
    stale_data: list[str] = Field(default_factory=list)
    explanation: str
    comparison_summary: str
    score_delta_vs_original: float | None = None

    @field_validator("start", "end")
    @classmethod
    def _utc(cls, value: datetime) -> datetime:
        return _aware_utc(value)


class ReplanEvaluation(BaseModel):
    """Ephemeral replan assessment. It never mutates the stored session."""

    session_id: str
    ground_id: str
    ground_name: str
    evaluated_at: datetime
    session_version: int
    requires_confirmation: bool = True
    available: bool
    original_evaluation: WindowEvaluation
    alternatives: list[ReplanAlternative] = Field(default_factory=list)
    no_alternative_reason: str | None = None
    confidence: DataConfidence
    data_freshness: ForecastFreshness
    missing_data: list[str] = Field(default_factory=list)
    stale_data: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    explanation: str
    notes: list[str] = Field(default_factory=list)

    @field_validator("evaluated_at")
    @classmethod
    def _utc(cls, value: datetime) -> datetime:
        return _aware_utc(value)


class ReplanRecord(BaseModel):
    """Immutable record of a user-confirmed replacement decision."""

    replan_id: str
    sequence: int = Field(ge=1)
    decided_at: datetime
    selected_alternative_id: str | None = None
    original_window: WindowEvaluation
    replacement_window: WindowEvaluation
    reason: str
    comparison_summary: str
    session_version_before: int = Field(ge=1)

    @field_validator("decided_at")
    @classmethod
    def _utc(cls, value: datetime) -> datetime:
        return _aware_utc(value)


class PracticeSession(BaseModel):
    """Stored practice session. owner_sub is internal and never returned by the API."""

    model_config = ConfigDict(extra="ignore")

    session_id: str
    owner_sub: str
    ground_id: str
    ground_name: str
    planned_start: datetime
    planned_end: datetime
    original_planned_start: datetime
    original_planned_end: datetime
    duration_hours: int = Field(ge=1, le=6)
    practice_type: PracticeType = "general_practice"
    status: SessionStatus = "planned"
    version: int = Field(default=1, ge=1)
    created_at: datetime
    updated_at: datetime
    last_replanned_at: datetime | None = None
    replan_history: list[ReplanRecord] = Field(default_factory=list)

    @field_validator(
        "planned_start",
        "planned_end",
        "original_planned_start",
        "original_planned_end",
        "created_at",
        "updated_at",
        "last_replanned_at",
    )
    @classmethod
    def _utc(cls, value: datetime | None) -> datetime | None:
        return _aware_utc(value) if value is not None else None


class PracticeSessionView(BaseModel):
    """Owner-facing practice session response (owner_sub is never exposed)."""

    session_id: str
    ground_id: str
    ground_name: str
    planned_start: datetime
    planned_end: datetime
    original_planned_start: datetime
    original_planned_end: datetime
    duration_hours: int
    practice_type: PracticeType
    status: SessionStatus
    version: int
    created_at: datetime
    updated_at: datetime
    last_replanned_at: datetime | None = None
    replan_count: int = 0
    replan_history: list[ReplanRecord] = Field(default_factory=list)

    @field_validator(
        "planned_start",
        "planned_end",
        "original_planned_start",
        "original_planned_end",
        "created_at",
        "updated_at",
        "last_replanned_at",
    )
    @classmethod
    def _utc(cls, value: datetime | None) -> datetime | None:
        return _aware_utc(value) if value is not None else None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def planned_date(self) -> str:
        """Planned date in the configured India planning timezone."""
        return self.planned_start.astimezone(INDIA_TZ).date().isoformat()

    @computed_field  # type: ignore[prop-decorator]
    @property
    def preferred_start_time(self) -> str:
        """Preferred start time (HH:MM) in the configured India planning timezone."""
        return self.planned_start.astimezone(INDIA_TZ).strftime("%H:%M")


class PracticeSessionList(BaseModel):
    count: int
    sessions: list[PracticeSessionView] = Field(default_factory=list)


class CreatePracticeSessionResult(BaseModel):
    session: PracticeSessionView
    evaluation: WindowEvaluation
    recommendations: PracticeWindowRecommendations


class ConfirmReplanResult(BaseModel):
    session: PracticeSessionView
    decision: ReplanRecord


class ReplanHistoryResponse(BaseModel):
    session_id: str
    ground_id: str
    ground_name: str
    status: SessionStatus
    version: int
    original_planned_start: datetime
    original_planned_end: datetime
    current_planned_start: datetime
    current_planned_end: datetime
    last_replanned_at: datetime | None = None
    count: int
    history: list[ReplanRecord] = Field(default_factory=list)

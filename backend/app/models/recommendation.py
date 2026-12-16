"""Recommendation, confidence, practice window and subscription models."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.utils.datetime_utils import ensure_utc


class DataConfidence(BaseModel):
    """Confidence in the data behind a recommendation. This is not a safety label."""

    confidence_level: Literal["high", "medium", "low", "very_low", "unknown"]
    confidence_score: float = Field(ge=0.0, le=100.0)
    data_source: str
    sources: list[str] = Field(default_factory=list)
    last_updated: datetime | None = None
    station_distance_km: float | None = Field(default=None, ge=0.0)
    limitations: list[str] = Field(default_factory=list)
    factors: dict[str, float | None] = Field(default_factory=dict)

    @field_validator("last_updated")
    @classmethod
    def _utc(cls, value: datetime | None) -> datetime | None:
        return ensure_utc(value) if value is not None else None


class GroundScore(BaseModel):
    ground_id: str
    ground_name: str
    city: str
    score: float | None = Field(default=None, ge=0.0, le=100.0)
    rank: int | None = None
    available: bool = False
    forecast_only: bool = True
    pollutants_considered: list[str] = Field(default_factory=list)
    data_freshness: dict[str, float | str | None] = Field(default_factory=dict)
    observed_aqi: float | None = Field(default=None, ge=0.0, le=500.0)
    observed_scale: str | None = None
    forecast_score: float | None = Field(default=None, ge=0.0, le=100.0)
    station_distance_km: float | None = Field(default=None, ge=0.0)
    weights_used: dict[str, float] = Field(default_factory=dict)
    component_scores: dict[str, float | None] = Field(default_factory=dict)
    source_information: list[str] = Field(default_factory=list)
    explanation: str
    limitations: list[str] = Field(default_factory=list)
    confidence: DataConfidence


class GroundComparisonResult(BaseModel):
    generated_at: datetime
    forecast_only: bool
    grounds: list[GroundScore] = Field(default_factory=list)
    ranking: list[str] = Field(default_factory=list)
    weights_configured: dict[str, float] = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)

    @field_validator("generated_at")
    @classmethod
    def _utc(cls, value: datetime) -> datetime:
        return ensure_utc(value)


class HourlySlotScore(BaseModel):
    forecast_at: datetime
    score: float = Field(ge=0.0, le=100.0)
    rank: int
    pollutants_available: list[str] = Field(default_factory=list)
    pollutants_missing: list[str] = Field(default_factory=list)
    validation_status: str
    is_low_confidence: bool = False

    @field_validator("forecast_at")
    @classmethod
    def _utc(cls, value: datetime) -> datetime:
        return ensure_utc(value)


class PracticeWindow(BaseModel):
    window_id: str
    rank: int
    start: datetime
    end: datetime
    score: float = Field(ge=0.0, le=100.0)
    hourly_slot_count: int
    pollutants_considered: list[str] = Field(default_factory=list)
    explanation: str
    warnings: list[str] = Field(default_factory=list)
    confidence: DataConfidence

    @field_validator("start", "end")
    @classmethod
    def _utc(cls, value: datetime) -> datetime:
        return ensure_utc(value)


class PracticeWindowsResult(BaseModel):
    ground_id: str
    ground_name: str
    generated_at: datetime
    horizon_hours: int
    window_hours: int
    available: bool
    best_windows: list[PracticeWindow] = Field(default_factory=list)
    hourly_ranking: list[HourlySlotScore] = Field(default_factory=list)
    confidence: DataConfidence
    limitations: list[str] = Field(default_factory=list)
    explanation: str = ""

    @field_validator("generated_at")
    @classmethod
    def _utc(cls, value: datetime) -> datetime:
        return ensure_utc(value)


class CityRecommendationItem(BaseModel):
    ground_id: str
    ground_name: str
    rank: int | None = None
    score: float | None = Field(default=None, ge=0.0, le=100.0)
    available: bool = False
    planning_status: str
    forecast_only: bool = True
    best_window: PracticeWindow | None = None
    confidence: DataConfidence
    explanation: str
    limitations: list[str] = Field(default_factory=list)


class CityRecommendationsResult(BaseModel):
    city: str
    generated_at: datetime
    count: int
    grounds: list[CityRecommendationItem] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)

    @field_validator("generated_at")
    @classmethod
    def _utc(cls, value: datetime) -> datetime:
        return ensure_utc(value)


class NotificationSubscriptionRequest(BaseModel):
    ground_id: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9][a-z0-9_-]{1,63}$")
    email: EmailStr
    score_change_threshold: float | None = Field(default=None, ge=1.0, le=100.0)


SubscriptionLifecycle = Literal[
    "PENDING_REGISTRATION",
    "PENDING_CONFIRMATION",
    "ACTIVE",
    "UNSUBSCRIBING",
    "INACTIVE",
    "REGISTRATION_FAILED",
    "CLEANUP_REQUIRED",
]


class NotificationSubscription(BaseModel):
    subscription_id: str
    ground_id: str
    email: str
    score_change_threshold: float
    active: bool = True
    created_at: datetime
    updated_at: datetime
    last_notified_at: datetime | None = None
    last_notified_score: float | None = None
    last_planning_status: str | None = None
    last_alert_signature: str | None = None
    # Optimistic lock counter. Every conditional write must match the stored version.
    version: int = Field(default=1, ge=1)
    # Stable authenticated owner identifier. Legacy records have no owner.
    owner_sub: str | None = None
    # Explicit lifecycle state. Legacy records default to ACTIVE so existing delivery keeps working.
    lifecycle_state: SubscriptionLifecycle = "ACTIVE"
    # Timestamp for an interrupted registration claim; used for safe retry after a timeout.
    registration_started_at: datetime | None = None
    # SNS subscription ARN created for this email + ground filter (live mode only).
    sns_subscription_arn: str | None = None

    @field_validator("created_at", "updated_at", "last_notified_at", "registration_started_at")
    @classmethod
    def _utc(cls, value: datetime | None) -> datetime | None:
        return ensure_utc(value) if value is not None else None

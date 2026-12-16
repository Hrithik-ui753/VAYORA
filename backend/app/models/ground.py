"""Cricket ground registry models."""

from __future__ import annotations

import re
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

GROUND_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{1,63}$")


def normalize_city(value: str) -> str:
    """Normalize city spelling so filters and the DynamoDB city index match."""
    cleaned = " ".join(value.strip().split())
    if not cleaned:
        raise ValueError("city must not be empty")
    return cleaned.title()


class GroundBase(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    ground_name: str = Field(min_length=1, max_length=120)
    city: str = Field(min_length=1, max_length=80)
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    address: str = Field(min_length=1, max_length=300)
    nearest_monitoring_station_id: str | None = Field(default=None, max_length=160)

    @field_validator("ground_name", "address")
    @classmethod
    def _non_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        return value.strip()

    @field_validator("city")
    @classmethod
    def _city(cls, value: str) -> str:
        return normalize_city(value)

    @field_validator("nearest_monitoring_station_id")
    @classmethod
    def _station(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class GroundCreate(GroundBase):
    ground_id: str | None = Field(default=None, min_length=2, max_length=64)

    @field_validator("ground_id")
    @classmethod
    def _ground_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().lower()
        if not GROUND_ID_PATTERN.match(cleaned):
            raise ValueError("ground_id must use lowercase letters, digits, '-' or '_' (2 to 64 characters)")
        return cleaned


class Ground(GroundBase):
    ground_id: str
    created_at: datetime
    updated_at: datetime

    @field_validator("created_at", "updated_at")
    @classmethod
    def _aware(cls, value: datetime) -> datetime:
        from app.utils.datetime_utils import ensure_utc

        return ensure_utc(value)

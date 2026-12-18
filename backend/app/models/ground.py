"""Cricket ground registry models."""

from __future__ import annotations

import math
import re
from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

GROUND_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{1,63}$")


class GrassDensity(str, Enum):
    """Optional reported grass density or surface cover category."""

    SPARSE = "sparse"
    MODERATE = "moderate"
    DENSE = "dense"
    ARTIFICIAL = "artificial"
    BARE = "bare"


class OpenSkyExposure(str, Enum):
    """Optional reported exposure of the playing surface to the open sky."""

    OPEN = "open"
    PARTIALLY_OBSTRUCTED = "partially_obstructed"
    ENCLOSED = "enclosed"


class BuildingDensity(str, Enum):
    """Optional reported density of surrounding buildings."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class TreeCover(str, Enum):
    """Optional reported tree cover around the ground."""

    NONE = "none"
    SPARSE = "sparse"
    MODERATE = "moderate"
    DENSE = "dense"


class ShadeLevel(str, Enum):
    """Optional reported shade over the playing surface."""

    NONE = "none"
    PARTIAL = "partial"
    SIGNIFICANT = "significant"
    HEAVY = "heavy"


class WindExposure(str, Enum):
    """Optional reported wind exposure or shelter category."""

    SHELTERED = "sheltered"
    PARTIALLY_SHELTERED = "partially_sheltered"
    EXPOSED = "exposed"


class IrrigationStatus(str, Enum):
    """Optional reported irrigation status. This is not a moisture measurement."""

    IRRIGATED = "irrigated"
    PARTIALLY_IRRIGATED = "partially_irrigated"
    NOT_IRRIGATED = "not_irrigated"


class SoilDrainage(str, Enum):
    """Optional reported soil drainage category."""

    POOR = "poor"
    MODERATE = "moderate"
    GOOD = "good"
    EXCESSIVE = "excessive"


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

    # Optional ground characteristics. None means not reported; they are never inferred.
    grass_type: str | None = Field(default=None, max_length=80)
    grass_density: GrassDensity | None = None
    ground_elevation_m: float | None = Field(default=None, ge=-500.0, le=9000.0)
    open_sky_exposure: OpenSkyExposure | None = None
    building_density: BuildingDensity | None = None
    tree_cover: TreeCover | None = None
    shade_level: ShadeLevel | None = None
    wind_exposure: WindExposure | None = None
    irrigation_status: IrrigationStatus | None = None
    last_irrigated_at: datetime | None = None
    soil_type: str | None = Field(default=None, max_length=80)
    soil_drainage: SoilDrainage | None = None
    surface_type: str | None = Field(default=None, max_length=80)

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

    @field_validator("grass_type", "soil_type", "surface_type", mode="before")
    @classmethod
    def _optional_text(cls, value):
        if value is None:
            return None
        if isinstance(value, str):
            cleaned = value.strip()
            return cleaned or None
        return value

    @field_validator(
        "grass_density",
        "open_sky_exposure",
        "building_density",
        "tree_cover",
        "shade_level",
        "wind_exposure",
        "irrigation_status",
        "soil_drainage",
        mode="before",
    )
    @classmethod
    def _optional_enum_text(cls, value):
        if value is None:
            return None
        if isinstance(value, str):
            cleaned = value.strip().lower()
            return cleaned or None
        return value

    @field_validator("ground_elevation_m", mode="before")
    @classmethod
    def _elevation(cls, value):
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("ground_elevation_m must be a finite number")
        numeric = float(value)
        if not math.isfinite(numeric):
            raise ValueError("ground_elevation_m must be a finite number")
        return numeric

    @field_validator("last_irrigated_at")
    @classmethod
    def _irrigated_utc(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        from app.utils.datetime_utils import ensure_utc

        return ensure_utc(value)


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

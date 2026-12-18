"""Discovered facility records and verification lifecycle."""

from __future__ import annotations

import re
from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.utils.datetime_utils import ensure_utc

DISCOVERY_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{2,127}$")


class VerificationStatus(str, Enum):
    DISCOVERED = "discovered"
    PENDING_VERIFICATION = "pending_verification"
    VERIFIED = "verified"
    REGISTERED = "registered"
    REJECTED = "rejected"
    NEEDS_INFORMATION = "needs_information"


class DiscoveredGround(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    discovery_id: str = Field(min_length=3, max_length=128, pattern=DISCOVERY_ID_PATTERN.pattern)
    source_provider: str = "overpass_osm"
    osm_type: str | None = None
    osm_id: str | None = None
    name: str | None = None
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    classification: str = "unverified"
    osm_tags: dict[str, Any] | None = None
    discovered_at: datetime
    verification_status: VerificationStatus = VerificationStatus.DISCOVERED
    verification_notes: str | None = None
    verified_by: str | None = None
    verified_at: datetime | None = None
    registered_ground_id: str | None = None
    possible_duplicates: list[str] = Field(default_factory=list)
    version: int = 1

    @property
    def is_verified(self) -> bool:
        return self.verification_status == VerificationStatus.VERIFIED
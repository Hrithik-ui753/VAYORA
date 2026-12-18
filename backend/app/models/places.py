"""External cricket-facility discovery models.

Discovered places are deliberately distinct from registered VAYORA grounds.
They are provider observations, never fabricated ground records, and they are
not valid inputs to air-quality, comparison, or practice-window endpoints.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

PlaceClassification = Literal[
    "confirmed_cricket", "likely_cricket", "general_sports", "unverified"
]
FacilityKind = Literal[
    "cricket_ground",
    "cricket_stadium",
    "cricket_academy",
    "cricket_practice_nets",
    "cricket_training_facility",
    "sports_complex",
    "athletic_field",
    "sports_club",
    "other",
]
RegistrationStatus = Literal[
    "discovered_externally", "ground_details_verified", "registered_in_vayora"
]
ProviderStatus = Literal[
    "available", "no_results", "partial", "unavailable", "not_configured"
]


class ProviderMetadata(BaseModel):
    name: str
    status: ProviderStatus
    reason: str | None = None
    attribution: str
    warnings: list[str] = Field(default_factory=list)


class EnvironmentalStatus(BaseModel):
    status: Literal["not_checked", "available", "unavailable"]
    reason: str | None = None
    note: str


class DiscoveredPlace(BaseModel):
    place_id: str
    provider: str
    source_id: str
    osm_type: str | None = None
    osm_id: str | None = None
    name: str
    latitude: float
    longitude: float
    address: str | None = None
    city: str | None = None
    district: str | None = None
    classification: PlaceClassification
    kind: FacilityKind
    classification_reasons: list[str] = Field(default_factory=list)
    types: list[str] = Field(default_factory=list)
    source_url: str | None = None
    attribution: str
    distance_km: float | None = None
    is_registered: bool = False
    matched_ground_id: str | None = None
    registration_status: RegistrationStatus = "discovered_externally"
    verification_note: str = (
        "Provider-reported details only; not verified by VAYORA unless registered."
    )
    environmental_intelligence: EnvironmentalStatus = Field(
        default_factory=lambda: EnvironmentalStatus(
            status="not_checked",
            reason=None,
            note="Environmental data has not been checked for this discovered facility.",
        )
    )
    also_reported_by: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class NearbyPlacesResult(BaseModel):
    latitude: float
    longitude: float
    radius_km: float
    count: int
    provider: ProviderMetadata
    search_terms: list[str] = Field(default_factory=list)
    places: list[DiscoveredPlace] = Field(default_factory=list)
    coverage_note: str
    notes: list[str] = Field(default_factory=list)


class EnvironmentStation(BaseModel):
    station_id: str | None = None
    station_name: str
    # None when the station distance could not be computed; never default to 0.
    distance_km: float | None = None
    city: str | None = None


class EnvironmentObserved(BaseModel):
    available: bool
    record: dict[str, Any] | None = None
    warnings: list[str] = Field(default_factory=list)
    note: str


class EnvironmentForecast(BaseModel):
    available: bool
    slot_count: int = 0
    is_mock: bool = False
    source: str | None = None
    fetched_at: str | None = None
    warnings: list[str] = Field(default_factory=list)


class DiscoveredEnvironment(BaseModel):
    latitude: float
    longitude: float
    status: Literal["available", "unavailable"]
    reason: str | None = None
    station: EnvironmentStation | None = None
    observed: EnvironmentObserved | None = None
    forecast: EnvironmentForecast | None = None
    note: str
    limitations: list[str] = Field(default_factory=list)


class DiscoveryReportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str = Field(min_length=1, max_length=64)
    place_id: str = Field(min_length=1, max_length=256)
    report_type: Literal["incorrect_classification", "missing_ground", "other"]
    details: str = Field(default="", max_length=5000)

    @field_validator("provider", "place_id")
    @classmethod
    def _trim(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("must not be blank")
        return cleaned


class DiscoveryReportReceipt(BaseModel):
    accepted: bool
    report_type: str
    note: str
    stored: bool = False

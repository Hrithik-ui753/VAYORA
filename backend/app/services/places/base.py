"""Provider-neutral contract for external cricket-facility search."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from app.models.places import ProviderStatus
from app.utils.geo_types import Coordinates


@dataclass(frozen=True)
class PlaceCandidate:
    """One raw external place result, before classification or deduplication."""

    source_id: str
    provider: str
    name: str
    latitude: float
    longitude: float
    osm_type: str | None = None
    osm_id: str | None = None
    address: str | None = None
    city: str | None = None
    district: str | None = None
    types: tuple[str, ...] = ()
    source_url: str | None = None
    attribution: str = ""
    description: str | None = None
    business_status: str | None = None


@dataclass
class PlacesSearchResult:
    candidates: list[PlaceCandidate] = field(default_factory=list)
    status: ProviderStatus = "available"
    reason: str | None = None
    warnings: list[str] = field(default_factory=list)
    search_terms: list[str] = field(default_factory=list)
    attribution: str = ""


class PlacesProvider(Protocol):
    name: str
    attribution: str

    def search(
        self,
        center: Coordinates,
        radius_km: float,
        *,
        query: str | None = None,
    ) -> PlacesSearchResult: ...

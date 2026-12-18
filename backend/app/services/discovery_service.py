"""External cricket-facility discovery, classification, and provenance.

Discovered places are never written to the registered-ground repository. They
are provider observations with their own ids, classifications, and limitations.
Environmental intelligence for a discovered place is fetched from live providers
using that place's own coordinates; it is never copied from another ground.
"""

from __future__ import annotations

import copy
import hashlib
import re
import threading
import time
from difflib import SequenceMatcher
from datetime import datetime
from typing import Any, Callable

from app.config import Settings
from app.errors import BadRequestError
from app.models.ground import Ground
from app.models.discovery import DiscoveredGround, VerificationStatus
from app.models.places import (
    DiscoveredEnvironment,
    DiscoveredPlace,
    DiscoveryReportReceipt,
    DiscoveryReportRequest,
    EnvironmentForecast,
    EnvironmentObserved,
    EnvironmentStation,
    EnvironmentalStatus,
    NearbyPlacesResult,
    ProviderMetadata,
)
from app.repositories.base import Repository
from app.services.places.base import PlaceCandidate, PlacesProvider, PlacesSearchResult
from app.utils.datetime_utils import haversine_km, to_iso, utc_now
from app.utils.geo_types import Coordinates
from app.utils.logging import get_logger

logger = get_logger(__name__)

SEARCH_RADII_KM = (5.0, 10.0, 25.0, 50.0)
MAX_NAME_DISTANCE_KM = 0.15
MAX_REGISTERED_MATCH_DISTANCE_KM = 0.25

COVERAGE_NOTE = (
    "External provider coverage is inherently incomplete. Zero results do not prove that "
    "there are no cricket facilities nearby, and a mapped sports facility is not a verified "
    "cricket ground."
)
CLASSIFICATION_NOTE = (
    "Classification uses provider-reported names, types and descriptions only. It is not a "
    "field inspection, and generic sports facilities are never labelled confirmed cricket grounds."
)
REGISTRATION_NOTE = (
    "Discovered facilities are not automatically registered in VAYORA. Only registered grounds "
    "receive comparative scores, practice windows, and stored air-quality intelligence."
)

_GENERIC_SPORT_KINDS: tuple[tuple[str, str], ...] = (
    ("sports complex", "sports_complex"),
    ("sports centre", "sports_complex"),
    ("sports center", "sports_complex"),
    ("athletic field", "athletic_field"),
    ("athletic track", "athletic_field"),
    ("sports club", "sports_club"),
    ("football", "other"),
    ("playground", "other"),
    ("park", "other"),
    ("stadium", "other"),
)
_GENERIC_FACILITY_TAGS = (
    "leisure=pitch",
    "leisure=stadium",
    "leisure=sports_centre",
    "amenity=sports_centre",
    "leisure=sports_club",
    "club=sport",
    "leisure=track",
    "leisure=playground",
    "leisure=park",
)


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _tag_values(types: tuple[str, ...], key: str) -> list[str]:
    values: list[str] = []
    prefix = f"{key}="
    for item in types:
        if item.startswith(prefix):
            values.append(item[len(prefix):].strip())
    return values


def _cricket_sport_values(types: tuple[str, ...]) -> list[str]:
    values: list[str] = []
    for raw in _tag_values(types, "sport"):
        for token in re.split(r"[;,/|\s]+", raw.lower()):
            cleaned = token.strip()
            if cleaned == "cricket":
                values.append(cleaned)
                continue
            # OSM values such as "cricket;football" are already split above.
            if "cricket" in cleaned:
                values.append(cleaned)
    return values


def _kind_for_cricket(name: str, tags: tuple[str, ...]) -> str:
    combined = name
    if "net" in combined or "practice" in combined:
        return "cricket_practice_nets"
    if "academy" in combined:
        return "cricket_academy"
    if "training" in combined:
        return "cricket_training_facility"
    if "stadium" in combined or any(t.lower() == "leisure=stadium" for t in tags):
        return "cricket_stadium"
    if "sports club" in combined or any(
        t.lower() in {"leisure=sports_club", "club=sport"} for t in tags
    ):
        return "sports_club"
    if any(word in combined for word in ("ground", "field", "pitch", "oval")):
        return "cricket_ground"
    return "cricket_ground"


def _kind_for_general(name: str, tags: tuple[str, ...]) -> str:
    lower_tags = {t.lower() for t in tags}
    for phrase, kind in _GENERIC_SPORT_KINDS:
        if phrase in name:
            return kind
    if lower_tags & {"leisure=sports_centre", "amenity=sports_centre"}:
        return "sports_complex"
    if lower_tags & {"leisure=sports_club", "club=sport"}:
        return "sports_club"
    if lower_tags & {"leisure=track"} or "athletic" in name:
        return "athletic_field"
    return "other"


class DiscoveryService:
    """Orchestrates external place search without mutating registered grounds."""

    def __init__(
        self,
        repository: Repository,
        settings: Settings,
        places_provider: PlacesProvider | None,
        *,
        forecast_provider: Any | None = None,
        observed_provider: Any | None = None,
        now_fn: Callable[[], datetime] = utc_now,
        time_fn: Callable[[], float] | None = None,
    ) -> None:
        self.repository = repository
        self.settings = settings
        self.places_provider = places_provider
        self.forecast_provider = forecast_provider
        self.observed_provider = observed_provider
        self.now_fn = now_fn
        self.time_fn = time_fn if time_fn is not None else (lambda: time.monotonic())
        self._cache: dict[tuple[Any, ...], tuple[float, dict[str, Any]]] = {}
        self._cache_lock = threading.Lock()
        self._reports: list[dict[str, Any]] = []
        self._lock = threading.Lock()
        self._inflight: dict[tuple[Any, ...], dict[str, Any]] = {}
        self._inflight_lock = threading.Lock()

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _validate_request(latitude: float, longitude: float, radius_km: float) -> None:
        if not (
            isinstance(latitude, (int, float))
            and isinstance(longitude, (int, float))
            and -90.0 <= latitude <= 90.0
            and -180.0 <= longitude <= 180.0
        ):
            raise BadRequestError(
                "latitude and longitude must be finite values within valid ranges.",
                code="INVALID_COORDINATES",
            )
        if not isinstance(radius_km, (int, float)) or radius_km not in SEARCH_RADII_KM:
            raise BadRequestError(
                "radius_km must be one of 5, 10, 25, or 50 (maximum 50 km).",
                code="INVALID_RADIUS",
            )

    @staticmethod
    def _classify(candidate: PlaceCandidate) -> tuple[str, str, list[str]]:
        name = _norm(candidate.name)
        description = _norm(candidate.description or "")
        combined_text = f"{name} {description}"
        tags = tuple(candidate.types)
        lower_tags = {value.lower() for value in tags}
        reasons: list[str] = []

        cricket_sports = _cricket_sport_values(tags)
        cricket_tag_values = [
            value for value in _tag_values(tags, "cricket")
            if value.lower() not in {"no", "false", "0"}
        ]
        if cricket_sports:
            reasons.append("OpenStreetMap sport tag explicitly includes cricket")
            return "confirmed_cricket", _kind_for_cricket(combined_text, tags), reasons
        if cricket_tag_values:
            reasons.append("OpenStreetMap has an explicit cricket tag")
            return "confirmed_cricket", _kind_for_cricket(combined_text, tags), reasons
        if "cricket" in combined_text:
            facility_hint = lower_tags & set(_GENERIC_FACILITY_TAGS)
            if facility_hint:
                reasons.append(
                    "name or description mentions cricket with a mapped sports facility tag, "
                    "but no explicit cricket sport tag"
                )
                return "likely_cricket", _kind_for_cricket(combined_text, tags), reasons
            reasons.append(
                "name or description mentions cricket without a mapped sports facility tag"
            )
            return "likely_cricket", _kind_for_cricket(combined_text, tags), reasons
        for phrase, kind in _GENERIC_SPORT_KINDS:
            if phrase in combined_text:
                reasons.append(f"OpenStreetMap tags contain generic sports term '{phrase}'")
                return "general_sports", kind, reasons
        if lower_tags & set(_GENERIC_FACILITY_TAGS):
            reasons.append(
                "OpenStreetMap maps a generic sports facility without cricket evidence"
            )
            return "general_sports", _kind_for_general(combined_text, tags), reasons
        reasons.append("OpenStreetMap tags contain no clear cricket or sports facility signal")
        return "unverified", "other", reasons

    @staticmethod
    def _dedupe(candidates: list[PlaceCandidate]) -> list[PlaceCandidate]:
        # Deduplicate strictly by stable OSM identifier (provider + type/id).
        # Distinct grounds are never merged only because their names are similar.
        ordered = sorted(candidates, key=lambda item: (item.provider, item.source_id))
        kept: list[PlaceCandidate] = []
        seen: set[tuple[str, str]] = set()
        for candidate in ordered:
            key = (candidate.provider, candidate.source_id)
            if key in seen:
                continue
            seen.add(key)
            kept.append(candidate)
        return kept

    def _match_registered(self, candidate: PlaceCandidate) -> tuple[bool, str | None]:
        candidate_name = _norm(candidate.name)
        best: tuple[float, str] | None = None
        for ground in self.repository.list_grounds():
            if not (-90.0 <= ground.latitude <= 90.0 and -180.0 <= ground.longitude <= 180.0):
                continue
            distance = haversine_km(
                candidate.latitude, candidate.longitude, ground.latitude, ground.longitude
            )
            if distance > MAX_REGISTERED_MATCH_DISTANCE_KM:
                continue
            similarity = SequenceMatcher(None, candidate_name, _norm(ground.ground_name)).ratio()
            if similarity < 0.72 and candidate_name not in _norm(ground.ground_name):
                continue
            if best is None or distance < best[0]:
                best = (distance, ground.ground_id)
        return (True, best[1]) if best else (False, None)

    def _as_place(
        self,
        candidate: PlaceCandidate,
        *,
        center: tuple[float, float],
    ) -> DiscoveredPlace:
        classification, kind, reasons = self._classify(candidate)
        distance = haversine_km(
            center[0], center[1], candidate.latitude, candidate.longitude
        )
        source_type = candidate.osm_type or candidate.source_id.split("/", 1)[0] or None
        source_number = candidate.osm_id or (
            candidate.source_id.split("/", 1)[1]
            if "/" in candidate.source_id
            else None
        )
        registered, matched_id = self._match_registered(candidate)
        # Provider results are never presented as VAYORA-verified grounds. Only an
        # actual registered-ground match moves a place out of external discovery.
        status = "registered_in_vayora" if registered else "discovered_externally"
        limitations = [
            COVERAGE_NOTE,
            CLASSIFICATION_NOTE,
            "Provider coordinates and names may be stale; do not use for navigation without verification.",
        ]
        if not registered:
            limitations.append(REGISTRATION_NOTE)
        return DiscoveredPlace(
            place_id=f"{candidate.provider}:{candidate.source_id}",
            provider=candidate.provider,
            source_id=candidate.source_id,
            osm_type=source_type if source_type in {"node", "way", "relation"} else None,
            osm_id=source_number,
            name=candidate.name,
            latitude=candidate.latitude,
            longitude=candidate.longitude,
            address=candidate.address,
            city=candidate.city,
            district=candidate.district,
            classification=classification,  # type: ignore[arg-type]
            kind=kind,  # type: ignore[arg-type]
            classification_reasons=reasons,
            types=list(candidate.types),
            source_url=candidate.source_url,
            attribution=candidate.attribution,
            distance_km=round(distance, 3),
            is_registered=registered,
            matched_ground_id=matched_id,
            registration_status=status,  # type: ignore[arg-type]
            environmental_intelligence=EnvironmentalStatus(
                status="not_checked",
                reason=None,
                note=(
                    "Environmental intelligence is available only for registered grounds. "
                    "Use the environment endpoint with this facility's own coordinates."
                ),
            ),
            also_reported_by=[],
            limitations=limitations,
        )

    def _persist_discovered(self, candidates: list[PlaceCandidate]) -> None:
        """Persist genuine OSM discoveries without overwriting verification state."""
        try:
            existing = self.repository.list_discovered_grounds(limit=10000)
        except Exception:  # noqa: BLE001 - persistence must not break discovery
            existing = []
        existing_records = list(existing)
        batch_records: list[DiscoveredGround] = []
        all_records = existing_records + batch_records

        for candidate in candidates:
            osm_type = candidate.osm_type
            if not osm_type and "/" in candidate.source_id:
                osm_type = candidate.source_id.split("/", 1)[0]
            osm_id = candidate.osm_id
            if not osm_id and "/" in candidate.source_id:
                osm_id = candidate.source_id.split("/", 1)[1]
            if not osm_type or not osm_id:
                continue
            safe_osm_id = re.sub(r"[^A-Za-z0-9_-]+", "-", str(osm_id)).strip("-")
            discovery_id = f"osm-{osm_type}-{safe_osm_id}".lower()
            classification, _kind, _reasons = self._classify(candidate)
            tags = {"types": list(candidate.types), "attribution": candidate.attribution}

            # Possible duplicates: proximity or similar names among existing + batch.
            duplicate_ids: list[str] = []
            for other in list(existing_records) + list(batch_records):
                if other.discovery_id == discovery_id:
                    continue
                try:
                    distance = haversine_km(candidate.latitude, candidate.longitude, other.latitude, other.longitude)
                except Exception:  # noqa: BLE001
                    distance = 999.0
                name_similarity = 0.0
                if candidate.name and other.name:
                    name_similarity = SequenceMatcher(None, _norm(candidate.name), _norm(other.name)).ratio()
                if distance <= 0.25 or (distance <= 1.0 and name_similarity >= 0.8):
                    duplicate_ids.append(other.discovery_id)
            duplicate_ids = sorted(set(duplicate_ids))

            current = next((r for r in existing_records if r.discovery_id == discovery_id), None)
            if current is None:
                record = DiscoveredGround(
                    discovery_id=discovery_id,
                    source_provider=candidate.provider or "overpass_osm",
                    osm_type=osm_type,
                    osm_id=osm_id,
                    name=candidate.name,
                    latitude=candidate.latitude,
                    longitude=candidate.longitude,
                    classification=classification,
                    osm_tags=tags,
                    discovered_at=self.now_fn(),
                    possible_duplicates=duplicate_ids,
                )
                try:
                    ok = self.repository.put_discovered_ground(record, overwrite=False)
                except Exception:  # noqa: BLE001
                    ok = False
                    logger.warning("discovery_persist_failed", extra={"event": "discovery_persist_failed"})
                if not ok:
                    # Concurrent insert: fetch the stored record instead of appending a stale copy.
                    stored = self.repository.get_discovered_ground(discovery_id)
                    if stored is not None:
                        record = stored
                existing_records.append(record)
                batch_records.append(record)
            else:
                merged_duplicates = sorted(set(current.possible_duplicates + duplicate_ids))
                updated = current.model_copy(
                    update={
                        "name": candidate.name or current.name,
                        "latitude": candidate.latitude,
                        "longitude": candidate.longitude,
                        "classification": classification,
                        "osm_tags": tags,
                        "possible_duplicates": merged_duplicates,
                        "version": current.version,
                    }
                )
                try:
                    ok = self.repository.update_discovered_ground(updated, expected_version=current.version)
                except Exception:  # noqa: BLE001
                    ok = False
                    logger.warning("discovery_persist_failed", extra={"event": "discovery_persist_failed"})
                if ok:
                    updated = updated.model_copy(update={"version": current.version + 1})
                else:
                    stored = self.repository.get_discovered_ground(discovery_id)
                    if stored is not None:
                        updated = stored
                # update in-memory references
                for idx, rec in enumerate(existing_records):
                    if rec.discovery_id == discovery_id:
                        existing_records[idx] = updated
                batch_records.append(updated)

        # Make possible-duplicate warnings bidirectional within this batch.
        for i, left in enumerate(batch_records):
            for right in batch_records[i + 1:]:
                try:
                    distance = haversine_km(left.latitude, left.longitude, right.latitude, right.longitude)
                except Exception:  # noqa: BLE001
                    distance = 999.0
                name_similarity = 0.0
                if left.name and right.name:
                    name_similarity = SequenceMatcher(None, _norm(left.name), _norm(right.name)).ratio()
                if not (distance <= 0.25 or (distance <= 1.0 and name_similarity >= 0.8)):
                    continue
                if right.discovery_id not in left.possible_duplicates:
                    left.possible_duplicates = sorted(set(left.possible_duplicates + [right.discovery_id]))
                if left.discovery_id not in right.possible_duplicates:
                    right.possible_duplicates = sorted(set(right.possible_duplicates + [left.discovery_id]))
                # Re-read current versions to avoid stale-version writes.
                left_current = self.repository.get_discovered_ground(left.discovery_id)
                right_current = self.repository.get_discovered_ground(right.discovery_id)
                if left_current is not None:
                    left.version = left_current.version
                if right_current is not None:
                    right.version = right_current.version
                try:
                    if self.repository.update_discovered_ground(left, expected_version=left.version):
                        left.version = left.version + 1
                except Exception:  # noqa: BLE001
                    pass
                try:
                    if self.repository.update_discovered_ground(right, expected_version=right.version):
                        right.version = right.version + 1
                except Exception:  # noqa: BLE001
                    pass

    # ------------------------------------------------------------------ public
    def nearby_places(
        self,
        latitude: float,
        longitude: float,
        radius_km: float = 10.0,
        *,
        query: str | None = None,
    ) -> NearbyPlacesResult:
        self._validate_request(latitude, longitude, radius_km)
        clean_query = (query or "").strip()[:120] or None
        provider = self.places_provider
        provider_name = getattr(provider, "name", "none")
        attribution = getattr(provider, "attribution", "No external provider is configured.")

        cache_key = (
            provider_name,
            round(latitude, 3),
            round(longitude, 3),
            radius_km,
            clean_query or "",
        )
        # Cache reads are guarded so concurrent requests cannot observe a partially
        # replaced entry. Expired entries are removed eagerly to avoid stale reuse.
        with self._cache_lock:
            cached = self._cache.get(cache_key)
            if cached is not None:
                if cached[0] > self.time_fn():
                    return NearbyPlacesResult.model_validate(copy.deepcopy(cached[1]))
                self._cache.pop(cache_key, None)

        with self._inflight_lock:
            entry = self._inflight.get(cache_key)
            if entry is None:
                entry = {
                    "event": threading.Event(),
                    "result": None,
                    "error": None,
                    "done": False,
                }
                self._inflight[cache_key] = entry
                is_owner = True
            else:
                is_owner = False

        if not is_owner:
            entry["event"].wait()
            if entry["error"] is not None:
                raise entry["error"]
            if entry["result"] is None:
                raise RuntimeError("Discovery request did not produce a result.")
            return NearbyPlacesResult.model_validate(copy.deepcopy(entry["result"]))

        try:
            search_result: PlacesSearchResult
            if provider is None:
                search_result = PlacesSearchResult(
                    status="not_configured",
                    reason="No external places provider is configured. No local or synthetic grounds were substituted.",
                    attribution=attribution,
                )
            else:
                search_result = provider.search(
                    Coordinates(latitude=latitude, longitude=longitude),
                    radius_km,
                    query=clean_query,
                )

            places: list[DiscoveredPlace] = []
            if search_result.candidates:
                deduped = self._dedupe(search_result.candidates)
                try:
                    self._persist_discovered(deduped)
                except Exception as exc:  # noqa: BLE001 - never break discovery response
                    logger.warning(
                        "discovery_persistence_failed",
                        extra={"event": "discovery_persistence_failed", "reason": type(exc).__name__},
                    )
                places = [self._as_place(item, center=(latitude, longitude)) for item in deduped]
                if clean_query:
                    needle = _norm(clean_query)
                    places = [
                        place
                        for place in places
                        if needle in _norm(place.name) or needle in _norm(place.address or "")
                    ]
                places = [
                    place
                    for place in places
                    if place.distance_km is None or place.distance_km <= radius_km
                ]
                places.sort(
                    key=lambda place: (
                        place.distance_km if place.distance_km is not None else 1e9,
                        place.name,
                    )
                )
                places = places[: self.settings.places_max_results]

            status = search_result.status
            if status == "available" and not places:
                status = "no_results"
            if search_result.warnings and status in ("available", "no_results"):
                status = "partial"
            reason = search_result.reason
            result = NearbyPlacesResult(
                latitude=latitude,
                longitude=longitude,
                radius_km=radius_km,
                count=len(places),
                provider=ProviderMetadata(
                    name=provider_name,
                    status=status,  # type: ignore[arg-type]
                    reason=reason,
                    attribution=search_result.attribution or attribution,
                    warnings=search_result.warnings,
                ),
                search_terms=search_result.search_terms,
                places=places,
                coverage_note=COVERAGE_NOTE,
                notes=[
                    COVERAGE_NOTE,
                    CLASSIFICATION_NOTE,
                    REGISTRATION_NOTE,
                    "Nearby discovery does not claim that all cricket facilities in the area were found.",
                ],
            )
            payload = result.model_dump(mode="json")
            if self.settings.places_cache_ttl_seconds > 0 and status in {
                "available",
                "partial",
                "no_results",
            }:
                with self._cache_lock:
                    self._cache[cache_key] = (
                        self.time_fn() + self.settings.places_cache_ttl_seconds,
                        copy.deepcopy(payload),
                    )
        except Exception as exc:  # noqa: BLE001 - propagate to concurrent waiters
            with self._inflight_lock:
                if entry["error"] is None:
                    entry["error"] = exc
                entry["event"].set()
            raise
        else:
            with self._inflight_lock:
                entry["result"] = copy.deepcopy(payload)
                entry["done"] = True
                entry["event"].set()
            return result
        finally:
            with self._inflight_lock:
                if not entry.get("done") and entry.get("error") is None:
                    entry["error"] = RuntimeError("Discovery request did not produce a result.")
                entry["event"].set()
                self._inflight.pop(cache_key, None)

    def _transient_ground(self, latitude: float, longitude: float, city: str | None) -> Ground:
        digest = hashlib.sha256(f"{latitude:.6f},{longitude:.6f}".encode("utf-8")).hexdigest()[:10]
        return Ground(
            ground_id=f"disc-{digest}",
            ground_name="External discovery coordinate",
            city=(city or "Unspecified")[:80],
            latitude=latitude,
            longitude=longitude,
            address="External provider coordinate; not a registered VAYORA ground",
            nearest_monitoring_station_id=None,
            created_at=self.now_fn(),
            updated_at=self.now_fn(),
        )

    def environment(
        self,
        latitude: float,
        longitude: float,
        *,
        name: str | None = None,
        city: str | None = None,
    ) -> DiscoveredEnvironment:
        if not (
            isinstance(latitude, (int, float))
            and isinstance(longitude, (int, float))
            and -90.0 <= latitude <= 90.0
            and -180.0 <= longitude <= 180.0
        ):
            raise BadRequestError(
                "latitude and longitude must be finite values within valid ranges.",
                code="INVALID_COORDINATES",
            )
        transient = self._transient_ground(latitude, longitude, city or name)
        limitations = [
            "Forecast values are regional provider-grid model output, not ground-level measurements.",
            "Observed AQI, when present, comes from the nearest official station with published coordinates.",
            "No value is copied from another registered ground.",
        ]
        reasons: list[str] = []
        station: EnvironmentStation | None = None
        # Always return explicit sections; unavailable never means absent/unknown.
        observed = EnvironmentObserved(
            available=False,
            record=None,
            warnings=[],
            note="No observed CPCB reading was retrieved for this coordinate.",
        )
        forecast = EnvironmentForecast(available=False)

        if self.observed_provider is not None:
            try:
                records = self.observed_provider.fetch_observed(transient)
            except Exception as exc:  # noqa: BLE001 - provider failure must be explicit
                reasons.append(f"Observed AQI unavailable: {type(exc).__name__}.")
                observed = EnvironmentObserved(
                    available=False,
                    record=None,
                    warnings=[],
                    note="No observed CPCB reading could be retrieved for this coordinate.",
                )
            else:
                if records:
                    nearest = min(
                        records,
                        key=lambda item: item.station_distance_km
                        if item.station_distance_km is not None
                        else 1e9,
                    )
                    station = EnvironmentStation(
                        station_id=nearest.station_id,
                        station_name=nearest.station_name,
                        distance_km=nearest.station_distance_km,
                        city=nearest.city,
                    )
                    observed = EnvironmentObserved(
                        available=True,
                        record=nearest.model_dump(mode="json"),
                        warnings=list(nearest.warnings),
                        note="Nearest official station by published coordinates; separate from modelled forecast.",
                    )
                else:
                    observed = EnvironmentObserved(
                        available=False,
                        record=None,
                        warnings=[],
                        note="No CPCB station row was available for this city/coordinate.",
                    )
        else:
            reasons.append("Observed AQI provider is not configured.")

        if self.forecast_provider is not None:
            try:
                series = self.forecast_provider.fetch_forecast(transient)
            except Exception as exc:  # noqa: BLE001 - provider failure must be explicit
                reasons.append(f"Regional forecast unavailable: {type(exc).__name__}.")
                forecast = EnvironmentForecast(
                    available=False,
                    warnings=[],
                )
            else:
                forecast = EnvironmentForecast(
                    available=bool(series.slots),
                    slot_count=len(series.slots),
                    is_mock=series.is_mock,
                    source=series.source,
                    fetched_at=to_iso(series.fetched_at) if series.slots else None,
                    warnings=list(series.warnings),
                )
                if not series.slots:
                    reasons.append("Regional forecast returned no usable slots.")
        else:
            reasons.append("Regional forecast provider is not configured.")

        available = bool((observed and observed.available) or (forecast and forecast.available))
        status = "available" if available else "unavailable"
        if available and reasons:
            limitations.append("; ".join(reasons))
        note = (
            "Environmental intelligence was fetched for this exact coordinate from live providers."
            if available
            else "Environmental intelligence is unavailable; no value was invented or copied."
        )
        return DiscoveredEnvironment(
            latitude=latitude,
            longitude=longitude,
            status=status,  # type: ignore[arg-type]
            reason="; ".join(reasons) if reasons else None,
            station=station,
            observed=observed,
            forecast=forecast,
            note=note,
            limitations=limitations,
        )

    def report_issue(self, payload: DiscoveryReportRequest) -> DiscoveryReportReceipt:
        record = payload.model_dump(mode="json")
        record["reported_at"] = to_iso(self.now_fn())
        with self._lock:
            self._reports.append(record)
        logger.info(
            "discovery_issue_reported",
            extra={
                "event": "discovery_issue_reported",
                "provider": payload.provider,
                "place_id": payload.place_id,
                "report_type": payload.report_type,
            },
        )
        return DiscoveryReportReceipt(
            accepted=True,
            report_type=payload.report_type,
            note=(
                "Report accepted. It is recorded in this process and in structured logs, not in the "
                "registered-ground registry."
            ),
            stored=True,
        )

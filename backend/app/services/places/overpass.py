"""OpenStreetMap Overpass adapter for live cricket-facility discovery.

Primary endpoint: https://overpass-api.de/api/interpreter (configurable).
A configurable fallback endpoint is tried when the primary fails.

Search is strictly bounded to the selected radius (maximum 50 km). The query
looks only for cricket evidence in OpenStreetMap tags, never generic parks or
unrelated pitches. No Google Places API, scraping or Nominatim search is used.
"""

from __future__ import annotations

import threading
import time
from typing import Any

from app.config import Settings
from app.services.http_client import (
    JsonHttpClient,
    ProviderError,
    is_failover_eligible,
)
from app.services.places.base import PlaceCandidate, PlacesSearchResult
from app.utils.geo_types import Coordinates
from app.utils.logging import get_logger

logger = get_logger(__name__)

PROVIDER_NAME = "overpass_osm"
PROVIDER_LABEL = "overpass"
ATTRIBUTION = (
    "© OpenStreetMap contributors. Map data is available under the Open Database "
    "License (ODbL); coverage is community-maintained and incomplete."
)
MAX_RADIUS_KM = 50.0

# Failover policy for the configured Overpass endpoints. The primary and any
# configured fallback are Overpass API instances serving the same OpenStreetMap
# data; they are not independent providers and must not be rotated to bypass
# rate limits. Failover is therefore restricted to plausibly transient or
# endpoint-specific failures.
FAILOVER_POLICY = {
    "transient_transport_timeout_or_network": {
        "retry": True,
        "failover": True,
    },
    "http_429_rate_limited": {
        "retry": True,
        "respect_retry_after": True,
        "failover": "conditional_on_alternate_suitability",
    },
    "http_502_503_504_and_other_5xx": {
        "retry": True,
        "failover": True,
    },
    "http_400_permanent_request": {
        "retry": False,
        "failover": False,
    },
    "invalid_query_or_coordinates": {
        "retry": False,
        "failover": False,
    },
    "missing_configuration": {
        "retry": False,
        "failover": False,
    },
    "valid_empty_response": {
        "retry": False,
        "failover": False,
    },
    "malformed_provider_response": {
        "retry": False,
        "failover": False,
        "note": "Classified as provider unavailable; automatic failover is not attempted.",
    },
    "unexpected_programming_exception": {
        "retry": False,
        "failover": False,
        "surface_as": "internal_error",
    },
}
_TAG_SIGNAL_KEYS = (
    "sport",
    "leisure",
    "amenity",
    "club",
    "cricket",
    "description",
    "surface",
)


class OverpassPlacesProvider:
    name = PROVIDER_NAME
    attribution = ATTRIBUTION

    def __init__(
        self,
        settings: Settings,
        *,
        http_client: JsonHttpClient | None = None,
    ) -> None:
        self.settings = settings
        self.http_client = http_client or JsonHttpClient(
            timeout_seconds=settings.overpass_timeout_seconds,
            max_attempts=settings.http_max_attempts,
            backoff_base_seconds=settings.http_backoff_base_seconds,
            backoff_max_seconds=settings.http_backoff_max_seconds,
            backoff_jitter_seconds=settings.http_backoff_jitter_seconds,
        )
        self._failure_count = 0
        self._cooldown_until = 0.0
        self._state_lock = threading.Lock()

    @staticmethod
    def _text(value: Any) -> str | None:
        if not isinstance(value, str):
            return None
        cleaned = value.strip()
        return cleaned or None

    @staticmethod
    def _build_query(center: Coordinates, radius_m: int) -> str:
        around = f"around:{radius_m},{center.latitude:.6f},{center.longitude:.6f}"
        return (
            "[out:json][timeout:90];\n"
            "(\n"
            f'  nwr({around})["sport"~"cricket",i];\n'
            f'  nwr({around})["leisure"="pitch"]["sport"~"cricket",i];\n'
            f'  nwr({around})["leisure"="stadium"]["sport"~"cricket",i];\n'
            f'  nwr({around})["leisure"="sports_centre"]["sport"~"cricket",i];\n'
            f'  nwr({around})["amenity"="sports_centre"]["sport"~"cricket",i];\n'
            f'  nwr({around})["leisure"="sports_club"]["sport"~"cricket",i];\n'
            f'  nwr({around})["club"="sport"]["sport"~"cricket",i];\n'
            f'  nwr({around})["cricket"~"yes|true|1",i];\n'
            f'  nwr({around})["name"~"cricket",i]'
            '["leisure"~"pitch|stadium|sports_centre|sports_club",i];\n'
            ");\n"
            "out center tags;"
        )

    def _parse(self, payload: dict[str, Any]) -> list[PlaceCandidate]:
        if not isinstance(payload, dict):
            raise ProviderError(
                f"{PROVIDER_LABEL} returned a response that is not a JSON object.",
                provider=PROVIDER_LABEL,
                category="invalid_response",
                retryable=False,
            )
        if "elements" not in payload:
            raise ProviderError(
                f"{PROVIDER_LABEL} response is missing required field 'elements'.",
                provider=PROVIDER_LABEL,
                category="invalid_response",
                retryable=False,
            )
        elements = payload.get("elements")
        if not isinstance(elements, list):
            raise ProviderError(
                f"{PROVIDER_LABEL} response field 'elements' is not a list.",
                provider=PROVIDER_LABEL,
                category="invalid_response",
                retryable=False,
            )
        candidates: list[PlaceCandidate] = []
        for element in elements:
            if not isinstance(element, dict):
                continue
            tags = element.get("tags")
            if not isinstance(tags, dict):
                continue
            name = self._text(tags.get("name")) or self._text(tags.get("operator"))
            if not name:
                continue
            element_type = self._text(element.get("type")) or "node"
            if element_type not in {"node", "way", "relation"}:
                continue
            element_id = element.get("id")
            if element_id is None or isinstance(element_id, bool):
                continue
            element_id_text = str(element_id).strip()
            if not element_id_text:
                continue

            latitude = element.get("lat")
            longitude = element.get("lon")
            if latitude is None or longitude is None:
                center = element.get("center")
                if isinstance(center, dict):
                    latitude = center.get("lat")
                    longitude = center.get("lon")
            try:
                lat = float(latitude)
                lon = float(longitude)
            except (TypeError, ValueError):
                continue
            if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
                continue
            if lat == 0.0 and lon == 0.0:
                # Null-island coordinates are not a usable facility location.
                continue

            street = self._text(tags.get("addr:street"))
            housenumber = self._text(tags.get("addr:housenumber"))
            address = " ".join(part for part in (housenumber, street) if part) or None
            district = (
                self._text(tags.get("addr:district"))
                or self._text(tags.get("addr:suburb"))
                or self._text(tags.get("addr:neighbourhood"))
            )
            signals: list[str] = []
            for key in _TAG_SIGNAL_KEYS:
                value = self._text(str(tags.get(key))) if tags.get(key) is not None else None
                if value:
                    signals.append(f"{key}={value}")

            candidates.append(
                PlaceCandidate(
                    source_id=f"{element_type}/{element_id_text}",
                    provider=PROVIDER_LABEL,
                    osm_type=element_type,
                    osm_id=element_id_text,
                    name=name,
                    latitude=lat,
                    longitude=lon,
                    address=address,
                    city=self._text(tags.get("addr:city")),
                    district=district,
                    types=tuple(signals),
                    source_url=f"https://www.openstreetmap.org/{element_type}/{element_id_text}",
                    attribution=self.attribution,
                    description=self._text(tags.get("description")),
                )
            )
        return candidates

    @staticmethod
    def _valid_endpoint(value: str) -> bool:
        cleaned = (value or "").strip()
        return cleaned.startswith("http://") or cleaned.startswith("https://")

    def _endpoints(self) -> list[str]:
        primary = (self.settings.overpass_base_url or "").strip()
        fallback = self.settings.overpass_fallback_url_value or ""
        endpoints: list[str] = []
        for value in (primary, fallback):
            cleaned = (value or "").strip()
            if cleaned and self._valid_endpoint(cleaned) and cleaned not in endpoints:
                endpoints.append(cleaned)
        return endpoints

    def search(
        self,
        center: Coordinates,
        radius_km: float,
        *,
        query: str | None = None,
    ) -> PlacesSearchResult:
        result = PlacesSearchResult(attribution=self.attribution)
        if self.settings.places_provider != "overpass" or not self.settings.places_credentials_configured:
            result.status = "not_configured"
            result.reason = "OpenStreetMap/Overpass discovery is not configured."
            return result
        if not (radius_km > 0 and radius_km <= MAX_RADIUS_KM):
            result.status = "unavailable"
            result.reason = "Overpass search radius must be between 1 and 50 km; no query was sent."
            return result

        endpoints = self._endpoints()
        if not endpoints:
            result.status = "not_configured"
            result.reason = "No Overpass endpoint is configured."
            return result

        with self._state_lock:
            now = time.monotonic()
            if now < self._cooldown_until:
                remaining = max(1.0, self._cooldown_until - now)
                result.status = "unavailable"
                result.reason = (
                    "OpenStreetMap Overpass is temporarily cooling down after repeated failures "
                    f"({remaining:.0f} seconds remaining); no external results were substituted."
                )
                result.warnings.append("overpass: cooldown")
                return result

        radius_m = int(round(radius_km * 1000))
        query_text = self._build_query(center, radius_m)
        result.search_terms = [
            f"overpass: sport=cricket, cricket pitch/stadium, cricket sports centre/club, "
            f"named cricket facilities (around {radius_m} m)"
        ]

        payload: dict[str, Any] | None = None
        parsed_candidates: list[PlaceCandidate] | None = None
        failure_categories: list[str] = []
        failover_blocked = False
        for index, endpoint in enumerate(endpoints):
            try:
                raw_payload = self.http_client.get_json(
                    endpoint,
                    params={"data": query_text},
                    headers={
                        "Accept": "application/json",
                        "User-Agent": "VAYORA/1.0 (cricket facility discovery)",
                    },
                    provider=PROVIDER_LABEL,
                )
                parsed = self._parse(raw_payload)
            except ProviderError as exc:
                failure_categories.append(exc.category)
                logger.warning(
                    "overpass_endpoint_failed",
                    extra={
                        "event": "overpass_endpoint_failed",
                        "endpoint_index": index,
                        "category": exc.category,
                        "failover_eligible": exc.failover_eligible,
                    },
                )
                if not exc.failover_eligible:
                    # Permanent request, configuration, or non-failover failure:
                    # do not send the same failing request to another endpoint.
                    failover_blocked = True
                    break
                continue
            payload = raw_payload
            parsed_candidates = parsed
            if index > 0:
                result.reason = (
                    "Primary Overpass endpoint failed; alternate configured endpoint succeeded."
                )
            break

        if payload is None:
            with self._state_lock:
                self._failure_count += 1
                if self._failure_count >= self.settings.overpass_failure_threshold:
                    self._cooldown_until = time.monotonic() + self.settings.overpass_cooldown_seconds
            result.status = "unavailable"
            if failover_blocked:
                result.reason = (
                    "OpenStreetMap Overpass request failed without failover "
                    + (f"({', '.join(dict.fromkeys(failure_categories))})" if failure_categories else "")
                    + "; no external results were substituted."
                )
            else:
                result.reason = (
                    "OpenStreetMap Overpass request failed"
                    + (f" ({', '.join(dict.fromkeys(failure_categories))})" if failure_categories else "")
                    + "; no external results were substituted."
                )
            result.warnings.append(
                "overpass: " + (", ".join(dict.fromkeys(failure_categories)) or "unavailable")
            )
            return result

        with self._state_lock:
            self._failure_count = 0
            self._cooldown_until = 0.0
        result.candidates = parsed_candidates if parsed_candidates is not None else self._parse(payload)
        remark = self._text(payload.get("remark"))
        if remark:
            if result.candidates:
                result.status = "partial"
                result.reason = "OpenStreetMap Overpass returned a partial result."
                result.warnings.append(f"overpass remark: {remark[:300]}")
            else:
                result.status = "unavailable"
                result.reason = "OpenStreetMap Overpass could not complete the query."
                result.warnings.append(f"overpass remark: {remark[:300]}")
            return result
        if not result.candidates:
            result.status = "no_results"
            return result
        if result.status == "available" and not result.reason:
            result.reason = None
        logger.info(
            "overpass_search_complete",
            extra={
                "event": "overpass_search_complete",
                "radius_m": radius_m,
                "candidate_count": len(result.candidates),
            },
        )
        return result

"""Forward geocoding via OpenStreetMap Nominatim.

Nominatim is used only for explicit, user-initiated location searches (not
autocomplete or bulk requests), in line with its usage policy. Results are
cached in process and requests are throttled to at most one per second.
"""

from __future__ import annotations

import threading
import time
from typing import Any

import httpx

from app.utils.logging import get_logger

logger = get_logger(__name__)

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "VAYORA/1.0 (cricket facility discovery; https://github.com/vayora)"
MIN_INTERVAL_SECONDS = 1.0
_CACHE: dict[str, tuple[float, list[dict[str, Any]]]] = {}
_CACHE_TTL_SECONDS = 300.0
_LOCK = threading.Lock()
_LAST_CALL = 0.0


def _throttle() -> None:
    global _LAST_CALL
    with _LOCK:
        now = time.monotonic()
        wait = MIN_INTERVAL_SECONDS - (now - _LAST_CALL)
        if wait > 0:
            time.sleep(wait)
        _LAST_CALL = time.monotonic()


def search_locations(query: str, *, limit: int = 6) -> list[dict[str, Any]]:
    cleaned = (query or "").strip()
    if not cleaned or len(cleaned) < 2:
        return []
    cache_key = cleaned.lower()
    cached = _CACHE.get(cache_key)
    if cached and cached[0] > time.monotonic():
        return [dict(item) for item in cached[1]]

    _throttle()
    try:
        with httpx.Client(timeout=10.0, follow_redirects=True) as client:
            response = client.get(
                NOMINATIM_URL,
                params={
                    "q": cleaned,
                    "format": "json",
                    "limit": str(limit),
                    "addressdetails": "1",
                },
                headers={
                    "Accept": "application/json",
                    "User-Agent": USER_AGENT,
                },
            )
    except httpx.HTTPError as exc:
        logger.warning("nominatim_network_error", extra={"event": "nominatim_network_error", "error": type(exc).__name__})
        return []

    if response.status_code != 200:
        logger.warning("nominatim_http_error", extra={"event": "nominatim_http_error", "status": response.status_code})
        return []

    try:
        payload = response.json()
    except ValueError:
        return []
    if not isinstance(payload, list):
        return []

    results: list[dict[str, Any]] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        try:
            lat = float(item.get("lat"))
            lon = float(item.get("lon"))
        except (TypeError, ValueError):
            continue
        if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
            continue
        address = item.get("address") if isinstance(item.get("address"), dict) else {}
        city = (
            address.get("city")
            or address.get("town")
            or address.get("village")
            or address.get("municipality")
            or address.get("county")
        )
        results.append(
            {
                "display_name": item.get("display_name"),
                "latitude": lat,
                "longitude": lon,
                "type": item.get("type"),
                "importance": item.get("importance"),
                "city": city,
                "country": address.get("country"),
            }
        )

    with _LOCK:
        _CACHE[cache_key] = (time.monotonic() + _CACHE_TTL_SECONDS, results)
    return [dict(item) for item in results]

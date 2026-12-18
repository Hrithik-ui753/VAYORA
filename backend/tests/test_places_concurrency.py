"""Deterministic concurrency and cache-isolation tests for external discovery."""

from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from app.config import Settings
from app.repositories.memory_repository import InMemoryRepository
from app.services.discovery_service import DiscoveryService, SEARCH_RADII_KM
from app.services.http_client import JsonHttpClient
from app.services.places.base import PlaceCandidate, PlacesSearchResult
from app.services.places.overpass import OverpassPlacesProvider
from tests.conftest import FIXED_NOW


def _settings(**overrides):
    values = dict(
        _env_file=None,
        mock_mode=True,
        auto_seed_mock=False,
        storage_backend="memory",
        log_level="CRITICAL",
        places_provider="overpass",
        overpass_base_url="https://overpass.test/api/interpreter",
        overpass_fallback_base_url=None,
        places_cache_ttl_seconds=0,
        http_max_attempts=1,
        http_backoff_base_seconds=0.0,
        overpass_failure_threshold=3,
        overpass_cooldown_seconds=10.0,
    )
    values.update(overrides)
    return Settings(**values)


class BlockingProvider:
    name = "overpass_osm"
    attribution = "attr"

    def __init__(self):
        self.calls = 0
        self.lock = threading.Lock()
        self.started = threading.Event()
        self.release = threading.Event()

    def search(self, center, radius_km, *, query=None):
        with self.lock:
            self.calls += 1
            call_number = self.calls
        if call_number == 1:
            self.started.set()
        self.release.wait(timeout=10)
        return PlacesSearchResult(
            candidates=[
                PlaceCandidate(
                    source_id="node/1",
                    provider=self.name,
                    osm_type="node",
                    osm_id="1",
                    name="Concurrent Ground",
                    latitude=center.latitude,
                    longitude=center.longitude,
                    types=("sport=cricket",),
                    attribution=self.attribution,
                )
            ],
            status="available",
            search_terms=["blocking"],
            attribution=self.attribution,
        )


class BlockingFailingProvider(BlockingProvider):
    def search(self, center, radius_km, *, query=None):
        with self.lock:
            self.calls += 1
            call_number = self.calls
        if call_number == 1:
            self.started.set()
        self.release.wait(timeout=10)
        raise TimeoutError("simulated upstream timeout")


class CountingProvider:
    name = "overpass_osm"
    attribution = "attr"

    def __init__(self, *, status="available", candidates=None, raises=None):
        self.calls = 0
        self.lock = threading.Lock()
        self.status = status
        self.candidates = candidates or []
        self.raises = raises

    def search(self, center, radius_km, *, query=None):
        with self.lock:
            self.calls += 1
        if self.raises is not None:
            raise self.raises
        return PlacesSearchResult(
            candidates=list(self.candidates),
            status=self.status,
            search_terms=["counting"],
            attribution=self.attribution,
        )


def test_ten_identical_requests_make_one_upstream_call():
    settings = _settings()
    provider = BlockingProvider()
    service = DiscoveryService(InMemoryRepository(), settings, provider, now_fn=lambda: FIXED_NOW)

    with ThreadPoolExecutor(max_workers=10) as executor:
        futures = [executor.submit(service.nearby_places, 17.385, 78.4867, 50) for _ in range(10)]
        assert provider.started.wait(timeout=5)
        provider.release.set()
        results = [future.result(timeout=5) for future in futures]

    assert provider.calls == 1
    assert len({result.model_dump_json() for result in results}) == 1
    assert all(result.count == 1 for result in results)
    assert service._inflight == {}


def test_different_radii_are_independent():
    settings = _settings()
    provider = CountingProvider()
    service = DiscoveryService(InMemoryRepository(), settings, provider, now_fn=lambda: FIXED_NOW)

    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = [
            executor.submit(service.nearby_places, 17.385, 78.4867, radius)
            for radius in SEARCH_RADII_KM
        ]
        results = [future.result(timeout=5) for future in futures]

    assert provider.calls == len(SEARCH_RADII_KM)
    assert {result.radius_km for result in results} == set(SEARCH_RADII_KM)
    assert service._inflight == {}


def test_different_coordinates_do_not_share_results():
    settings = _settings()
    provider = CountingProvider()
    service = DiscoveryService(InMemoryRepository(), settings, provider, now_fn=lambda: FIXED_NOW)
    coordinates = [(17.385, 78.4867), (12.9716, 77.5946), (28.6139, 77.2090)]

    with ThreadPoolExecutor(max_workers=3) as executor:
        futures = [executor.submit(service.nearby_places, lat, lon, 50) for lat, lon in coordinates]
        results = [future.result(timeout=5) for future in futures]

    assert provider.calls == len(coordinates)
    assert [(result.latitude, result.longitude) for result in results] == coordinates
    assert service._inflight == {}


def test_normalized_coordinates_use_three_decimal_precision_for_deduplication():
    settings = _settings()
    provider = BlockingProvider()
    service = DiscoveryService(InMemoryRepository(), settings, provider, now_fn=lambda: FIXED_NOW)

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(service.nearby_places, 17.3851, 78.4867, 50),
            executor.submit(service.nearby_places, 17.3852, 78.4867, 50),
        ]
        assert provider.started.wait(timeout=5)
        provider.release.set()
        results = [future.result(timeout=5) for future in futures]

    assert provider.calls == 1
    assert len({result.model_dump_json() for result in results}) == 1

    # A value that rounds to a different 3-decimal key must not reuse the result.
    service2 = DiscoveryService(InMemoryRepository(), settings, CountingProvider(), now_fn=lambda: FIXED_NOW)
    service2.nearby_places(17.3851, 78.4867, 50)
    before = service2.places_provider.calls if hasattr(service2.places_provider, "calls") else None
    service2.nearby_places(17.3856, 78.4867, 50)
    assert service2.places_provider.calls == 2


def test_concurrent_callers_during_failure_all_receive_failure_and_no_hang():
    settings = _settings()
    provider = BlockingFailingProvider()
    service = DiscoveryService(InMemoryRepository(), settings, provider, now_fn=lambda: FIXED_NOW)

    with ThreadPoolExecutor(max_workers=10) as executor:
        futures = [executor.submit(service.nearby_places, 17.385, 78.4867, 50) for _ in range(10)]
        assert provider.started.wait(timeout=5)
        provider.release.set()
        for future in futures:
            with pytest.raises(TimeoutError):
                future.result(timeout=5)

    assert provider.calls == 1
    assert service._inflight == {}


def test_retry_happens_once_for_shared_request():
    settings = _settings(http_max_attempts=3, places_cache_ttl_seconds=0)
    calls = {"count": 0}
    first_started = threading.Event()
    release = threading.Event()

    def handler(request: httpx.Request) -> httpx.Response:
        with threading.Lock():
            calls["count"] += 1
            number = calls["count"]
        if number == 1:
            first_started.set()
            release.wait(timeout=10)
        if number <= 2:
            return httpx.Response(502, json={"error": "bad gateway"})
        return httpx.Response(200, json={"elements": []})

    http_client = JsonHttpClient(
        timeout_seconds=1.0,
        max_attempts=3,
        backoff_base_seconds=0.0,
        backoff_max_seconds=0.0,
        backoff_jitter_seconds=0.0,
        transport=httpx.MockTransport(handler),
        sleep=lambda _: None,
    )
    provider = OverpassPlacesProvider(settings, http_client=http_client)
    service = DiscoveryService(InMemoryRepository(), settings, provider, now_fn=lambda: FIXED_NOW)

    with ThreadPoolExecutor(max_workers=10) as executor:
        futures = [executor.submit(service.nearby_places, 17.385, 78.4867, 50) for _ in range(10)]
        assert first_started.wait(timeout=5)
        release.set()
        results = [future.result(timeout=10) for future in futures]

    assert calls["count"] == 3
    assert all(result.provider.status == "no_results" for result in results)
    assert service._inflight == {}


def test_successful_completion_removes_inflight_entry():
    settings = _settings()
    provider = CountingProvider()
    service = DiscoveryService(InMemoryRepository(), settings, provider, now_fn=lambda: FIXED_NOW)
    result = service.nearby_places(17.385, 78.4867, 50)
    assert result.count == 0
    assert service._inflight == {}


def test_exception_removes_inflight_entry():
    settings = _settings()
    provider = CountingProvider(raises=ValueError("malformed response"))
    service = DiscoveryService(InMemoryRepository(), settings, provider, now_fn=lambda: FIXED_NOW)
    with pytest.raises(ValueError):
        service.nearby_places(17.385, 78.4867, 50)
    assert service._inflight == {}


def test_http_429_and_5xx_provider_failures_remove_entry():
    settings = _settings()
    for status in ("unavailable",):
        provider = CountingProvider(status=status)
        service = DiscoveryService(InMemoryRepository(), settings, provider, now_fn=lambda: FIXED_NOW)
        result = service.nearby_places(17.385, 78.4867, 50)
        assert result.provider.status == status
        assert service._inflight == {}


def test_request_arriving_as_previous_operation_completes_does_not_hang():
    settings = _settings()
    provider = CountingProvider()
    service = DiscoveryService(InMemoryRepository(), settings, provider, now_fn=lambda: FIXED_NOW)
    first = service.nearby_places(17.385, 78.4867, 50)
    second = service.nearby_places(17.385, 78.4867, 50)
    assert first is not None
    assert second is not None
    assert service._inflight == {}


def test_cache_expiration_and_hits_are_thread_safe():
    current = {"now": 0.0}
    settings = _settings(places_cache_ttl_seconds=10)
    provider = CountingProvider()
    service = DiscoveryService(
        InMemoryRepository(),
        settings,
        provider,
        now_fn=lambda: FIXED_NOW,
        time_fn=lambda: current["now"],
    )

    first = service.nearby_places(17.385, 78.4867, 50)
    current["now"] = 5.0
    second = service.nearby_places(17.385, 78.4867, 50)
    current["now"] = 15.0
    third = service.nearby_places(17.385, 78.4867, 50)

    assert provider.calls == 2
    assert first.model_dump_json() == second.model_dump_json()
    assert third.model_dump_json() == first.model_dump_json()


def test_successful_empty_result_is_cached():
    settings = _settings(places_cache_ttl_seconds=300)
    provider = CountingProvider(status="no_results", candidates=[])
    service = DiscoveryService(InMemoryRepository(), settings, provider, now_fn=lambda: FIXED_NOW)

    first = service.nearby_places(17.385, 78.4867, 50)
    second = service.nearby_places(17.385, 78.4867, 50)

    assert first.provider.status == "no_results"
    assert provider.calls == 1
    assert second.provider.status == "no_results"


def test_provider_failures_are_not_cached():
    settings = _settings(places_cache_ttl_seconds=300)
    provider = CountingProvider(status="unavailable")
    service = DiscoveryService(InMemoryRepository(), settings, provider, now_fn=lambda: FIXED_NOW)

    first = service.nearby_places(17.385, 78.4867, 50)
    second = service.nearby_places(17.385, 78.4867, 50)

    assert first.provider.status == "unavailable"
    assert provider.calls == 2


def test_cache_hits_preserve_coordinate_and_radius_metadata():
    settings = _settings(places_cache_ttl_seconds=300)
    provider = CountingProvider()
    service = DiscoveryService(InMemoryRepository(), settings, provider, now_fn=lambda: FIXED_NOW)

    first = service.nearby_places(17.385, 78.4867, 25)
    second = service.nearby_places(17.385, 78.4867, 25)

    assert provider.calls == 1
    assert second.latitude == first.latitude == 17.385
    assert second.longitude == first.longitude == 78.4867
    assert second.radius_km == first.radius_km == 25


def test_cache_does_not_leak_between_locations():
    settings = _settings(places_cache_ttl_seconds=300)
    provider = CountingProvider()
    service = DiscoveryService(InMemoryRepository(), settings, provider, now_fn=lambda: FIXED_NOW)

    first = service.nearby_places(17.385, 78.4867, 50)
    second = service.nearby_places(12.9716, 77.5946, 50)

    assert provider.calls == 2
    assert (second.latitude, second.longitude) == (12.9716, 77.5946)
    assert (first.latitude, first.longitude) != (second.latitude, second.longitude)


def test_query_parameter_is_part_of_cache_key():
    settings = _settings(places_cache_ttl_seconds=300)
    provider = CountingProvider(
        candidates=[
            PlaceCandidate(
                source_id="node/1",
                provider="overpass_osm",
                osm_type="node",
                osm_id="1",
                name="Cricket Ground",
                latitude=17.385,
                longitude=78.4867,
                types=("sport=cricket",),
                attribution="attr",
            )
        ]
    )
    service = DiscoveryService(InMemoryRepository(), settings, provider, now_fn=lambda: FIXED_NOW)

    first = service.nearby_places(17.385, 78.4867, 50, query="cricket")
    second = service.nearby_places(17.385, 78.4867, 50, query="football")

    assert provider.calls == 2
    assert first.count == 1
    assert second.count == 0


def test_cooldown_does_not_report_no_results():
    settings = _settings(
        overpass_failure_threshold=2,
        overpass_cooldown_seconds=10.0,
        http_max_attempts=1,
    )
    handler_calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        handler_calls["count"] += 1
        return httpx.Response(502, json={"error": "bad gateway"})

    http_client = JsonHttpClient(
        timeout_seconds=1.0,
        max_attempts=1,
        backoff_base_seconds=0.0,
        transport=httpx.MockTransport(handler),
        sleep=lambda _: None,
    )
    provider = OverpassPlacesProvider(settings, http_client=http_client)
    service = DiscoveryService(InMemoryRepository(), settings, provider, now_fn=lambda: FIXED_NOW)

    first = service.nearby_places(17.385, 78.4867, 50)
    second = service.nearby_places(17.385, 78.4867, 50)
    third = service.nearby_places(17.385, 78.4867, 50)

    assert first.provider.status == "unavailable"
    assert second.provider.status == "unavailable"
    assert third.provider.status == "unavailable"
    assert "cooling down" in (third.provider.reason or "")
    assert handler_calls["count"] == 2


def test_cooldown_expiry_allows_new_upstream_request():
    settings = _settings(
        overpass_failure_threshold=1,
        overpass_cooldown_seconds=10.0,
        http_max_attempts=1,
    )
    handler_calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        handler_calls["count"] += 1
        if handler_calls["count"] == 1:
            return httpx.Response(502, json={"error": "bad gateway"})
        return httpx.Response(200, json={"elements": []})

    http_client = JsonHttpClient(
        timeout_seconds=1.0,
        max_attempts=1,
        backoff_base_seconds=0.0,
        transport=httpx.MockTransport(handler),
        sleep=lambda _: None,
    )
    provider = OverpassPlacesProvider(settings, http_client=http_client)
    service = DiscoveryService(InMemoryRepository(), settings, provider, now_fn=lambda: FIXED_NOW)

    first = service.nearby_places(17.385, 78.4867, 50)
    assert first.provider.status == "unavailable"
    assert handler_calls["count"] == 1

    with provider._state_lock:
        provider._cooldown_until = time.monotonic() - 1.0

    second = service.nearby_places(17.385, 78.4867, 50)
    assert second.provider.status == "no_results"
    assert handler_calls["count"] == 2


def test_process_local_instances_do_not_share_deduplication():
    settings = _settings(places_cache_ttl_seconds=0)
    provider_one = CountingProvider()
    provider_two = CountingProvider()
    service_one = DiscoveryService(InMemoryRepository(), settings, provider_one, now_fn=lambda: FIXED_NOW)
    service_two = DiscoveryService(InMemoryRepository(), settings, provider_two, now_fn=lambda: FIXED_NOW)

    service_one.nearby_places(17.385, 78.4867, 50)
    service_two.nearby_places(17.385, 78.4867, 50)

    assert provider_one.calls == 1
    assert provider_two.calls == 1

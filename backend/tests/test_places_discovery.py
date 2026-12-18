"""Tests for OpenStreetMap Overpass cricket-facility discovery (Phase 6.3.6)."""

from __future__ import annotations

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.container import build_container
from app.main import create_app
from app.models.places import DiscoveryReportRequest
from app.repositories.memory_repository import InMemoryRepository
from app.services.discovery_service import DiscoveryService
from app.services.http_client import JsonHttpClient
from app.services.places.base import PlaceCandidate, PlacesSearchResult
from app.services.places.overpass import OverpassPlacesProvider
from tests.conftest import FIXED_NOW, make_ground, make_observed, make_series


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
    )
    values.update(overrides)
    return Settings(**values)


def _client(settings: Settings, *, places_provider=None, forecast_provider=None, observed_provider=None, repository=None):
    container = build_container(
        settings,
        places_provider=places_provider,
        forecast_provider=forecast_provider,
        observed_provider=observed_provider,
        repository=repository,
    )
    return TestClient(create_app(settings, container=container))


def _overpass_provider(settings: Settings, handler) -> OverpassPlacesProvider:
    return OverpassPlacesProvider(
        settings,
        http_client=JsonHttpClient(
            timeout_seconds=1.0,
            max_attempts=1,
            backoff_base_seconds=0.0,
            transport=httpx.MockTransport(handler),
            sleep=lambda _: None,
        ),
    )


def _element(element_type: str, element_id: int, name: str, lat: float | None, lon: float | None, tags: dict | None = None):
    item: dict = {"type": element_type, "id": element_id, "tags": {"name": name, **(tags or {})}}
    if element_type == "node":
        item["lat"] = lat
        item["lon"] = lon
    elif lat is not None and lon is not None:
        item["center"] = {"lat": lat, "lon": lon}
    return item


# --------------------------------------------------------------------------- configuration / no fallback
def test_default_provider_is_overpass_with_primary_endpoint_and_no_google():
    settings = Settings(_env_file=None)
    assert settings.places_provider == "overpass"
    assert settings.overpass_base_url == "https://overpass-api.de/api/interpreter"
    assert "google_places_api_key" not in Settings.model_fields
    assert "google_places_base_url" not in Settings.model_fields


def test_no_provider_returns_truthful_not_configured_without_synthetic_grounds():
    client = _client(_settings(places_provider="none"))
    response = client.get(
        "/places/nearby",
        params={"latitude": 17.385, "longitude": 78.4867},
    )
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["count"] == 0
    assert data["places"] == []
    assert data["radius_km"] == 50
    assert data["provider"]["name"] == "none"
    assert data["provider"]["status"] == "not_configured"
    assert "No local or synthetic grounds were substituted" in data["provider"]["reason"]
    assert any("coverage is inherently incomplete" in note for note in data["notes"])


def test_nearby_defaults_to_50_km_and_rejects_invalid_or_over_50_radius():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"elements": []})

    settings = _settings()
    provider = _overpass_provider(settings, handler)
    client = _client(settings, places_provider=provider)

    default_response = client.get(
        "/places/nearby",
        params={"latitude": 17.385, "longitude": 78.4867},
    )
    assert default_response.status_code == 200
    assert default_response.json()["data"]["radius_km"] == 50

    for bad_radius in (1, 12, 51, 100, 0):
        bad = client.get(
            "/places/nearby",
            params={"latitude": 17.385, "longitude": 78.4867, "radius_km": bad_radius},
        )
        assert bad.status_code == 400, bad_radius
        assert bad.json()["error"]["code"] == "INVALID_RADIUS"


def test_report_issue_receipt_and_validation():
    client = _client(_settings())
    response = client.post(
        "/places/reports",
        json={
            "provider": "overpass",
            "place_id": "overpass:node/1",
            "report_type": "incorrect_classification",
            "details": "This is a football field, not a cricket ground.",
        },
    )
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["accepted"] is True
    assert data["report_type"] == "incorrect_classification"
    assert "registered-ground registry" in data["note"]

    invalid = client.post(
        "/places/reports",
        json={"provider": "overpass", "place_id": "p1", "report_type": "other", "owner_sub": "x"},
    )
    assert invalid.status_code == 422


# --------------------------------------------------------------------------- overpass requests / parsing
def test_overpass_uses_actual_gps_coordinates_radius_tags_and_attribution():
    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        query = request.url.params.get("data", "")
        seen.append(
            {
                "host": request.url.host,
                "query": query,
                "user_agent": request.headers.get("user-agent"),
            }
        )
        return httpx.Response(
            200,
            json={
                "elements": [
                    _element("node", 101, "Hyderabad Cricket Ground", 17.39, 78.49, {"sport": "cricket", "leisure": "pitch"}),
                    _element("way", 202, "Bandra Cricket Nets", 17.41, 78.50, {"sport": "cricket", "leisure": "pitch"}),
                    _element("relation", 303, "Deccan Cricket Academy", 17.42, 78.51, {"sport": "cricket"}),
                ]
            },
        )

    settings = _settings(overpass_base_url="https://overpass.test/api/interpreter")
    provider = _overpass_provider(settings, handler)
    client = _client(settings, places_provider=provider)

    # Radius 50 km is used for the initial full search.
    response = client.get(
        "/places/nearby",
        params={"latitude": 17.385, "longitude": 78.4867},
    )
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["count"] == 3
    assert data["radius_km"] == 50
    assert data["provider"]["name"] == "overpass_osm"
    assert data["provider"]["status"] == "available"
    assert "OpenStreetMap contributors" in data["provider"]["attribution"]
    assert len(seen) == 1
    assert seen[0]["host"] == "overpass.test"
    assert "VAYORA" in (seen[0]["user_agent"] or "")
    query = seen[0]["query"]
    assert "around:50000,17.385000,78.486700" in query
    assert '["sport"~"cricket",i]' in query
    assert '["leisure"="pitch"]["sport"~"cricket",i]' in query
    assert '["leisure"="stadium"]["sport"~"cricket",i]' in query
    assert '["leisure"="sports_centre"]["sport"~"cricket",i]' in query
    assert '["leisure"="sports_club"]["sport"~"cricket",i]' in query
    assert "out center tags;" in query

    by_name = {place["name"]: place for place in data["places"]}
    assert by_name["Hyderabad Cricket Ground"]["source_id"] == "node/101"
    assert by_name["Hyderabad Cricket Ground"]["osm_type"] == "node"
    assert by_name["Hyderabad Cricket Ground"]["osm_id"] == "101"
    assert by_name["Hyderabad Cricket Ground"]["place_id"] == "overpass:node/101"
    assert by_name["Bandra Cricket Nets"]["osm_type"] == "way"
    assert by_name["Bandra Cricket Nets"]["source_id"] == "way/202"
    assert by_name["Deccan Cricket Academy"]["osm_type"] == "relation"
    assert by_name["Deccan Cricket Academy"]["source_id"] == "relation/303"
    assert all(place["classification"] == "confirmed_cricket" for place in data["places"])
    assert all(place["registration_status"] == "discovered_externally" for place in data["places"])
    assert all(place["is_registered"] is False for place in data["places"])
    assert all("score" not in place for place in data["places"])
    assert by_name["Hyderabad Cricket Ground"]["source_url"] == "https://www.openstreetmap.org/node/101"
    assert "OpenStreetMap contributors" in by_name["Hyderabad Cricket Ground"]["attribution"]


def test_smaller_radius_filters_change_query_metres():
    queries: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        queries.append(request.url.params.get("data", ""))
        return httpx.Response(200, json={"elements": []})

    settings = _settings()
    provider = _overpass_provider(settings, handler)
    client = _client(settings, places_provider=provider)
    for radius in (5, 10, 25, 50):
        response = client.get(
            "/places/nearby",
            params={"latitude": 12.9716, "longitude": 77.5946, "radius_km": radius},
        )
        assert response.status_code == 200
        assert response.json()["data"]["radius_km"] == radius
        assert f"around:{radius * 1000},12.971600,77.594600" in queries[-1]


def test_missing_or_invalid_coordinates_are_excluded():
    elements = [
        _element("node", 1, "Valid Cricket Ground", 17.39, 78.49, {"sport": "cricket"}),
        _element("way", 2, "Way Without Center", None, None, {"sport": "cricket"}),
        _element("node", 3, "Invalid Latitude", 120.0, 78.49, {"sport": "cricket"}),
        _element("relation", 4, "Null Island", 0.0, 0.0, {"sport": "cricket"}),
        _element("node", 5, "Missing Longitude", 17.4, None, {"sport": "cricket"}),
        _element("node", 7, "", 17.4, 78.4, {"sport": "cricket"}),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"elements": elements})

    settings = _settings()
    provider = _overpass_provider(settings, handler)
    data = _client(settings, places_provider=provider).get(
        "/places/nearby",
        params={"latitude": 17.385, "longitude": 78.4867},
    ).json()["data"]
    names = [place["name"] for place in data["places"]]
    assert names == ["Valid Cricket Ground"]


def test_classification_uses_osm_tags_without_mislabeling_generic_facilities():
    elements = [
        _element("node", 1, "Explicit Cricket Pitch", 17.39, 78.49, {"sport": "cricket", "leisure": "pitch"}),
        _element("node", 2, "Cricket Tag Facility", 17.391, 78.49, {"leisure": "pitch", "cricket": "yes"}),
        _element("way", 3, "Name Only Cricket Ground", 17.392, 78.49, {"leisure": "pitch"}),
        _element("way", 4, "City Sports Complex", 17.393, 78.49, {"leisure": "sports_centre"}),
        _element("node", 5, "Mystery Field", 17.394, 78.49, {}),
        _element("way", 6, "Municipal Football Ground", 17.395, 78.49, {"leisure": "pitch", "sport": "football"}),
        _element("relation", 7, "District Cricket Stadium", 17.396, 78.49, {"leisure": "stadium"}),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"elements": elements})

    settings = _settings()
    provider = _overpass_provider(settings, handler)
    data = _client(settings, places_provider=provider).get(
        "/places/nearby",
        params={"latitude": 17.385, "longitude": 78.4867},
    ).json()["data"]
    by_name = {place["name"]: place for place in data["places"]}

    assert by_name["Explicit Cricket Pitch"]["classification"] == "confirmed_cricket"
    assert by_name["Explicit Cricket Pitch"]["kind"] == "cricket_ground"
    assert by_name["Cricket Tag Facility"]["classification"] == "confirmed_cricket"
    assert by_name["Name Only Cricket Ground"]["classification"] == "likely_cricket"
    assert by_name["City Sports Complex"]["classification"] == "general_sports"
    assert by_name["City Sports Complex"]["kind"] == "sports_complex"
    assert by_name["Mystery Field"]["classification"] == "unverified"
    assert by_name["Municipal Football Ground"]["classification"] == "general_sports"
    assert by_name["Municipal Football Ground"]["kind"] != "cricket_ground"
    assert by_name["District Cricket Stadium"]["classification"] == "likely_cricket"
    assert by_name["District Cricket Stadium"]["kind"] == "cricket_stadium"
    assert all(place["classification_reasons"] for place in data["places"])


def test_deduplication_uses_stable_osm_ids_and_never_similar_names():
    elements = [
        _element("node", 10, "Same Cricket Ground", 17.39, 78.49, {"sport": "cricket"}),
        _element("node", 10, "Same Cricket Ground", 17.39, 78.49, {"sport": "cricket"}),
        _element("node", 11, "Same Cricket Ground", 17.3901, 78.4901, {"sport": "cricket"}),
        _element("way", 12, "Same Cricket Ground", 17.3902, 78.4902, {"sport": "cricket"}),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"elements": elements})

    settings = _settings()
    provider = _overpass_provider(settings, handler)
    data = _client(settings, places_provider=provider).get(
        "/places/nearby",
        params={"latitude": 17.385, "longitude": 78.4867},
    ).json()["data"]
    source_ids = sorted(place["source_id"] for place in data["places"])
    assert source_ids == ["node/10", "node/11", "way/12"]
    assert data["count"] == 3


def test_radius_filtering_excludes_far_facilities_and_sorts_nearest_first():
    settings = _settings()
    # Use a stub provider to return points at known distances regardless of query.
    candidates = [
        PlaceCandidate(
            source_id="node/1",
            provider="overpass",
            osm_type="node",
            osm_id="1",
            name="One Km", latitude=12.9806, longitude=77.5946, types=("sport=cricket",),
            attribution="© OpenStreetMap contributors",
        ),
        PlaceCandidate(
            source_id="node/2",
            provider="overpass",
            osm_type="node",
            osm_id="2",
            name="Ten Km", latitude=13.0604, longitude=77.5946, types=("sport=cricket",),
            attribution="© OpenStreetMap contributors",
        ),
        PlaceCandidate(
            source_id="node/3",
            provider="overpass",
            osm_type="node",
            osm_id="3",
            name="Twenty Five Km", latitude=13.1940, longitude=77.5946, types=("sport=cricket",),
            attribution="© OpenStreetMap contributors",
        ),
        PlaceCandidate(
            source_id="node/4",
            provider="overpass",
            osm_type="node",
            osm_id="4",
            name="Forty Five Km", latitude=13.3720, longitude=77.5946, types=("sport=cricket",),
            attribution="© OpenStreetMap contributors",
        ),
        PlaceCandidate(
            source_id="node/5",
            provider="overpass",
            osm_type="node",
            osm_id="5",
            name="Seventy Km", latitude=13.5900, longitude=77.5946, types=("sport=cricket",),
            attribution="© OpenStreetMap contributors",
        ),
    ]
    provider = StubProvider(candidates)
    service = DiscoveryService(InMemoryRepository(), settings, provider, now_fn=lambda: FIXED_NOW)
    base_lat, base_lon = 12.9716, 77.5946

    five = service.nearby_places(base_lat, base_lon, 5).model_dump(mode="json")
    assert [p["name"] for p in five["places"]] == ["One Km"]

    ten = service.nearby_places(base_lat, base_lon, 10).model_dump(mode="json")
    assert [p["name"] for p in ten["places"]] == ["One Km", "Ten Km"]

    twenty_five = service.nearby_places(base_lat, base_lon, 25).model_dump(mode="json")
    assert [p["name"] for p in twenty_five["places"]] == ["One Km", "Ten Km", "Twenty Five Km"]

    fifty = service.nearby_places(base_lat, base_lon, 50).model_dump(mode="json")
    assert [p["name"] for p in fifty["places"]] == [
        "One Km",
        "Ten Km",
        "Twenty Five Km",
        "Forty Five Km",
    ]
    assert fifty["places"][0]["distance_km"] < fifty["places"][1]["distance_km"]
    assert all(p["distance_km"] <= 50 for p in fifty["places"])


# --------------------------------------------------------------------------- provider failures / failover
def test_empty_overpass_result_reports_no_results_not_synthetic():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"elements": []})

    settings = _settings()
    provider = _overpass_provider(settings, handler)
    data = _client(settings, places_provider=provider).get(
        "/places/nearby",
        params={"latitude": 17.385, "longitude": 78.4867},
    ).json()["data"]
    assert data["provider"]["status"] == "no_results"
    assert data["places"] == []
    assert any("do not prove" in note for note in data["notes"])


def test_partial_remark_is_labelled_and_failure_never_invents():
    def partial_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "remark": "runtime error: Query timed out in 'around' at line 3",
                "elements": [_element("node", 1, "Cricket Ground", 17.39, 78.49, {"sport": "cricket"})],
            },
        )

    settings = _settings()
    provider = _overpass_provider(settings, partial_handler)
    partial = _client(settings, places_provider=provider).get(
        "/places/nearby",
        params={"latitude": 17.385, "longitude": 78.4867},
    ).json()["data"]
    assert partial["provider"]["status"] == "partial"
    assert partial["count"] == 1
    assert any("remark" in warning.lower() for warning in partial["provider"]["warnings"])

    def remark_only(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"remark": "runtime error", "elements": []})

    provider = _overpass_provider(settings, remark_only)
    unavailable = _client(settings, places_provider=provider).get(
        "/places/nearby",
        params={"latitude": 17.385, "longitude": 78.4867},
    ).json()["data"]
    assert unavailable["provider"]["status"] == "unavailable"
    assert unavailable["places"] == []


@pytest.mark.parametrize("status_code", [429, 504, 503])
def test_overpass_handles_429_504_and_503_as_unavailable(status_code):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, json={"error": "busy"})

    settings = _settings()
    provider = _overpass_provider(settings, handler)
    data = _client(settings, places_provider=provider).get(
        "/places/nearby",
        params={"latitude": 17.385, "longitude": 78.4867},
    ).json()["data"]
    assert data["provider"]["status"] == "unavailable"
    assert data["places"] == []
    assert "substituted" in data["provider"]["reason"]
    assert data["provider"]["warnings"]


def test_overpass_timeout_is_unavailable():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    settings = _settings()
    provider = _overpass_provider(settings, handler)
    data = _client(settings, places_provider=provider).get(
        "/places/nearby",
        params={"latitude": 17.385, "longitude": 78.4867},
    ).json()["data"]
    assert data["provider"]["status"] == "unavailable"
    assert data["places"] == []


def test_endpoint_failover_uses_configured_alternate_when_primary_fails():
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.host)
        if request.url.host == "overpass-primary.test":
            return httpx.Response(504, json={"error": "gateway timeout"})
        return httpx.Response(
            200,
            json={"elements": [_element("node", 7, "Fallback Cricket Ground", 17.39, 78.49, {"sport": "cricket"})]},
        )

    settings = _settings(
        overpass_base_url="https://overpass-primary.test/api/interpreter",
        overpass_fallback_base_url="https://overpass-fallback.test/api/interpreter",
    )
    provider = _overpass_provider(settings, handler)
    data = _client(settings, places_provider=provider).get(
        "/places/nearby",
        params={"latitude": 17.385, "longitude": 78.4867},
    ).json()["data"]
    assert calls == ["overpass-primary.test", "overpass-fallback.test"]
    assert data["provider"]["status"] == "available"
    assert data["count"] == 1
    assert "alternate configured endpoint" in (data["provider"]["reason"] or "")


def test_failover_falls_through_when_both_endpoints_fail():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": "rate limited"})

    settings = _settings(
        overpass_base_url="https://overpass-primary.test/api/interpreter",
        overpass_fallback_base_url="https://overpass-fallback.test/api/interpreter",
    )
    provider = _overpass_provider(settings, handler)
    data = _client(settings, places_provider=provider).get(
        "/places/nearby",
        params={"latitude": 17.385, "longitude": 78.4867},
    ).json()["data"]
    assert data["provider"]["status"] == "unavailable"
    assert data["places"] == []


def test_provider_refuses_radius_above_50_km():
    settings = _settings()
    provider = OverpassPlacesProvider(settings)
    from app.utils.geo_types import Coordinates

    result = provider.search(Coordinates(latitude=17.385, longitude=78.4867), 75.0)
    assert result.status == "unavailable"
    assert "50" in (result.reason or "")


def test_provider_not_configured_when_base_url_empty():
    settings = _settings(overpass_base_url="")
    provider = OverpassPlacesProvider(settings)
    result = provider.search(
        type("C", (), {"latitude": 17.385, "longitude": 78.4867})(),  # type: ignore[arg-type]
        10,
    )
    assert result.status == "not_configured"


# --------------------------------------------------------------------------- service behavior
class StubProvider:
    name = "overpass_osm"
    attribution = "© OpenStreetMap contributors"

    def __init__(self, candidates):
        self.candidates = candidates
        self.calls = 0

    def search(self, center, radius_km, *, query=None):
        self.calls += 1
        return PlacesSearchResult(
            candidates=self.candidates,
            status="available",
            search_terms=["stub cricket query"],
            attribution=self.attribution,
        )


def test_discovery_never_writes_registered_grounds_and_matches_nearby_registered():
    repository = InMemoryRepository(now_fn=lambda: FIXED_NOW)
    registered = make_ground(
        "g1",
        ground_name="P1 Cricket Ground",
        latitude=12.9716,
        longitude=77.5946,
    )
    repository.put_ground(registered)
    settings = _settings()
    candidates = [
        PlaceCandidate(
            source_id="node/1",
            provider="overpass",
            osm_type="node",
            osm_id="1",
            name="P1 Cricket Ground",
            latitude=12.9720,
            longitude=77.5950,
            address="Bengaluru",
            types=("sport=cricket",),
            attribution="© OpenStreetMap contributors",
        ),
        PlaceCandidate(
            source_id="node/2",
            provider="overpass",
            osm_type="node",
            osm_id="2",
            name="New Cricket Ground",
            latitude=12.99,
            longitude=77.62,
            address="Bengaluru",
            types=("sport=cricket",),
            attribution="© OpenStreetMap contributors",
        ),
    ]
    service = DiscoveryService(repository, settings, StubProvider(candidates), now_fn=lambda: FIXED_NOW)
    result = service.nearby_places(12.9716, 77.5946, 50).model_dump(mode="json")
    assert result["count"] == 2
    first = result["places"][0]
    assert first["is_registered"] is True
    assert first["matched_ground_id"] == "g1"
    assert first["registration_status"] == "registered_in_vayora"
    assert first["classification"] == "confirmed_cricket"
    second = result["places"][1]
    assert second["is_registered"] is False
    assert second["registration_status"] == "discovered_externally"
    assert second["matched_ground_id"] is None
    assert repository.get_ground("overpass:node/2") is None
    assert len(repository.list_grounds()) == 1


def test_cache_returns_same_assessment_and_avoids_duplicate_provider_calls():
    settings = _settings(places_cache_ttl_seconds=300)
    provider = StubProvider(
        [
            PlaceCandidate(
                source_id="node/1",
                provider="overpass",
                osm_type="node",
                osm_id="1",
                name="Cricket Ground",
                latitude=17.385,
                longitude=78.4867,
                address="Hyderabad",
                types=("sport=cricket",),
                attribution="© OpenStreetMap contributors",
            )
        ]
    )
    service = DiscoveryService(InMemoryRepository(), settings, provider, now_fn=lambda: FIXED_NOW)
    first = service.nearby_places(17.385, 78.4867, 50).model_dump(mode="json")
    second = service.nearby_places(17.385, 78.4867, 50).model_dump(mode="json")
    assert first == second
    assert provider.calls == 1


def test_max_results_limit_is_applied():
    settings = _settings(places_max_results=2)
    candidates = [
        PlaceCandidate(
            source_id=f"node/{i}",
            provider="overpass",
            osm_type="node",
            osm_id=str(i),
            name=f"Cricket Ground {i}",
            latitude=17.385 + i * 0.001,
            longitude=78.4867,
            types=("sport=cricket",),
            attribution="© OpenStreetMap contributors",
        )
        for i in range(1, 5)
    ]
    service = DiscoveryService(InMemoryRepository(), settings, StubProvider(candidates), now_fn=lambda: FIXED_NOW)
    result = service.nearby_places(17.385, 78.4867, 50).model_dump(mode="json")
    assert result["count"] == 2
    assert [p["name"] for p in result["places"]] == ["Cricket Ground 1", "Cricket Ground 2"]


# --------------------------------------------------------------------------- environment
class FakeForecastProvider:
    def fetch_forecast(self, ground):
        assert ground.ground_id.startswith("disc-")
        return make_series(ground, hours=2)


class FakeObservedProvider:
    def fetch_observed(self, ground):
        assert ground.ground_id.startswith("disc-")
        return [make_observed(ground, aqi=123, distance_km=3.2)]


def test_environment_uses_discovered_coordinates_and_keeps_sources_separate():
    client = _client(
        _settings(),
        forecast_provider=FakeForecastProvider(),
        observed_provider=FakeObservedProvider(),
    )
    response = client.get(
        "/places/environment",
        params={"latitude": 17.385, "longitude": 78.4867, "name": "Cricket Ground"},
    )
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["status"] == "available"
    assert data["station"]["distance_km"] == 3.2
    assert data["observed"]["available"] is True
    assert data["observed"]["record"]["cpcb_aqi"] == 123
    assert data["observed"]["record"]["source"] == "test_cpcb_observed"
    assert data["forecast"]["available"] is True
    assert data["forecast"]["slot_count"] == 2
    assert data["forecast"]["is_mock"] is False
    assert "not ground-level" in data["limitations"][0]
    assert "copied from another" in data["limitations"][2]


def test_environment_is_explicitly_unavailable_without_providers():
    service = DiscoveryService(
        InMemoryRepository(now_fn=lambda: FIXED_NOW),
        _settings(),
        None,
        now_fn=lambda: FIXED_NOW,
    )
    data = service.environment(17.385, 78.4867).model_dump(mode="json")
    assert data["status"] == "unavailable"
    assert data["station"] is None
    assert data["observed"]["available"] is False
    assert data["forecast"]["available"] is False
    assert "not configured" in data["reason"]


class UnknownDistanceObservedProvider:
    def fetch_observed(self, ground):
        return [make_observed(ground, aqi=88, distance_km=None)]


def test_environment_does_not_invent_zero_station_distance():
    client = _client(_settings(), observed_provider=UnknownDistanceObservedProvider())
    data = client.get(
        "/places/environment",
        params={"latitude": 17.385, "longitude": 78.4867},
    ).json()["data"]
    assert data["station"]["distance_km"] is None


# --------------------------------------------------------------------------- demo seeding guard
def test_demo_seed_detection_guards_live_registry():
    from scripts.seed_grounds import is_demo_seed

    assert is_demo_seed({"grounds": [{"ground_name": "Sample Turf Ground (Demo)"}]}, type("P", (), {"name": "x.json"})()) is True
    assert is_demo_seed({"grounds": [{"ground_name": "Real Ground", "address": "123 Main St"}]}, type("P", (), {"name": "real.json"})()) is False

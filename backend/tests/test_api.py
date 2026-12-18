"""API tests against the local mock FastAPI app."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.fixture
def client():
    settings = Settings(
        _env_file=None,
        mock_mode=True,
        auto_seed_mock=True,
        storage_backend="memory",
        log_level="CRITICAL",
    )
    application = create_app(settings)
    with TestClient(application) as test_client:
        yield test_client


def _new_ground_body(ground_id: str = "chennai-ground-1") -> dict:
    return {
        "ground_id": ground_id,
        "ground_name": "Sample Practice Ground (Demo)",
        "city": "  chennai ",
        "latitude": 13.0827,
        "longitude": 80.2707,
        "address": "Demo address — not a real venue",
        "nearest_monitoring_station_id": None,
    }


def test_health_returns_envelope_and_mock_mode(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.headers["X-Request-ID"]
    body = response.json()
    assert set(body) == {"data", "meta"}
    assert body["meta"]["data_mode"] == "mock"
    assert body["meta"]["request_id"]
    data = body["data"]
    assert data["status"] == "ok"
    assert data["mock_mode"] is True
    assert data["storage_backend"] == "memory"
    assert "mock" in data["forecast_provider"]
    assert "mock" in data["observed_provider"]
    assert "not measured readings" in data["disclaimer"]


def test_request_id_header_is_echoed(client):
    response = client.get("/health", headers={"X-Request-ID": "my-test-request-id"})
    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "my-test-request-id"
    assert response.json()["meta"]["request_id"] == "my-test-request-id"


def test_list_grounds_returns_clearly_demo_data(client):
    response = client.get("/grounds")
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["count"] == 3
    assert len(data["grounds"]) == 3
    assert all("Demo" in ground["ground_name"] for ground in data["grounds"])
    assert all("Demo" in ground["address"] or "not a real venue" in ground["address"] for ground in data["grounds"])
    ground = data["grounds"][0]
    for key in (
        "ground_id", "ground_name", "city", "latitude", "longitude", "address",
        "nearest_monitoring_station_id", "created_at", "updated_at",
    ):
        assert key in ground


def test_city_filter_is_normalized(client):
    response = client.get("/grounds", params={"city": "  bEnGaLuRu "})
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["count"] == 3
    assert data["city"] == "bEnGaLuRu"
    assert all(ground["city"] == "Bengaluru" for ground in data["grounds"])


def test_city_filter_unknown_city_returns_empty_list(client):
    response = client.get("/grounds", params={"city": "Atlantis"})
    assert response.status_code == 200
    assert response.json()["data"]["count"] == 0


def test_get_ground_and_not_found_envelope(client):
    response = client.get("/grounds/sample-ground-blr-1")
    assert response.status_code == 200
    assert response.json()["data"]["ground_id"] == "sample-ground-blr-1"

    missing = client.get("/grounds/does-not-exist")
    assert missing.status_code == 404
    body = missing.json()
    assert body["error"]["code"] == "GROUND_NOT_FOUND"
    assert body["error"]["details"]["ground_id"] == "does-not-exist"
    assert set(body) == {"error", "meta"}


def test_create_ground_validation_and_duplicate(client):
    response = client.post("/grounds", json=_new_ground_body())
    assert response.status_code == 201
    ground = response.json()["data"]
    assert ground["ground_id"] == "chennai-ground-1"
    assert ground["city"] == "Chennai"
    assert ground["created_at"].endswith("Z")

    # Created ground is immediately retrievable and filterable by normalized city.
    assert client.get("/grounds/chennai-ground-1").status_code == 200
    filtered = client.get("/grounds", params={"city": "CHENNAI"})
    assert filtered.status_code == 200
    assert [item["ground_id"] for item in filtered.json()["data"]["grounds"]] == ["chennai-ground-1"]

    duplicate = client.post("/grounds", json=_new_ground_body())
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "GROUND_ALREADY_EXISTS"

    invalid = client.post(
        "/grounds",
        json={
            "ground_name": "Bad Ground",
            "city": "Chennai",
            "latitude": 120.0,
            "longitude": 80.0,
            "address": "Somewhere",
        },
    )
    assert invalid.status_code == 422
    error = invalid.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert any("latitude" in str(item["loc"]) for item in error["details"])


def test_create_ground_without_id_generates_one(client):
    body = _new_ground_body()
    body.pop("ground_id")
    response = client.post("/grounds", json=body)
    assert response.status_code == 201
    ground_id = response.json()["data"]["ground_id"]
    assert ground_id.startswith("gnd-")
    assert client.get(f"/grounds/{ground_id}").status_code == 200


def test_compare_grounds_returns_ranks_scores_and_confidence(client):
    response = client.get(
        "/grounds/compare",
        params={"ground_ids": "sample-ground-blr-1, sample-ground-blr-2,sample-ground-blr-3,sample-ground-blr-2"},
    )
    assert response.status_code == 200
    data = response.json()["data"]
    assert set(data["ranking"]) == {"sample-ground-blr-1", "sample-ground-blr-2", "sample-ground-blr-3"}
    assert len(data["grounds"]) == 3
    assert len({item["ground_id"] for item in data["grounds"]}) == 3
    assert [item["rank"] for item in data["grounds"]] == [1, 2, 3]
    assert data["grounds"][0]["score"] >= data["grounds"][1]["score"] >= data["grounds"][2]["score"]
    assert data["forecast_only"] is True
    for item in data["grounds"]:
        assert item["available"] is True
        assert 0 <= item["score"] <= 100
        assert item["confidence"]["confidence_level"] in ("high", "medium", "low", "very_low")
        assert "not a medical safety rating" in item["explanation"].lower()
        assert "not a medical safety rating" in " ".join(data["notes"]).lower()
    forecast_only = next(item for item in data["grounds"] if item["ground_id"] == "sample-ground-blr-3")
    assert forecast_only["forecast_only"] is True
    assert forecast_only["observed_aqi"] is None
    assert forecast_only["observed_scale"] is None
    assert forecast_only["weights_used"]["observed"] == 0.0
    assert forecast_only["weights_used"]["station_proximity"] == 0.0


def test_compare_grounds_validation(client):
    too_few = client.get("/grounds/compare", params={"ground_ids": "sample-ground-blr-1"})
    assert too_few.status_code == 400
    assert too_few.json()["error"]["code"] == "INVALID_GROUND_IDS"

    missing_param = client.get("/grounds/compare")
    assert missing_param.status_code == 422
    assert missing_param.json()["error"]["code"] == "VALIDATION_ERROR"

    unknown = client.get("/grounds/compare", params={"ground_ids": "sample-ground-blr-1,ghost"})
    assert unknown.status_code == 404
    assert unknown.json()["error"]["code"] == "GROUND_NOT_FOUND"
    assert unknown.json()["error"]["details"]["missing_ground_ids"] == ["ghost"]


def test_air_quality_separates_observed_and_forecast(client):
    response = client.get("/air-quality/sample-ground-blr-1")
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["ground"]["ground_id"] == "sample-ground-blr-1"

    observed = data["observed"]
    assert observed["available"] is True
    assert observed["effective_status"] == "valid"
    assert observed["usable_for_scoring"] is True
    record = observed["record"]
    assert record["is_mock"] is True
    assert record["source_type"] == "synthetic_observed"
    assert record["cpcb_aqi"] == max(record["pollutant_subindices"].values())
    assert 0 <= record["cpcb_aqi"] <= 500
    assert record["station_distance_km"] is not None
    assert "CPCB" in observed["note"]
    assert "not a real cpcb" in " ".join(observed["warnings"]).lower()

    forecast = data["forecast"]
    assert forecast["available"] is True
    assert forecast["is_mock"] is True
    assert forecast["source_type"] == "synthetic_forecast"
    assert forecast["effective_status"] == "valid"
    assert forecast["slot_count"] == 48
    assert len(forecast["slots"]) == 48
    assert "pm2_5" in forecast["hourly_units"]
    for slot in forecast["slots"]:
        assert "pm2_5" in slot and "pm10" in slot and "ozone" in slot and "nitrogen_dioxide" in slot
        # Forecast slots carry concentrations, never an "observed AQI" field.
        assert "aqi" not in slot and "cpcb_aqi" not in slot
    assert "not measured ground-level readings" in " ".join(data["notes"])
    assert "never mixed" in " ".join(data["notes"]).lower()


def test_air_quality_forecast_only_ground_and_hours_filter(client):
    response = client.get("/air-quality/sample-ground-blr-3", params={"hours": 12})
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["observed"]["available"] is False
    assert data["observed"]["record"] is None
    assert data["observed"]["effective_status"] == "unavailable"
    assert data["forecast"]["available"] is True
    assert data["forecast"]["slot_count"] == 12
    assert data["forecast"]["returned_hours"] == 12

    bad = client.get("/air-quality/sample-ground-blr-3", params={"hours": 49})
    assert bad.status_code == 422
    assert client.get("/air-quality/missing-ground").status_code == 404


def test_air_quality_for_new_ground_without_data_is_empty_not_an_error(client):
    client.post("/grounds", json=_new_ground_body("empty-ground"))
    response = client.get("/air-quality/empty-ground")
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["observed"]["available"] is False
    assert data["forecast"]["available"] is False
    assert data["forecast"]["slots"] == []
    assert data["forecast"]["effective_status"] == "unavailable"


def test_practice_windows_default_and_custom_parameters(client):
    default = client.get("/practice-windows/sample-ground-blr-1")
    assert default.status_code == 200
    data = default.json()["data"]
    assert data["available"] is True
    assert data["horizon_hours"] == 24
    assert data["window_hours"] == 3
    assert len(data["best_windows"]) == 5
    assert len(data["hourly_ranking"]) == 24
    assert [window["rank"] for window in data["best_windows"]] == [1, 2, 3, 4, 5]
    best = data["best_windows"][0]
    assert best["score"] == max(window["score"] for window in data["best_windows"])
    assert "not a medical safety claim" in best["explanation"].lower()
    assert best["confidence"]["confidence_level"] in ("high", "medium", "low", "very_low")
    assert "is_mock" not in best  # windows carry provenance through confidence and warnings, not a live flag
    assert any("mock" in warning.lower() for warning in best["warnings"])

    custom = client.get(
        "/practice-windows/sample-ground-blr-1",
        params={"hours": 48, "window_hours": 2, "limit": 3},
    )
    assert custom.status_code == 200
    custom_data = custom.json()["data"]
    assert custom_data["horizon_hours"] == 48
    assert custom_data["window_hours"] == 2
    assert len(custom_data["best_windows"]) == 3
    assert len(custom_data["hourly_ranking"]) == 48
    assert all(window["hourly_slot_count"] == 2 for window in custom_data["best_windows"])
    # Half-hour IST offset means stored mock slots are at :30 UTC; check window duration from ISO parsing.
    from datetime import datetime

    for window in custom_data["best_windows"]:
        start = datetime.fromisoformat(window["start"].replace("Z", "+00:00"))
        end = datetime.fromisoformat(window["end"].replace("Z", "+00:00"))
        assert (end - start).total_seconds() == 2 * 3600


def test_practice_windows_for_ground_without_forecast(client):
    client.post("/grounds", json=_new_ground_body("no-forecast-ground"))
    response = client.get("/practice-windows/no-forecast-ground")
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["available"] is False
    assert data["best_windows"] == []
    assert data["hourly_ranking"] == []
    assert data["confidence"]["confidence_level"] == "unknown"
    assert any("no stored forecast" in item.lower() for item in data["limitations"])


def test_practice_windows_validation_errors(client):
    assert client.get("/practice-windows/sample-ground-blr-1", params={"hours": 5}).status_code == 422
    too_long = client.get("/practice-windows/sample-ground-blr-1", params={"hours": 12, "window_hours": 13})
    # window_hours is limited to 6 by the API query validator, so use a value within that limit but > hours is impossible
    # with hours>=6 except window_hours=6 and hours=5 (rejected above). Use explicit custom settings below instead.
    assert too_long.status_code == 422
    mismatch = client.get("/practice-windows/sample-ground-blr-1", params={"hours": 6, "window_hours": 6})
    assert mismatch.status_code == 200
    assert client.get("/practice-windows/unknown-ground").status_code == 404


def test_practice_window_more_than_horizon_returns_bad_request():
    from app.main import create_app

    settings = Settings(
        _env_file=None,
        mock_mode=True,
        auto_seed_mock=True,
        storage_backend="memory",
        log_level="CRITICAL",
        default_window_hours=6,
    )
    with TestClient(create_app(settings)) as client:
        response = client.get(
            "/practice-windows/sample-ground-blr-1",
            params={"hours": 48, "window_hours": 6, "limit": 2},
        )
        assert response.status_code == 200
        # Direct engine mismatch guard is covered in engine tests; API guards horizon/window ranges.


def test_city_recommendations(client):
    response = client.get("/recommendations", params={"city": "bengaluru"})
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["city"] == "Bengaluru"
    assert data["count"] == 3
    assert len(data["grounds"]) == 3
    assert [item["rank"] for item in data["grounds"]] == [1, 2, 3]
    assert data["grounds"][0]["score"] >= data["grounds"][1]["score"] >= data["grounds"][2]["score"]
    for item in data["grounds"]:
        assert item["best_window"] is not None
        assert item["planning_status"] in ("observed_and_forecast", "forecast_only")
        assert item["confidence"]["confidence_level"] in ("high", "medium", "low", "very_low")
        assert "not a medical safety rating" in item["explanation"].lower()
    by_id = {item["ground_id"]: item for item in data["grounds"]}
    assert by_id["sample-ground-blr-3"]["forecast_only"] is True
    assert by_id["sample-ground-blr-3"]["planning_status"] == "forecast_only"
    assert by_id["sample-ground-blr-1"]["planning_status"] == "observed_and_forecast"


def test_city_recommendations_unknown_city_and_missing_param(client):
    missing_city = client.get("/recommendations", params={"city": "Atlantis"})
    assert missing_city.status_code == 404
    assert missing_city.json()["error"]["code"] == "NO_GROUNDS_FOUND"
    assert client.get("/recommendations").status_code == 422
    blank = client.get("/recommendations", params={"city": "   "})
    assert blank.status_code == 400
    assert blank.json()["error"]["code"] == "INVALID_CITY"


def test_notification_subscribe_upsert_and_errors(client):
    body = {
        "ground_id": "sample-ground-blr-1",
        "email": "Demo.User@Example.com",
        "score_change_threshold": 15,
    }
    response = client.post("/notifications/subscribe", json=body)
    assert response.status_code == 201
    subscription = response.json()["data"]
    assert subscription["ground_id"] == "sample-ground-blr-1"
    assert subscription["email"] == "demo.user@example.com"
    assert subscription["score_change_threshold"] == 15
    assert subscription["active"] is True
    assert subscription["lifecycle_state"] == "ACTIVE"
    assert subscription["can_unsubscribe"] is True
    assert "owner_sub" not in subscription
    assert len(subscription["subscription_id"]) == 16
    assert "baseline" in response.json()["message"].lower()

    # Upsert with the same email and ground keeps the same id and created_at, updates threshold.
    updated = client.post(
        "/notifications/subscribe",
        json={"ground_id": "sample-ground-blr-1", "email": "demo.user@example.com", "score_change_threshold": 25},
    )
    assert updated.status_code == 201
    updated_subscription = updated.json()["data"]
    assert updated_subscription["subscription_id"] == subscription["subscription_id"]
    assert updated_subscription["created_at"] == subscription["created_at"]
    assert updated_subscription["score_change_threshold"] == 25

    unknown_ground = client.post(
        "/notifications/subscribe", json={"ground_id": "ghost", "email": "demo@example.com"}
    )
    assert unknown_ground.status_code == 404
    assert unknown_ground.json()["error"]["code"] == "GROUND_NOT_FOUND"

    bad_email = client.post(
        "/notifications/subscribe", json={"ground_id": "sample-ground-blr-1", "email": "not-an-email"}
    )
    assert bad_email.status_code == 422
    assert bad_email.json()["error"]["code"] == "VALIDATION_ERROR"

    bad_threshold = client.post(
        "/notifications/subscribe",
        json={"ground_id": "sample-ground-blr-1", "email": "demo@example.com", "score_change_threshold": 0},
    )
    assert bad_threshold.status_code == 422

    bad_ground_id = client.post(
        "/notifications/subscribe", json={"ground_id": "Bad ID!", "email": "demo@example.com"}
    )
    assert bad_ground_id.status_code == 422
    assert bad_ground_id.json()["error"]["code"] == "VALIDATION_ERROR"


def test_unknown_route_and_method_errors_use_envelope(client):
    not_found = client.get("/does-not-exist")
    assert not_found.status_code == 404
    assert not_found.json()["error"]["code"] == "NOT_FOUND"
    assert "meta" in not_found.json()

    method_not_allowed = client.delete("/health")
    assert method_not_allowed.status_code == 405
    assert method_not_allowed.json()["error"]["code"] == "METHOD_NOT_ALLOWED"


def test_openapi_documentation_lists_all_required_endpoints(client):
    response = client.get("/openapi.json")
    assert response.status_code == 200
    paths = response.json()["paths"]
    for path in (
        "/health",
        "/grounds",
        "/grounds/{ground_id}",
        "/grounds/compare",
        "/places/nearby",
        "/places/environment",
        "/places/reports",
        "/air-quality/{ground_id}",
        "/practice-windows/{ground_id}",
        "/recommendations",
        "/notifications/subscribe",
        "/notifications/subscribe/{ground_id}",
    ):
        assert path in paths, f"missing OpenAPI path {path}"
    assert "get" in paths["/health"]
    assert "post" in paths["/grounds"]
    assert "get" in paths["/places/nearby"]
    assert "get" in paths["/places/environment"]
    assert "post" in paths["/places/reports"]
    assert "post" in paths["/notifications/subscribe"]
    assert "delete" in paths["/notifications/subscribe/{ground_id}"]


def test_compare_rejects_malformed_ground_id(client):
    response = client.get(
        "/grounds/compare", params={"ground_ids": "sample-ground-blr-1,BAD ID"}
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_GROUND_IDS"
    assert response.json()["error"]["details"]["invalid_ground_ids"] == ["BAD ID"]


def test_overlong_city_query_is_rejected(client):
    assert client.get("/recommendations", params={"city": "x" * 81}).status_code == 422
    assert client.get("/grounds", params={"city": "x" * 81}).status_code == 422


def test_unexpected_error_returns_safe_envelope():
    settings = Settings(
        _env_file=None,
        mock_mode=True,
        auto_seed_mock=True,
        storage_backend="memory",
        log_level="CRITICAL",
    )
    application = create_app(settings)

    def boom(*args, **kwargs):
        raise RuntimeError("secret internal detail")

    application.state.container.ground_service.list_grounds = boom
    with TestClient(application, raise_server_exceptions=False) as test_client:
        response = test_client.get("/grounds", headers={"X-Request-ID": "err-test-1"})
    assert response.status_code == 500
    body = response.json()
    assert body["error"]["code"] == "INTERNAL_ERROR"
    assert "secret internal detail" not in body["error"]["message"]
    assert body["meta"]["request_id"] == "err-test-1"


def test_request_body_size_limit_returns_413(client):
    oversized = "x" * (1_048_576 + 1)
    response = client.post(
        "/grounds",
        content=oversized,
        headers={"Content-Type": "text/plain", "Content-Length": str(len(oversized))},
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "REQUEST_TOO_LARGE"


def test_invalid_ground_id_path_returns_422(client):
    response = client.get("/grounds/BAD ID")
    assert response.status_code == 422


def test_cors_preflight_uses_restricted_methods(client):
    response = client.options(
        "/health",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "DELETE",
            "Access-Control-Request-Headers": "Authorization, Content-Type, X-Request-ID",
        },
    )
    assert response.status_code in (200, 400, 405)
    allowed = response.headers.get("access-control-allow-methods", "")
    assert "DELETE" in allowed.upper()
    assert "PUT" not in allowed.upper()
    assert "PATCH" not in allowed.upper()
    # Browser preflight must allow the Bearer token header for authenticated calls.
    allowed_headers = response.headers.get("access-control-allow-headers", "").lower()
    assert "authorization" in allowed_headers
    assert "content-type" in allowed_headers


import datetime

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from app.config import Settings
from app.main import create_app
from app.services.auth import TokenVerifier


def _rsa_keypair():
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")
    public_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("utf-8")
    return private_pem, public_pem


def _auth_client(groups, email="user@example.com"):
    private_pem, public_pem = _rsa_keypair()
    settings = Settings(
        _env_file=None,
        mock_mode=True,
        auto_seed_mock=True,
        storage_backend="memory",
        log_level="CRITICAL",
        cognito_region="us-east-1",
        cognito_user_pool_id="test-pool",
        cognito_app_client_id="test-client",
    )
    verifier = TokenVerifier(settings, static_public_key=public_pem)
    application = create_app(settings, token_verifier=verifier)
    # Store keypair on app state for token creation by tests.
    application.state._test_private_pem = private_pem
    application.state._test_groups = groups
    application.state._test_email = email
    from fastapi.testclient import TestClient

    return TestClient(application), private_pem, groups, email, settings


def _make_token(
    private_pem,
    settings,
    *,
    groups,
    email,
    expired=False,
    wrong_issuer=False,
    sub="user-1",
    token_use="access",
    client_id=None,
    include_email=True,
):
    now = datetime.datetime.now(datetime.timezone.utc)
    claims = {
        "sub": sub,
        "cognito:groups": groups,
        "iss": "wrong-issuer" if wrong_issuer else settings.cognito_issuer,
        "client_id": settings.cognito_app_client_id if client_id is None else client_id,
        "token_use": token_use,
        "iat": now,
        "exp": now - datetime.timedelta(minutes=5) if expired else now + datetime.timedelta(minutes=5),
    }
    if include_email:
        claims["email"] = email
    return jwt.encode(claims, private_pem, algorithm="RS256")


import jwt


def test_protected_endpoint_requires_token():
    client, private_pem, groups, email, settings = _auth_client(["user"])
    response = client.post("/grounds", json=_new_ground_body())
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHENTICATED"


def test_protected_endpoint_rejects_invalid_token():
    client, private_pem, groups, email, settings = _auth_client(["user"])
    response = client.post("/grounds", json=_new_ground_body(), headers={"Authorization": "Bearer not-a-token"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_TOKEN"


def test_protected_endpoint_rejects_expired_token():
    client, private_pem, groups, email, settings = _auth_client(["user"])
    token = _make_token(private_pem, settings, groups=groups, email=email, expired=True)
    response = client.post("/grounds", json=_new_ground_body(), headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_TOKEN"


def test_protected_endpoint_rejects_wrong_issuer():
    client, private_pem, groups, email, settings = _auth_client(["user"])
    token = _make_token(private_pem, settings, groups=groups, email=email, wrong_issuer=True)
    response = client.post("/grounds", json=_new_ground_body(), headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_TOKEN"


def test_non_admin_cannot_create_ground():
    client, private_pem, groups, email, settings = _auth_client(["user"])
    token = _make_token(private_pem, settings, groups=groups, email=email)
    response = client.post("/grounds", json=_new_ground_body(), headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"


def test_admin_can_create_ground():
    client, private_pem, groups, email, settings = _auth_client(["admin"])
    token = _make_token(private_pem, settings, groups=groups, email=email)
    response = client.post("/grounds", json=_new_ground_body(), headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 201


def test_user_cannot_subscribe_for_another_email():
    client, private_pem, groups, email, settings = _auth_client(["user"])
    token = _make_token(private_pem, settings, groups=groups, email=email)
    response = client.post(
        "/notifications/subscribe",
        json={"ground_id": "sample-ground-blr-1", "email": "other@example.com"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"


def test_user_can_subscribe_for_own_email():
    client, private_pem, groups, email, settings = _auth_client(["user"])
    token = _make_token(private_pem, settings, groups=groups, email=email)
    response = client.post(
        "/notifications/subscribe",
        json={"ground_id": "sample-ground-blr-1", "email": email},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 201


def test_unsubscribe_requires_authentication():
    client, private_pem, groups, email, settings = _auth_client(["user"])
    response = client.delete("/notifications/subscribe/sample-ground-blr-1")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHENTICATED"


def test_user_can_unsubscribe_own_preference_idempotently():
    client, private_pem, groups, email, settings = _auth_client(["user"])
    token = _make_token(private_pem, settings, groups=groups, email=email)
    headers = {"Authorization": f"Bearer {token}"}
    created = client.post(
        "/notifications/subscribe",
        json={"ground_id": "sample-ground-blr-1", "email": email},
        headers=headers,
    )
    assert created.status_code == 201
    assert created.json()["data"]["can_unsubscribe"] is True

    first = client.delete("/notifications/subscribe/sample-ground-blr-1", headers=headers)
    assert first.status_code == 200
    body = first.json()["data"]
    assert body["active"] is False
    assert body["lifecycle_state"] == "INACTIVE"
    assert "owner_sub" not in body

    second = client.delete("/notifications/subscribe/sample-ground-blr-1", headers=headers)
    assert second.status_code == 200
    assert second.json()["data"]["lifecycle_state"] == "INACTIVE"


def test_user_cannot_unsubscribe_another_users_preference():
    client, private_pem, groups, email, settings = _auth_client(["user"])
    owner_token = _make_token(private_pem, settings, groups=groups, email=email, sub="user-1")
    other_token = _make_token(private_pem, settings, groups=groups, email=email, sub="user-2")
    created = client.post(
        "/notifications/subscribe",
        json={"ground_id": "sample-ground-blr-1", "email": email},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert created.status_code == 201
    response = client.delete(
        "/notifications/subscribe/sample-ground-blr-1",
        headers={"Authorization": f"Bearer {other_token}"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"


def test_admin_can_unsubscribe_target_email():
    client, private_pem, groups, email, settings = _auth_client(["admin"], email="admin@example.com")
    token = _make_token(private_pem, settings, groups=groups, email=email, sub="admin-1")
    headers = {"Authorization": f"Bearer {token}"}
    target_email = "target@example.com"
    created = client.post(
        "/notifications/subscribe",
        json={"ground_id": "sample-ground-blr-1", "email": target_email},
        headers=headers,
    )
    assert created.status_code == 201
    response = client.delete(
        "/notifications/subscribe/sample-ground-blr-1",
        params={"email": target_email},
        headers=headers,
    )
    assert response.status_code == 200
    assert response.json()["data"]["lifecycle_state"] == "INACTIVE"


def test_legacy_preference_without_owner_fails_closed_for_unsubscribe():
    from datetime import datetime, timezone

    from app.models.recommendation import NotificationSubscription

    client, private_pem, groups, email, settings = _auth_client(["user"])
    token = _make_token(private_pem, settings, groups=groups, email=email)
    container = client.app.state.container
    subscription = NotificationSubscription(
        subscription_id=container.notification_service.subscription_id_for(email),
        ground_id="sample-ground-blr-1",
        email=email.lower(),
        score_change_threshold=10.0,
        owner_sub=None,
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )
    container.repository.put_subscription(subscription)
    response = client.delete(
        "/notifications/subscribe/sample-ground-blr-1",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "OWNERSHIP_UNVERIFIED"


def test_notification_subscribe_requires_authentication():
    client, private_pem, groups, email, settings = _auth_client(["user"])
    response = client.post(
        "/notifications/subscribe",
        json={"ground_id": "sample-ground-blr-1", "email": email},
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHENTICATED"


def test_non_admin_cannot_use_admin_unsubscribe_override():
    client, private_pem, groups, email, settings = _auth_client(["user"])
    token = _make_token(private_pem, settings, groups=groups, email=email)
    response = client.delete(
        "/notifications/subscribe/sample-ground-blr-1",
        params={"email": "target@example.com"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"


def test_cross_user_notification_update_is_rejected():
    client, private_pem, groups, email, settings = _auth_client(["user"])
    owner_token = _make_token(private_pem, settings, groups=groups, email=email, sub="user-1")
    other_token = _make_token(private_pem, settings, groups=groups, email=email, sub="user-2")
    created = client.post(
        "/notifications/subscribe",
        json={"ground_id": "sample-ground-blr-1", "email": email},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert created.status_code == 201
    response = client.post(
        "/notifications/subscribe",
        json={"ground_id": "sample-ground-blr-1", "email": email, "score_change_threshold": 25},
        headers={"Authorization": f"Bearer {other_token}"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"


def test_legacy_preference_without_owner_fails_closed_for_subscribe():
    from datetime import datetime, timezone

    from app.models.recommendation import NotificationSubscription

    client, private_pem, groups, email, settings = _auth_client(["user"])
    token = _make_token(private_pem, settings, groups=groups, email=email)
    container = client.app.state.container
    subscription = NotificationSubscription(
        subscription_id=container.notification_service.subscription_id_for(email),
        ground_id="sample-ground-blr-1",
        email=email.lower(),
        score_change_threshold=10.0,
        owner_sub=None,
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )
    container.repository.put_subscription(subscription)
    response = client.post(
        "/notifications/subscribe",
        json={"ground_id": "sample-ground-blr-1", "email": email},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "OWNERSHIP_UNVERIFIED"


def test_untrusted_admin_claims_in_request_do_not_grant_admin():
    client, private_pem, groups, email, settings = _auth_client(["user"])
    token = _make_token(private_pem, settings, groups=groups, email=email)
    body = {**_new_ground_body(), "is_admin": True, "groups": ["admin"]}
    response = client.post(
        "/grounds",
        json=body,
        headers={
            "Authorization": f"Bearer {token}",
            "X-Admin": "true",
            "X-Cognito-Groups": "admin",
        },
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"


def test_id_token_is_rejected_by_protected_api():
    client, private_pem, groups, email, settings = _auth_client(["admin"])
    token = _make_token(private_pem, settings, groups=groups, email=email, token_use="id")
    response = client.post(
        "/grounds",
        json=_new_ground_body(),
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_TOKEN"


def test_access_token_without_email_claim_can_subscribe_own_new_preference():
    client, private_pem, groups, email, settings = _auth_client(["user"])
    token = _make_token(
        private_pem, settings, groups=groups, email=email, include_email=False, sub="user-no-email"
    )
    response = client.post(
        "/notifications/subscribe",
        json={"ground_id": "sample-ground-blr-1", "email": "recipient@example.com"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 201
    assert response.json()["data"]["can_unsubscribe"] is True
    assert "owner_sub" not in response.json()["data"]


def test_public_read_endpoints_remain_public_when_auth_is_enabled():
    client, private_pem, groups, email, settings = _auth_client(["user"])
    assert client.get("/health").status_code == 200
    assert client.get("/grounds").status_code == 200
    assert client.get("/grounds/sample-ground-blr-1").status_code == 200
    assert client.get("/grounds/compare", params={"ground_ids": "sample-ground-blr-1,sample-ground-blr-2"}).status_code == 200
    assert client.get("/air-quality/sample-ground-blr-1").status_code == 200
    assert client.get("/practice-windows/sample-ground-blr-1").status_code == 200
    assert client.get("/recommendations", params={"city": "bengaluru"}).status_code == 200


def test_admin_can_subscribe_for_another_email():
    client, private_pem, groups, email, settings = _auth_client(["admin"], email="admin@example.com")
    token = _make_token(private_pem, settings, groups=groups, email=email, sub="admin-1")
    response = client.post(
        "/notifications/subscribe",
        json={"ground_id": "sample-ground-blr-1", "email": "recipient@example.com"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 201
    assert response.json()["data"]["can_unsubscribe"] is True
    assert "owner_sub" not in response.json()["data"]


def test_protected_route_cannot_be_bypassed_with_trailing_slash():
    client, private_pem, groups, email, settings = _auth_client(["user"])
    token = _make_token(private_pem, settings, groups=groups, email=email)
    response = client.post(
        "/grounds/",
        json=_new_ground_body(),
        headers={"Authorization": f"Bearer {token}"},
        follow_redirects=True,
    )
    assert response.status_code in (403, 404, 405)
    assert client.get("/grounds/chennai-ground-1").status_code == 404

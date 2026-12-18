from __future__ import annotations

import httpx
from fastapi.testclient import TestClient

from app.config import Settings
from app.container import build_container
from app.main import create_app
from app.models.discovery import DiscoveredGround, VerificationStatus
from app.utils.datetime_utils import utc_now


def _client():
    settings = Settings(_env_file=None, mock_mode=True, auto_seed_mock=False, storage_backend="memory", log_level="CRITICAL")
    container = build_container(settings)
    # seed a discovered record
    record = DiscoveredGround(
        discovery_id="osm-node-1",
        name="Test Ground",
        latitude=17.385,
        longitude=78.4867,
        classification="likely_cricket",
        discovered_at=utc_now(),
    )
    container.repository.put_discovered_ground(record)
    return TestClient(create_app(settings, container=container)), settings


def test_public_discovered_hides_notes():
    client, _ = _client()
    r = client.get("/grounds/discovered")
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["count"] == 1
    assert "verification_notes" not in data["facilities"][0]


def test_admin_requires_auth_in_deployed_mode():
    settings = Settings(_env_file=None, mock_mode=False, auto_seed_mock=False, storage_backend="memory", log_level="CRITICAL", deployment_target="aws", app_env="prod", cognito_user_pool_id="pool", cognito_app_client_id="client")
    container = build_container(settings)
    from fastapi.testclient import TestClient
    from app.main import create_app
    c = TestClient(create_app(settings, container=container))
    r = c.get("/admin/grounds/discovered")
    assert r.status_code == 401


def test_verify_and_register_flow():
    client, _ = _client()
    # local mode auth disabled -> admin allowed
    r = client.post("/admin/grounds/discovered/osm-node-1/verify", json={"notes": "ok"})
    assert r.status_code == 200
    assert r.json()["data"]["verification_status"] == "verified"
    r2 = client.post(
        "/admin/grounds/discovered/osm-node-1/register",
        json={"ground_name": "Test Ground", "city": "Hyderabad", "latitude": 17.385, "longitude": 78.4867, "address": "Somewhere"},
    )
    assert r2.status_code == 201
    assert r2.json()["data"]["ground_id"]


def test_invalid_transition_rejected():
    client, _ = _client()
    # reject first
    client.post("/admin/grounds/discovered/osm-node-1/reject", json={})
    r = client.post("/admin/grounds/discovered/osm-node-1/verify", json={})
    assert r.status_code == 400
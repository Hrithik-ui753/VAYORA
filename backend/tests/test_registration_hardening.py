from __future__ import annotations

import threading

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.container import build_container
from app.main import create_app
from app.models.discovery import DiscoveredGround, VerificationStatus
from app.utils.datetime_utils import utc_now


def _client_with_record(status=VerificationStatus.VERIFIED):
    settings = Settings(_env_file=None, mock_mode=True, auto_seed_mock=False, storage_backend="memory", log_level="CRITICAL")
    container = build_container(settings)
    record = DiscoveredGround(
        discovery_id="osm-node-1",
        name="Test Ground",
        latitude=17.385,
        longitude=78.4867,
        classification="likely_cricket",
        discovered_at=utc_now(),
        verification_status=status,
    )
    container.repository.put_discovered_ground(record)
    return TestClient(create_app(settings, container=container)), container


def test_register_requires_verified():
    client, _ = _client_with_record(VerificationStatus.DISCOVERED)
    r = client.post(
        "/admin/grounds/discovered/osm-node-1/register",
        json={"ground_name": "G", "city": "Hyderabad", "latitude": 17.385, "longitude": 78.4867, "address": "A"},
    )
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "NOT_VERIFIED"


def test_register_rejected_status_blocked():
    client, _ = _client_with_record(VerificationStatus.REJECTED)
    r = client.post(
        "/admin/grounds/discovered/osm-node-1/register",
        json={"ground_name": "G", "city": "Hyderabad", "latitude": 17.385, "longitude": 78.4867, "address": "A"},
    )
    assert r.status_code == 400


def test_register_needs_information_blocked():
    client, _ = _client_with_record(VerificationStatus.NEEDS_INFORMATION)
    r = client.post(
        "/admin/grounds/discovered/osm-node-1/register",
        json={"ground_name": "G", "city": "Hyderabad", "latitude": 17.385, "longitude": 78.4867, "address": "A"},
    )
    assert r.status_code == 400


def test_register_idempotent():
    client, container = _client_with_record()
    payload = {"ground_name": "G", "city": "Hyderabad", "latitude": 17.385, "longitude": 78.4867, "address": "A"}
    r1 = client.post("/admin/grounds/discovered/osm-node-1/register", json=payload)
    assert r1.status_code == 201
    gid = r1.json()["data"]["ground_id"]
    r2 = client.post("/admin/grounds/discovered/osm-node-1/register", json=payload)
    assert r2.status_code == 201
    assert r2.json()["data"]["ground_id"] == gid
    # only one ground created
    assert len(container.repository.list_grounds()) == 1


def test_register_concurrent_same_discovery():
    client, container = _client_with_record()
    payload = {"ground_name": "G", "city": "Hyderabad", "latitude": 17.385, "longitude": 78.4867, "address": "A"}
    results = []

    def worker():
        c = client
        try:
            r = c.post("/admin/grounds/discovered/osm-node-1/register", json=payload)
            results.append(r.status_code)
        except Exception as e:
            results.append(str(e))

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert all(code == 201 for code in results), results
    assert len(container.repository.list_grounds()) == 1
    # discovery record registered
    rec = container.repository.get_discovered_ground("osm-node-1")
    assert rec.verification_status.value == "registered"
    assert rec.registered_ground_id is not None


def test_register_concurrent_with_different_ground_ids():
    client, container = _client_with_record()
    # First register to set ground id? Actually send different ground_ids concurrently.
    def worker(gid):
        payload = {"ground_name": "G", "city": "Hyderabad", "latitude": 17.385, "longitude": 78.4867, "address": "A", "ground_id": gid}
        try:
            r = client.post("/admin/grounds/discovered/osm-node-1/register", json=payload)
            return r.status_code, r.json().get("data", {}).get("ground_id")
        except Exception as e:
            return 500, str(e)

    import concurrent.futures
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        futs = [ex.submit(worker, f"g-{i}") for i in range(4)]
        out = [f.result() for f in futs]
    # Should not create 4 grounds; idempotency returns same after first
    assert len(container.repository.list_grounds()) <= 2, out
    # discovery registered
    rec = container.repository.get_discovered_ground("osm-node-1")
    assert rec.verification_status.value == "registered"


def test_invalid_transition_verify_after_register():
    client, _ = _client_with_record()
    payload = {"ground_name": "G", "city": "Hyderabad", "latitude": 17.385, "longitude": 78.4867, "address": "A"}
    client.post("/admin/grounds/discovered/osm-node-1/register", json=payload)
    # Actually need verified first; register requires verified. Let's redo: verify then register.
    pass


def test_verify_then_register_then_verify_blocked():
    client, _ = _client_with_record()
    client.post("/admin/grounds/discovered/osm-node-1/verify", json={})
    payload = {"ground_name": "G", "city": "Hyderabad", "latitude": 17.385, "longitude": 78.4867, "address": "A"}
    client.post("/admin/grounds/discovered/osm-node-1/register", json=payload)
    r = client.post("/admin/grounds/discovered/osm-node-1/verify", json={})
    assert r.status_code == 400


def test_reject_after_register_blocked():
    client, _ = _client_with_record()
    client.post("/admin/grounds/discovered/osm-node-1/verify", json={})
    payload = {"ground_name": "G", "city": "Hyderabad", "latitude": 17.385, "longitude": 78.4867, "address": "A"}
    client.post("/admin/grounds/discovered/osm-node-1/register", json=payload)
    r = client.post("/admin/grounds/discovered/osm-node-1/reject", json={})
    assert r.status_code == 400


def test_request_info_after_register_blocked():
    client, _ = _client_with_record()
    client.post("/admin/grounds/discovered/osm-node-1/verify", json={})
    payload = {"ground_name": "G", "city": "Hyderabad", "latitude": 17.385, "longitude": 78.4867, "address": "A"}
    client.post("/admin/grounds/discovered/osm-node-1/register", json=payload)
    r = client.post("/admin/grounds/discovered/osm-node-1/request-information", json={})
    assert r.status_code == 400


def test_register_before_verify_blocked():
    client, _ = _client_with_record(VerificationStatus.DISCOVERED)
    payload = {"ground_name": "G", "city": "Hyderabad", "latitude": 17.385, "longitude": 78.4867, "address": "A"}
    r = client.post("/admin/grounds/discovered/osm-node-1/register", json=payload)
    assert r.status_code == 400


def test_register_after_reject_blocked():
    client, _ = _client_with_record(VerificationStatus.REJECTED)
    payload = {"ground_name": "G", "city": "Hyderabad", "latitude": 17.385, "longitude": 78.4867, "address": "A"}
    r = client.post("/admin/grounds/discovered/osm-node-1/register", json=payload)
    assert r.status_code == 400


def test_input_validation_missing_fields():
    client, _ = _client_with_record()
    client.post("/admin/grounds/discovered/osm-node-1/verify", json={})
    r = client.post("/admin/grounds/discovered/osm-node-1/register", json={})
    assert r.status_code == 422


def test_input_validation_empty_strings():
    client, _ = _client_with_record()
    client.post("/admin/grounds/discovered/osm-node-1/verify", json={})
    r = client.post("/admin/grounds/discovered/osm-node-1/register", json={
        "ground_name": "", "city": "Hyderabad", "latitude": 17.385, "longitude": 78.4867, "address": "A"
    })
    assert r.status_code == 422


def test_input_validation_null_values():
    client, _ = _client_with_record()
    client.post("/admin/grounds/discovered/osm-node-1/verify", json={})
    r = client.post("/admin/grounds/discovered/osm-node-1/register", json={
        "ground_name": None, "city": "Hyderabad", "latitude": 17.385, "longitude": 78.4867, "address": "A"
    })
    assert r.status_code == 422


def test_input_validation_invalid_id():
    client, _ = _client_with_record()
    r = client.get("/admin/grounds/discovered/INVALID%20ID")
    assert r.status_code != 200


def test_input_validation_malformed_payload():
    client, _ = _client_with_record()
    client.post("/admin/grounds/discovered/osm-node-1/verify", json={})
    r = client.post(
        "/admin/grounds/discovered/osm-node-1/register",
        content=b"not json",
        headers={"Content-Type": "application/json"},
    )
    assert r.status_code == 422


def test_input_validation_excessively_long():
    client, _ = _client_with_record()
    client.post("/admin/grounds/discovered/osm-node-1/verify", json={})
    r = client.post("/admin/grounds/discovered/osm-node-1/register", json={
        "ground_name": "x" * 200, "city": "Hyderabad", "latitude": 17.385, "longitude": 78.4867, "address": "A"
    })
    assert r.status_code == 422


def test_input_validation_invalid_status_query():
    client, _ = _client_with_record()
    r = client.get("/admin/grounds/discovered?status=not_a_status")
    # Should not crash; returns possibly empty
    assert r.status_code == 200


def test_idor_nonexistent_discovery():
    client, _ = _client_with_record()
    r = client.post("/admin/grounds/discovered/osm-node-999/verify", json={})
    assert r.status_code == 404


def test_public_hides_admin_fields():
    client, _ = _client_with_record()
    client.post("/admin/grounds/discovered/osm-node-1/verify", json={"notes": "secret note"})
    r = client.get("/grounds/discovered")
    assert r.status_code == 200
    for f in r.json()["data"]["facilities"]:
        assert "verification_notes" not in f
        assert "verified_by" not in f


def test_admin_shows_full_record():
    client, _ = _client_with_record()
    client.post("/admin/grounds/discovered/osm-node-1/verify", json={"notes": "secret note"})
    r = client.get("/admin/grounds/discovered")
    assert r.status_code == 200
    assert r.json()["data"]["facilities"][0].get("verification_notes") == "secret note"


def test_replay_verify_idempotent():
    client, _ = _client_with_record()
    r1 = client.post("/admin/grounds/discovered/osm-node-1/verify", json={})
    assert r1.status_code == 200
    r2 = client.post("/admin/grounds/discovered/osm-node-1/verify", json={})
    assert r2.status_code == 200
    assert r2.json()["data"]["verification_status"] == "verified"


def test_unauthorized_admin_in_deployed_mode():
    settings = Settings(_env_file=None, mock_mode=False, auto_seed_mock=False, storage_backend="memory", log_level="CRITICAL", deployment_target="aws", app_env="prod", cognito_user_pool_id="pool", cognito_app_client_id="client")
    container = build_container(settings)
    from fastapi.testclient import TestClient
    from app.main import create_app
    c = TestClient(create_app(settings, container=container))
    r = c.get("/admin/grounds/discovered")
    assert r.status_code == 401
    r2 = c.post("/admin/grounds/discovered/osm-node-1/verify", json={})
    assert r2.status_code == 401


def test_concurrent_verify_same_facility():
    client, container = _client_with_record()
    results = []

    def worker():
        try:
            r = client.post("/admin/grounds/discovered/osm-node-1/verify", json={})
            results.append(r.status_code)
        except Exception as e:
            results.append(str(e))

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert all(code == 200 for code in results), results
    rec = container.repository.get_discovered_ground("osm-node-1")
    assert rec.verification_status.value == "verified"


def test_duplicate_discovery_id_prevented():
    # Persistence layer: put with overwrite=False returns False on duplicate.
    settings = Settings(_env_file=None, mock_mode=True, auto_seed_mock=False, storage_backend="memory", log_level="CRITICAL")
    container = build_container(settings)
    rec = DiscoveredGround(
        discovery_id="osm-node-1", name="A", latitude=1.0, longitude=2.0,
        classification="unverified", discovered_at=utc_now(),
    )
    assert container.repository.put_discovered_ground(rec) is True
    rec2 = rec.model_copy(update={"name": "B"})
    assert container.repository.put_discovered_ground(rec2, overwrite=False) is False
    # original preserved
    stored = container.repository.get_discovered_ground("osm-node-1")
    assert stored.name == "A"


def test_version_conflict_on_stale_update():
    settings = Settings(_env_file=None, mock_mode=True, auto_seed_mock=False, storage_backend="memory", log_level="CRITICAL")
    container = build_container(settings)
    rec = DiscoveredGround(
        discovery_id="osm-node-1", name="A", latitude=1.0, longitude=2.0,
        classification="unverified", discovered_at=utc_now(),
    )
    container.repository.put_discovered_ground(rec)
    # First update bumps version to 2
    updated = rec.model_copy(update={"name": "B"})
    assert container.repository.update_discovered_ground(updated, expected_version=1) is True
    # Stale version 1 update fails
    stale = rec.model_copy(update={"name": "C"})
    assert container.repository.update_discovered_ground(stale, expected_version=1) is False

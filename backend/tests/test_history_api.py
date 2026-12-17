"""API tests for GET /air-quality/{ground_id}/history (local in-memory app)."""

from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.container import build_container
from app.main import create_app
from app.repositories.memory_repository import InMemoryRepository
from app.utils.datetime_utils import parse_iso
from tests.conftest import FIXED_NOW, make_ground, make_observed, make_series


@pytest.fixture
def history_client():
    settings = Settings(
        _env_file=None,
        mock_mode=True,
        auto_seed_mock=False,
        storage_backend="memory",
        log_level="CRITICAL",
    )
    repo = InMemoryRepository()
    container = build_container(
        settings,
        repository=repo,
        forecast_provider=None,
        observed_provider=None,
        publisher=None,
        now_fn=lambda: FIXED_NOW,
    )
    ground = make_ground("g1")
    repo.put_ground(ground)
    for offset, aqi in ((-2, 80.0), (-1, 100.0), (0, 140.0)):
        observed_at = FIXED_NOW + timedelta(hours=offset)
        repo.put_observed(
            make_observed(
                ground,
                aqi=aqi,
                observed_at=observed_at,
                fetched_at=observed_at,
            )
        )
    run1 = FIXED_NOW - timedelta(hours=2)
    repo.put_forecast_series(
        make_series(
            ground,
            start=FIXED_NOW - timedelta(hours=2),
            hours=3,
            fetched_at=run1,
            pm2_5=10.0,
        ),
        expires_at=1790000000,
    )
    run2 = FIXED_NOW - timedelta(hours=1)
    repo.put_forecast_series(
        make_series(
            ground,
            start=FIXED_NOW - timedelta(hours=1),
            hours=4,
            fetched_at=run2,
            pm2_5=lambda index: 20.0 + index,
            ozone=lambda index: None if index == 0 else 50.0,
        ),
        expires_at=1790000000,
    )
    application = create_app(settings, container=container)
    with TestClient(application) as client:
        yield client, repo


def test_history_returns_separate_observation_and_forecast_sections(history_client):
    client, _ = history_client
    response = client.get("/air-quality/g1/history")
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"data", "meta"}
    assert body["meta"]["data_mode"] == "mock"
    data = body["data"]
    assert data["ground"]["ground_id"] == "g1"
    assert data["query"]["limit"] == 50
    assert data["query"]["start"] is None and data["query"]["end"] is None
    assert data["query"]["start_inclusive"] is True
    assert data["query"]["end_exclusive"] is True

    observations = data["observations"]
    assert observations["kind"] == "observed"
    assert observations["count"] == 3
    assert "Indian CPCB AQI" in observations["scale"]
    assert [parse_iso(item["observed_at"]) for item in observations["records"]] == [
        FIXED_NOW - timedelta(hours=2),
        FIXED_NOW - timedelta(hours=1),
        FIXED_NOW,
    ]
    obs_record = observations["records"][0]
    for key in (
        "source",
        "source_type",
        "fetched_at",
        "observed_at",
        "validation_status",
        "warnings",
        "is_stale",
        "effective_status",
        "data_age_minutes",
        "units",
        "cpcb_aqi",
        "pollutant_subindices",
    ):
        assert key in obs_record, f"missing observation field {key}"
    assert obs_record["source_type"] == "observed"
    assert obs_record["effective_status"] == "valid"
    assert obs_record["is_stale"] is False
    assert obs_record["units"]["cpcb_aqi"].startswith("CPCB AQI")
    assert "pm2_5" not in obs_record
    assert obs_record["cpcb_aqi"] == 80.0

    forecasts = data["forecast_snapshots"]
    assert forecasts["kind"] == "forecast_snapshot"
    assert forecasts["count"] == 7
    assert "not observed readings" in forecasts["note"].lower()
    assert "actual outcomes" in forecasts["note"].lower()
    first_snapshot = forecasts["records"][0]
    assert "cpcb_aqi" not in first_snapshot
    assert "pollutant_subindices" not in first_snapshot
    for key in (
        "source",
        "source_type",
        "fetched_at",
        "forecast_at",
        "forecast_run_at",
        "validation_status",
        "warnings",
        "is_stale",
        "effective_status",
        "units",
        "model_metadata",
        "pm2_5",
        "pm10",
        "ozone",
        "nitrogen_dioxide",
        "is_mock",
    ):
        assert key in first_snapshot, f"missing forecast snapshot field {key}"
    assert first_snapshot["source_type"] == "modelled_forecast"
    assert first_snapshot["units"]["pm2_5"] == "µg/m³"
    assert first_snapshot["kind"] == "forecast_snapshot"
    # A forecast snapshot must never carry an observed AQI value.
    assert "cpcb_aqi" not in first_snapshot
    assert "pollutant_subindices" not in first_snapshot

    # Missing ozone in the first slot of run2 stays null, not zero.
    missing = next(
        item
        for item in forecasts["records"]
        if item["forecast_run_at"] == item["fetched_at"]
        and parse_iso(item["forecast_run_at"]) == FIXED_NOW - timedelta(hours=1)
        and parse_iso(item["forecast_at"]) == FIXED_NOW - timedelta(hours=1)
    )
    assert missing["ozone"] is None
    assert missing["pm2_5"] == 20.0

    pagination = data["pagination"]
    assert pagination["limit"] == 50
    assert pagination["has_more"] is False
    assert pagination["next_cursor"] is None

    provenance = data["provenance"]
    assert provenance["observations"]["sources"] == ["test_cpcb_observed"]
    assert provenance["observations"]["source_types"] == ["observed"]
    assert provenance["forecast_snapshots"]["source_types"] == ["modelled_forecast"]
    assert len(provenance["forecast_snapshots"]["forecast_run_times"]) == 2

    freshness = data["freshness"]
    assert freshness["observation_stale_after_minutes"] == 360
    assert freshness["forecast_stale_after_minutes"] == 360
    assert freshness["observations"]["stale_count"] == 0
    assert freshness["forecast_snapshots"]["latest_forecast_run_at"] is not None
    assert freshness["observations"]["latest_observed_at"] is not None
    assert any("never mixed" in note.lower() for note in data["notes"])
    assert any("not be read as actual outcomes" in note.lower() for note in data["notes"])


def test_history_pagination_follows_combined_cursor(history_client):
    client, _ = history_client
    observations = []
    snapshots = []
    cursor = None
    pages = 0
    while True:
        params = {"limit": 2}
        if cursor is not None:
            params["cursor"] = cursor
        response = client.get("/air-quality/g1/history", params=params)
        assert response.status_code == 200
        data = response.json()["data"]
        assert data["observations"]["count"] <= 2
        assert data["forecast_snapshots"]["count"] <= 2
        observations.extend(data["observations"]["records"])
        snapshots.extend(data["forecast_snapshots"]["records"])
        pagination = data["pagination"]
        assert pagination["limit"] == 2
        cursor = pagination["next_cursor"]
        pages += 1
        if cursor is None:
            assert pagination["has_more"] is False
            break
        assert pagination["has_more"] is True
        assert isinstance(cursor, str)
        assert pages < 20
    assert pages >= 4
    assert len(observations) == 3
    assert len({item["observed_at"] for item in observations}) == 3
    assert len(snapshots) == 7
    assert len({(item["forecast_at"], item["forecast_run_at"]) for item in snapshots}) == 7
    assert [parse_iso(item["observed_at"]) for item in observations] == sorted(
        parse_iso(item["observed_at"]) for item in observations
    )
    assert [
        (parse_iso(item["forecast_at"]), parse_iso(item["forecast_run_at"]))
        for item in snapshots
    ] == sorted(
        (parse_iso(item["forecast_at"]), parse_iso(item["forecast_run_at"]))
        for item in snapshots
    )


def test_history_time_range_filtering_is_start_inclusive_end_exclusive(history_client):
    client, _ = history_client
    start = (FIXED_NOW - timedelta(hours=1)).isoformat().replace("+00:00", "Z")
    end = FIXED_NOW.isoformat().replace("+00:00", "Z")
    response = client.get(
        "/air-quality/g1/history", params={"start": start, "end": end, "limit": 50}
    )
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["observations"]["count"] == 1
    assert parse_iso(data["observations"]["records"][0]["observed_at"]) == FIXED_NOW - timedelta(
        hours=1
    )
    assert data["forecast_snapshots"]["count"] == 2
    assert all(
        FIXED_NOW - timedelta(hours=1)
        <= parse_iso(item["forecast_at"])
        < FIXED_NOW
        for item in data["forecast_snapshots"]["records"]
    )
    assert data["query"]["start"] == start
    assert data["query"]["end"] == end

    # Offset timestamps are accepted and converted to UTC.
    ist_start = "2026-12-16T10:30:00+05:30"  # == 05:00 UTC = FIXED_NOW - 1h
    ist_end = "2026-12-16T11:30:00+05:30"  # == 06:00 UTC
    ist_response = client.get(
        "/air-quality/g1/history", params={"start": ist_start, "end": ist_end}
    )
    assert ist_response.status_code == 200
    assert ist_response.json()["data"]["query"]["start"] == start
    assert ist_response.json()["data"]["query"]["end"] == end


def test_history_validation_errors_and_unknown_ground(history_client):
    client, _ = history_client

    bad_start = client.get("/air-quality/g1/history", params={"start": "not-a-date"})
    assert bad_start.status_code == 400
    assert bad_start.json()["error"]["code"] == "INVALID_TIMESTAMP"

    naive = client.get(
        "/air-quality/g1/history", params={"start": "2026-12-16T06:00:00"}
    )
    assert naive.status_code == 400
    assert naive.json()["error"]["code"] == "INVALID_TIMESTAMP"

    bad_range = client.get(
        "/air-quality/g1/history",
        params={
            "start": "2026-12-16T06:00:00Z",
            "end": "2026-12-16T05:00:00Z",
        },
    )
    assert bad_range.status_code == 400
    assert bad_range.json()["error"]["code"] == "INVALID_TIME_RANGE"

    equal_range = client.get(
        "/air-quality/g1/history",
        params={
            "start": "2026-12-16T06:00:00Z",
            "end": "2026-12-16T06:00:00Z",
        },
    )
    assert equal_range.status_code == 400
    assert equal_range.json()["error"]["code"] == "INVALID_TIME_RANGE"

    for limit in (0, -1, 201, "abc"):
        bad_limit = client.get("/air-quality/g1/history", params={"limit": limit})
        assert bad_limit.status_code == 422
        assert bad_limit.json()["error"]["code"] == "VALIDATION_ERROR"

    for cursor in ("bad-cursor", "e30", "eyJ2IjoxfQ"):
        bad_cursor = client.get("/air-quality/g1/history", params={"cursor": cursor})
        assert bad_cursor.status_code == 400
        assert bad_cursor.json()["error"]["code"] == "INVALID_CURSOR"

    unknown = client.get("/air-quality/missing-ground/history")
    assert unknown.status_code == 404
    assert unknown.json()["error"]["code"] == "GROUND_NOT_FOUND"
    assert set(unknown.json()) == {"error", "meta"}

    assert client.get("/air-quality/BAD ID/history").status_code == 422


def test_history_empty_ground_and_stale_records(history_client):
    client, repo = history_client
    empty_ground = make_ground("empty")
    repo.put_ground(empty_ground)
    response = client.get("/air-quality/empty/history")
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["observations"]["count"] == 0
    assert data["observations"]["records"] == []
    assert data["forecast_snapshots"]["count"] == 0
    assert data["forecast_snapshots"]["records"] == []
    assert data["pagination"]["has_more"] is False
    assert data["provenance"]["observations"]["sources"] == []
    assert data["freshness"]["observations"]["oldest_observed_at"] is None
    assert data["freshness"]["forecast_snapshots"]["stale_count"] == 0

    stale_ground = make_ground("stale-ground")
    repo.put_ground(stale_ground)
    old = FIXED_NOW - timedelta(hours=10)
    repo.put_observed(
        make_observed(stale_ground, aqi=120.0, observed_at=old, fetched_at=old)
    )
    repo.put_forecast_series(
        make_series(stale_ground, start=FIXED_NOW - timedelta(hours=10), hours=2, fetched_at=old),
        expires_at=1790000000,
    )
    stale_response = client.get("/air-quality/stale-ground/history")
    assert stale_response.status_code == 200
    stale_data = stale_response.json()["data"]
    obs_record = stale_data["observations"]["records"][0]
    assert obs_record["is_stale"] is True
    assert obs_record["effective_status"] == "stale"
    assert any("stale" in warning.lower() for warning in obs_record["warnings"])
    snap_record = stale_data["forecast_snapshots"]["records"][0]
    assert snap_record["is_stale"] is True
    assert snap_record["effective_status"] == "stale"
    assert stale_data["freshness"]["observations"]["stale_count"] == 1
    assert stale_data["freshness"]["forecast_snapshots"]["stale_count"] == 2


def test_history_endpoint_is_public_and_in_openapi(history_client):
    client, _ = history_client
    response = client.get("/openapi.json")
    assert response.status_code == 200
    paths = response.json()["paths"]
    assert "/air-quality/{ground_id}/history" in paths
    assert "get" in paths["/air-quality/{ground_id}/history"]
    params = {
        item["name"]
        for item in paths["/air-quality/{ground_id}/history"]["get"]["parameters"]
    }
    assert {"ground_id", "start", "end", "limit", "cursor"} <= params

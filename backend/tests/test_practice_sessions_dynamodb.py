"""DynamoDB persistence tests for Phase 6.2 practice sessions (moto only)."""

from __future__ import annotations

from datetime import timedelta

import boto3
import pytest
from fastapi.testclient import TestClient
from moto import mock_aws

from app.config import Settings
from app.container import build_container
from app.main import create_app
from app.models.practice_session import PracticeSession, practice_session_partition
from app.repositories.dynamodb_repository import DynamoDBRepository
from app.repositories.memory_repository import InMemoryRepository
from tests.conftest import FIXED_NOW, make_ground, make_series


def _create_table(resource, name: str, pk: str, sk: str | None = None, gsi: bool = False) -> None:
    key_schema = [{"AttributeName": pk, "KeyType": "HASH"}]
    attribute_definitions = [{"AttributeName": pk, "AttributeType": "S"}]
    if sk:
        key_schema.append({"AttributeName": sk, "KeyType": "RANGE"})
        attribute_definitions.append({"AttributeName": sk, "AttributeType": "S"})
    kwargs = dict(
        TableName=name,
        KeySchema=key_schema,
        AttributeDefinitions=attribute_definitions,
        BillingMode="PAY_PER_REQUEST",
    )
    if gsi:
        kwargs["AttributeDefinitions"].extend(
            [
                {"AttributeName": "city", "AttributeType": "S"},
                {"AttributeName": "record_type", "AttributeType": "S"},
            ]
        )
        kwargs["GlobalSecondaryIndexes"] = [
            {
                "IndexName": "city-index",
                "KeySchema": [{"AttributeName": "city", "KeyType": "HASH"}],
                "Projection": {"ProjectionType": "ALL"},
            },
            {
                "IndexName": "all-grounds-index",
                "KeySchema": [
                    {"AttributeName": "record_type", "KeyType": "HASH"},
                    {"AttributeName": "ground_id", "KeyType": "RANGE"},
                ],
                "Projection": {"ProjectionType": "ALL"},
            },
        ]
    resource.create_table(**kwargs)


def _settings(**overrides) -> Settings:
    values = dict(
        _env_file=None,
        mock_mode=True,
        storage_backend="dynamodb",
        auto_seed_mock=False,
        log_level="CRITICAL",
        grounds_table="test-grounds",
        forecasts_table="test-forecasts",
        observations_table="test-observations",
        recommendations_table="test-recommendations",
        notifications_table="test-notifications",
    )
    values.update(overrides)
    return Settings(**values)


@pytest.fixture
def dynamo_env():
    with mock_aws():
        resource = boto3.resource("dynamodb", region_name="ap-south-1")
        _create_table(resource, "test-grounds", "ground_id", gsi=True)
        _create_table(resource, "test-forecasts", "ground_id", "forecast_at")
        _create_table(resource, "test-observations", "ground_id", "observed_at")
        _create_table(resource, "test-recommendations", "recommendation_key", "computed_at")
        _create_table(resource, "test-notifications", "ground_id", "subscription_id")
        settings = _settings()
        repo = DynamoDBRepository(settings, resource=resource)
        ground = make_ground("g1", ground_name="Alpha Ground")
        repo.put_ground(ground)
        repo.put_forecast_series(
            make_series(ground, start=FIXED_NOW, hours=48, fetched_at=FIXED_NOW)
        )
        yield repo, resource, settings, ground


def _session(
    *,
    session_id: str = "ps_1111111111111111",
    owner_sub: str = "owner-a",
    planned_start=FIXED_NOW + timedelta(hours=2),
    version: int = 1,
    created_at=FIXED_NOW,
) -> PracticeSession:
    return PracticeSession(
        session_id=session_id,
        owner_sub=owner_sub,
        ground_id="g1",
        ground_name="Alpha Ground",
        planned_start=planned_start,
        planned_end=planned_start + timedelta(hours=2),
        original_planned_start=planned_start,
        original_planned_end=planned_start + timedelta(hours=2),
        duration_hours=2,
        practice_type="batting",
        status="planned",
        version=version,
        created_at=created_at,
        updated_at=created_at,
    )


def test_practice_session_crud_owner_partition_and_no_ttl(dynamo_env):
    repo, resource, _, _ = dynamo_env
    first = _session(session_id="ps_1111111111111111", owner_sub="owner-a")
    second = _session(
        session_id="ps_2222222222222222",
        owner_sub="owner-a",
        planned_start=FIXED_NOW + timedelta(hours=5),
    )
    third = _session(session_id="ps_3333333333333333", owner_sub="owner-b")

    assert repo.create_practice_session(first) is True
    assert repo.create_practice_session(first) is False  # duplicate conditional failure
    assert repo.create_practice_session(second) is True
    assert repo.create_practice_session(third) is True

    loaded = repo.get_practice_session("owner-a", first.session_id)
    assert loaded is not None
    assert loaded.owner_sub == "owner-a"
    assert loaded.planned_start == first.planned_start
    assert loaded.replan_history == []
    assert repo.get_practice_session("owner-b", first.session_id) is None
    assert repo.get_practice_session("owner-a", "ps_ffffffffffffffff") is None

    owner_a = repo.list_practice_sessions("owner-a")
    assert {item.session_id for item in owner_a} == {first.session_id, second.session_id}
    assert owner_a[0].session_id == second.session_id  # newest first
    assert [item.session_id for item in repo.list_practice_sessions("owner-b")] == [
        third.session_id
    ]
    assert repo.list_practice_sessions("owner-c") == []

    # Raw item reuses the recommendations table with owner-scoped partition/sort key and no TTL.
    table = resource.Table("test-recommendations")
    raw = table.scan()["Items"]
    assert len(raw) == 3
    by_session = {item["computed_at"]: item for item in raw}
    assert set(by_session) == {
        first.session_id,
        second.session_id,
        third.session_id,
    }
    assert by_session[first.session_id]["recommendation_key"] == practice_session_partition("owner-a")
    assert by_session[third.session_id]["recommendation_key"] == practice_session_partition("owner-b")
    assert all("expires_at" not in item for item in raw)


def test_practice_session_cas_update_and_duplicate_conflict(dynamo_env):
    repo, _, _, _ = dynamo_env
    session = _session()
    assert repo.create_practice_session(session) is True

    replacement_start = FIXED_NOW + timedelta(hours=6)
    updated = session.model_copy(
        update={
            "planned_start": replacement_start,
            "planned_end": replacement_start + timedelta(hours=2),
            "status": "replanned",
            "version": 2,
            "updated_at": FIXED_NOW,
            "last_replanned_at": FIXED_NOW,
        }
    )
    assert repo.update_practice_session(updated, expected_version=1) is True
    stored = repo.get_practice_session("owner-a", session.session_id)
    assert stored is not None
    assert stored.version == 2
    assert stored.status == "replanned"
    assert stored.planned_start == replacement_start
    assert stored.original_planned_start == session.original_planned_start

    # Stale or duplicate update against version 1 must fail without overwriting version 2.
    duplicate = updated.model_copy(
        update={"planned_start": FIXED_NOW + timedelta(hours=9), "version": 2}
    )
    assert repo.update_practice_session(duplicate, expected_version=1) is False
    assert repo.get_practice_session("owner-a", session.session_id).planned_start == replacement_start

    # Updating a missing session also fails closed.
    missing = _session(session_id="ps_9999999999999999")
    assert repo.update_practice_session(missing, expected_version=1) is False


def _api_flow(repo, settings) -> dict:
    container = build_container(settings, repository=repo, now_fn=lambda: FIXED_NOW)
    application = create_app(settings, container=container)
    with TestClient(application) as client:
        created = client.post(
            "/practice-sessions",
            json={
                "ground_id": "g1",
                "planned_start": (FIXED_NOW + timedelta(hours=2)).isoformat(),
                "duration_hours": 2,
                "practice_type": "batting",
            },
        )
        assert created.status_code == 201
        created_data = created.json()["data"]
        session_id = created_data["session"]["session_id"]
        evaluated = client.post(f"/practice-sessions/{session_id}/replan")
        assert evaluated.status_code == 200
        evaluation = evaluated.json()["data"]
        alternative = evaluation["alternatives"][0]
        confirmed = client.post(
            f"/practice-sessions/{session_id}/replan/confirm",
            json={
                "expected_version": 1,
                "replacement_start": alternative["start"],
                "alternative_window_id": alternative["alternative_id"],
                "reason": "Forecast changed.",
            },
        )
        assert confirmed.status_code == 200
        duplicate = client.post(
            f"/practice-sessions/{session_id}/replan/confirm",
            json={
                "expected_version": 1,
                "replacement_start": alternative["start"],
                "alternative_window_id": alternative["alternative_id"],
            },
        )
        assert duplicate.status_code == 409
        assert duplicate.json()["error"]["code"] == "SESSION_VERSION_CONFLICT"
        history = client.get(f"/practice-sessions/{session_id}/replan-history").json()["data"]
        detail = client.get(f"/practice-sessions/{session_id}").json()["data"]
        return {
            "created_status": created_data["evaluation"]["status"],
            "created_score": created_data["evaluation"]["score"],
            "initial_status": created_data["session"]["status"],
            "replanned_status": detail["status"],
            "version": detail["version"],
            "original_start": detail["original_planned_start"],
            "current_start": detail["planned_start"],
            "alternative_start": alternative["start"],
            "replan_count": detail["replan_count"],
            "history_count": history["count"],
            "history_reason": history["history"][0]["reason"],
            "history_original_start": history["history"][0]["original_window"]["start"],
            "history_replacement_start": history["history"][0]["replacement_window"]["start"],
            "duplicate_error": duplicate.json()["error"]["code"],
        }


def test_memory_and_dynamodb_replan_flow_are_consistent(dynamo_env):
    dynamo_repo, _, settings, _ = dynamo_env
    memory_settings = _settings(storage_backend="memory")
    memory_repo = InMemoryRepository()
    memory_repo.put_ground(make_ground("g1", ground_name="Alpha Ground"))
    memory_repo.put_forecast_series(
        make_series(make_ground("g1", ground_name="Alpha Ground"), start=FIXED_NOW, hours=48, fetched_at=FIXED_NOW)
    )

    dynamo_result = _api_flow(dynamo_repo, settings)
    memory_result = _api_flow(memory_repo, memory_settings)

    assert dynamo_result == memory_result
    assert dynamo_result["replanned_status"] == "replanned"
    assert dynamo_result["version"] == 2
    assert dynamo_result["replan_count"] == 1
    assert dynamo_result["history_count"] == 1
    assert dynamo_result["original_start"] != dynamo_result["current_start"]
    assert dynamo_result["current_start"] == dynamo_result["alternative_start"]

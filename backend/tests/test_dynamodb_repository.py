"""DynamoDB repository tests using moto's mocked AWS calls (no real AWS access)."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import boto3
import pytest
from moto import mock_aws

from app.config import Settings
from app.models.recommendation import NotificationSubscription
from app.repositories.dynamodb_repository import DynamoDBRepository, from_dynamo_value
from tests.conftest import FIXED_NOW, make_ground, make_observed, make_series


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


@pytest.fixture
def dynamo_env():
    with mock_aws():
        resource = boto3.resource("dynamodb", region_name="ap-south-1")
        _create_table(resource, "test-grounds", "ground_id", gsi=True)
        _create_table(resource, "test-forecasts", "ground_id", "forecast_at")
        _create_table(resource, "test-observations", "ground_id", "observed_at")
        _create_table(resource, "test-recommendations", "recommendation_key", "computed_at")
        _create_table(resource, "test-notifications", "ground_id", "subscription_id")
        settings = Settings(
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
        repo = DynamoDBRepository(settings, resource=resource)
        yield repo, resource, settings


def test_put_get_and_conditional_duplicate_prevention_for_grounds(dynamo_env):
    repo, _, _ = dynamo_env
    ground = make_ground("g1", ground_name="Alpha Ground")
    assert repo.put_ground(ground) is True
    assert repo.put_ground(ground) is False  # condition attribute_not_exists(ground_id)

    loaded = repo.get_ground("g1")
    assert loaded is not None
    assert loaded.ground_id == "g1"
    assert loaded.ground_name == "Alpha Ground"
    assert loaded.nearest_monitoring_station_id == "STN-1"
    assert loaded.created_at == FIXED_NOW
    assert loaded.latitude == 12.9716
    assert repo.get_ground("missing") is None

    updated = ground.model_copy(update={"ground_name": "Alpha Ground Renamed"})
    assert repo.put_ground(updated, overwrite=True) is True
    assert repo.get_ground("g1").ground_name == "Alpha Ground Renamed"


def test_list_grounds_uses_city_index_and_sorts(dynamo_env):
    repo, _, _ = dynamo_env
    repo.put_ground(make_ground("g2", ground_name="Zeta", city="Bengaluru"))
    repo.put_ground(make_ground("g1", ground_name="Alpha", city="Bengaluru"))
    repo.put_ground(make_ground("g3", ground_name="Chennai Ground", city="Chennai"))

    bengaluru = repo.list_grounds(city="bengaluru")
    assert [item.ground_id for item in bengaluru] == ["g1", "g2"]
    assert all(item.city == "Bengaluru" for item in bengaluru)

    all_grounds = repo.list_grounds()
    assert [item.ground_id for item in all_grounds] == ["g1", "g2", "g3"]  # Bengaluru before Chennai
    assert repo.list_grounds(city="Atlantis") == []


def test_forecast_round_trip_overwrites_by_key_and_removes_stale_slots(dynamo_env):
    repo, resource, _ = dynamo_env
    ground = make_ground("g1")
    series = make_series(ground, hours=48, pm2_5=[10.0 + index for index in range(48)])
    assert repo.put_forecast_series(series, expires_at=1790000000) == 48

    restored = repo.get_forecast_series("g1")
    assert restored is not None
    assert len(restored.slots) == 48
    assert restored.slots[0].pm2_5 == 10.0
    assert restored.slots[47].pm2_5 == 57.0
    assert restored.slots[0].forecast_at == FIXED_NOW
    assert restored.source == series.source
    assert restored.source_type == "modelled_forecast"
    assert restored.hourly_units["pm2_5"] == "µg/m³"
    assert restored.fetched_at == FIXED_NOW
    assert restored.is_mock is False

    # Check stored attributes and TTL directly.
    table = resource.Table("test-forecasts")
    all_items = table.scan()["Items"]
    items = [item for item in all_items if item["ground_id"] == "g1"]
    snapshots = [item for item in all_items if item["ground_id"] == "snapshot#g1"]
    assert len(items) == 48
    assert len(snapshots) == 48
    assert all(item["expires_at"] == 1790000000 for item in items)
    assert all(item["source_type"] == "modelled_forecast" for item in items)
    assert isinstance(items[0]["pm2_5"], Decimal)
    assert all("#" in item["forecast_at"] for item in snapshots)

    # Re-ingesting the same series updates current records but keeps one snapshot per run.
    assert repo.put_forecast_series(series, expires_at=1790000100) == 48
    all_items = table.scan()["Items"]
    items = [item for item in all_items if item["ground_id"] == "g1"]
    snapshots = [item for item in all_items if item["ground_id"] == "snapshot#g1"]
    assert len(items) == 48
    assert len(snapshots) == 48
    assert all(item["expires_at"] == 1790000100 for item in items)

    # A shorter partial fetch replaces current slots and adds a new dated snapshot.
    partial = make_series(ground, hours=3, ozone=[None, 50.0, 50.0], fetched_at=FIXED_NOW + timedelta(hours=1))
    assert repo.put_forecast_series(partial, expires_at=1790000200) == 3
    restored_partial = repo.get_forecast_series("g1")
    assert restored_partial is not None
    assert len(restored_partial.slots) == 3
    assert restored_partial.slots[0].ozone is None
    assert restored_partial.validation_status.value == "partially_valid"
    assert restored_partial.warnings == partial.warnings
    all_items = table.scan()["Items"]
    assert len([item for item in all_items if item["ground_id"] == "g1"]) == 3
    assert len([item for item in all_items if item["ground_id"] == "snapshot#g1"]) == 51


def test_forecast_put_on_empty_ground_and_no_forecast_returns_none(dynamo_env):
    repo, _, _ = dynamo_env
    assert repo.get_forecast_series("missing") is None
    empty_ground = make_ground("empty")
    empty_series = make_series(empty_ground, hours=1, pm2_5=[None], pm10=[None], ozone=[None], nitrogen_dioxide=[None])
    assert empty_series.slots == []
    assert repo.put_forecast_series(empty_series) == 0
    assert repo.get_forecast_series("empty") is None


def test_observed_put_is_idempotent_and_latest_query_returns_newest(dynamo_env):
    repo, resource, _ = dynamo_env
    ground = make_ground("g1")
    older = make_observed(ground, aqi=80.0, observed_at=FIXED_NOW - timedelta(hours=1), fetched_at=FIXED_NOW)
    newer = make_observed(ground, aqi=140.0, observed_at=FIXED_NOW, fetched_at=FIXED_NOW, distance_km=3.5)

    assert repo.put_observed(older) is True
    assert repo.put_observed(older) is False  # same ground + observed_at is rejected
    assert repo.put_observed(newer) is True

    latest = repo.get_latest_observed("g1")
    assert latest is not None
    assert latest.cpcb_aqi == 140.0
    assert latest.observed_at == FIXED_NOW
    assert latest.station_distance_km == 3.5
    assert latest.pollutant_subindices["PM2.5"] == 140.0
    assert latest.source_type == "observed"
    assert repo.get_latest_observed("missing") is None

    items = resource.Table("test-observations").scan()["Items"]
    assert len(items) == 2
    assert items[0]["observed_at"].endswith("Z")


def test_recommendation_cache_returns_latest_computed_at(dynamo_env):
    repo, resource, _ = dynamo_env
    first_at = FIXED_NOW
    second_at = FIXED_NOW + timedelta(hours=1)
    repo.save_recommendation(
        recommendation_key="comparison:abc",
        recommendation_type="ground_comparison",
        payload={"ranking": ["a", "b"], "score": 70.5},
        computed_at=first_at,
        expires_at=1790000001,
    )
    repo.save_recommendation(
        recommendation_key="comparison:abc",
        recommendation_type="ground_comparison",
        payload={"ranking": ["b", "a"], "score": 71.5},
        computed_at=second_at,
        expires_at=1790000002,
    )
    latest = repo.get_latest_recommendation("comparison:abc")
    assert latest is not None
    assert latest["payload"] == {"ranking": ["b", "a"], "score": 71.5}
    assert latest["recommendation_type"] == "ground_comparison"
    assert latest["computed_at"] == second_at.isoformat().replace("+00:00", "Z")
    assert repo.get_latest_recommendation("comparison:missing") is None

    items = resource.Table("test-recommendations").scan()["Items"]
    assert len(items) == 2
    assert all(isinstance(item["payload"], str) for item in items)
    assert all(item["expires_at"] in (1790000001, 1790000002) for item in items)


def test_subscription_round_trip_and_active_filter(dynamo_env):
    repo, _, _ = dynamo_env
    base = dict(
        ground_id="g1",
        email="demo@example.com",
        score_change_threshold=10.0,
        created_at=FIXED_NOW,
        updated_at=FIXED_NOW,
        last_notified_at=FIXED_NOW + timedelta(hours=2),
        last_notified_score=72.5,
        last_planning_status="observed_and_forecast",
        last_alert_signature="observed_and_forecast|73|none",
    )
    active = NotificationSubscription(subscription_id="active1", **base)
    inactive = NotificationSubscription(subscription_id="inactive1", **{**base, "active": False, "email": "off@example.com"})
    repo.put_subscription(active)
    repo.put_subscription(inactive)

    loaded = repo.get_subscription("g1", "active1")
    assert loaded is not None
    assert loaded.email == "demo@example.com"
    assert loaded.last_notified_at == FIXED_NOW + timedelta(hours=2)
    assert loaded.last_notified_score == 72.5
    assert loaded.last_alert_signature == "observed_and_forecast|73|none"
    assert repo.get_subscription("g1", "missing") is None
    assert repo.get_subscription("other", "active1") is None

    active_only = repo.list_subscriptions("g1", active_only=True)
    assert [item.subscription_id for item in active_only] == ["active1"]
    all_subs = repo.list_subscriptions("g1", active_only=False)
    assert [item.subscription_id for item in all_subs] == ["active1", "inactive1"]
    assert repo.list_subscriptions("missing") == []


def test_subscription_owner_lookup_and_legacy_lifecycle_default(dynamo_env):
    repo, resource, _ = dynamo_env
    base = dict(
        ground_id="g1",
        score_change_threshold=10.0,
        created_at=FIXED_NOW,
        updated_at=FIXED_NOW,
    )
    active = NotificationSubscription(
        subscription_id="active1", email="owner@example.com", owner_sub="owner-1", **base
    )
    pending = NotificationSubscription(
        subscription_id="pending1",
        email="pending@example.com",
        owner_sub="owner-1",
        active=False,
        lifecycle_state="PENDING_CONFIRMATION",
        **base,
    )
    legacy = NotificationSubscription(
        subscription_id="legacy1", email="legacy@example.com", owner_sub=None, **base
    )
    repo.put_subscription(active)
    repo.put_subscription(pending)
    repo.put_subscription(legacy)

    table = resource.Table("test-notifications")
    raw = table.get_item(Key={"ground_id": "g1", "subscription_id": "legacy1"})["Item"]
    raw.pop("lifecycle_state", None)
    raw.pop("owner_sub", None)
    table.put_item(Item=raw)

    found = repo.find_subscription_by_owner("g1", "owner-1")
    assert found is not None
    assert found.subscription_id == "active1"
    assert repo.find_subscription_by_owner("g1", "missing") is None
    assert [item.subscription_id for item in repo.list_subscriptions("g1", active_only=True)] == ["active1", "legacy1"]
    legacy_loaded = repo.get_subscription("g1", "legacy1")
    assert legacy_loaded is not None
    assert legacy_loaded.lifecycle_state == "ACTIVE"


def test_dynamo_values_are_serialized_without_floats(dynamo_env):
    repo, resource, _ = dynamo_env
    ground = make_ground("g1")
    repo.put_ground(ground)
    repo.put_observed(make_observed(ground, aqi=101.5, distance_km=2.75))

    def assert_no_float(value):
        if isinstance(value, dict):
            for item in value.values():
                assert_no_float(item)
        elif isinstance(value, list):
            for item in value:
                assert_no_float(item)
        else:
            assert not isinstance(value, float), f"float found in DynamoDB item: {value!r}"

    for table_name in ("test-grounds", "test-observations"):
        for item in resource.Table(table_name).scan()["Items"]:
            assert_no_float(item)
    assert from_dynamo_value(Decimal("2.75")) == 2.75
    assert from_dynamo_value(Decimal("5")) == 5


def test_settings_table_names_match_template_defaults():
    settings = Settings(_env_file=None)
    assert settings.grounds_table == "clear-air-window-grounds"
    assert settings.forecasts_table == "clear-air-window-forecasts"
    assert settings.observations_table == "clear-air-window-observations"
    assert settings.recommendations_table == "clear-air-window-recommendations"
    assert settings.notifications_table == "clear-air-window-notification-preferences"

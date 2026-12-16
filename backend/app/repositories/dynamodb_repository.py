"""DynamoDB repository.

Tables (all created by infrastructure/template.yaml):
- clear-air-window-grounds:               PK ground_id; GSI city-index (PK city);
                                           GSI all-grounds-index (PK record_type, SK ground_id)
- clear-air-window-forecasts:             PK ground_id, SK forecast_at; TTL expires_at
- clear-air-window-observations:          PK ground_id, SK observed_at
- clear-air-window-recommendations:       PK recommendation_key, SK computed_at; TTL expires_at
- clear-air-window-notification-preferences: PK ground_id, SK subscription_id

All reads are GetItem or Query. No table scans are used.
"""

from __future__ import annotations

import json
from datetime import datetime
from decimal import Decimal
from typing import Any

import boto3
from botocore.exceptions import ClientError

from app.config import Settings
from app.models.air_quality import (
    ForecastSeries,
    ForecastSlotRecord,
    ObservedAQIRecord,
    forecast_series_from_records,
    forecast_slot_records,
)
from app.models.ground import Ground, normalize_city
from app.models.recommendation import NotificationSubscription
from app.repositories.base import Repository
from app.utils.datetime_utils import to_iso


def to_dynamo_item(value: Any) -> Any:
    """Convert Python values to DynamoDB-safe values. None attributes are omitted."""
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, dict):
        return {key: to_dynamo_item(item) for key, item in value.items() if item is not None}
    if isinstance(value, (list, tuple)):
        return [to_dynamo_item(item) for item in value]
    return value


def from_dynamo_value(value: Any) -> Any:
    if isinstance(value, Decimal):
        if value == value.to_integral_value():
            return int(value)
        return float(value)
    if isinstance(value, dict):
        return {key: from_dynamo_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [from_dynamo_value(item) for item in value]
    return value


def _is_conditional_failure(exc: ClientError) -> bool:
    return exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException"


class DynamoDBRepository(Repository):
    def __init__(self, settings: Settings, *, resource: Any | None = None) -> None:
        self.settings = settings
        if resource is None:
            kwargs: dict[str, Any] = {"region_name": settings.aws_region}
            if settings.dynamodb_endpoint_url:
                kwargs["endpoint_url"] = settings.dynamodb_endpoint_url
            resource = boto3.resource("dynamodb", **kwargs)
        self._resource = resource
        self._grounds = resource.Table(settings.grounds_table)
        self._forecasts = resource.Table(settings.forecasts_table)
        self._observations = resource.Table(settings.observations_table)
        self._recommendations = resource.Table(settings.recommendations_table)
        self._notifications = resource.Table(settings.notifications_table)

    @staticmethod
    def _query_all(table: Any, **kwargs: Any) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        while True:
            response = table.query(**kwargs)
            items.extend(response.get("Items", []))
            last_key = response.get("LastEvaluatedKey")
            if not last_key:
                break
            kwargs["ExclusiveStartKey"] = last_key
        return items

    # ------------------------------------------------------------------ grounds
    def put_ground(self, ground: Ground, *, overwrite: bool = False) -> bool:
        payload = ground.model_dump(mode="json")
        payload["record_type"] = "GROUND"
        item = to_dynamo_item(payload)
        kwargs: dict[str, Any] = {"Item": item}
        if not overwrite:
            kwargs["ConditionExpression"] = "attribute_not_exists(ground_id)"
        try:
            self._grounds.put_item(**kwargs)
        except ClientError as exc:
            if _is_conditional_failure(exc):
                return False
            raise
        return True

    def get_ground(self, ground_id: str) -> Ground | None:
        response = self._grounds.get_item(Key={"ground_id": ground_id}, ConsistentRead=True)
        item = response.get("Item")
        if not item:
            return None
        return Ground.model_validate(from_dynamo_value(item))

    def list_grounds(self, city: str | None = None) -> list[Ground]:
        if city is not None:
            city_key = normalize_city(city)
            items = self._query_all(
                self._grounds,
                IndexName="city-index",
                KeyConditionExpression="#city = :city",
                ExpressionAttributeNames={"#city": "city"},
                ExpressionAttributeValues={":city": city_key},
            )
        else:
            items = self._query_all(
                self._grounds,
                IndexName="all-grounds-index",
                KeyConditionExpression="record_type = :record_type",
                ExpressionAttributeValues={":record_type": "GROUND"},
                ScanIndexForward=True,
            )
        grounds = [Ground.model_validate(from_dynamo_value(item)) for item in items]
        return sorted(grounds, key=lambda item: (item.city.lower(), item.ground_name.lower(), item.ground_id))

    # ------------------------------------------------------------------ forecasts
    def put_forecast_series(self, series: ForecastSeries, *, expires_at: int | None = None) -> int:
        records = forecast_slot_records(series, expires_at)
        new_times = {to_iso(record.forecast_at) for record in records}
        # Query only this ground's existing slot keys. This is a partition Query, not a scan.
        existing_items = self._query_all(
            self._forecasts,
            KeyConditionExpression="ground_id = :ground_id",
            ExpressionAttributeValues={":ground_id": series.ground_id},
            ProjectionExpression="ground_id, forecast_at",
        )
        stale_keys = [
            {"ground_id": series.ground_id, "forecast_at": item["forecast_at"]}
            for item in existing_items
            if item["forecast_at"] not in new_times
        ]
        with self._forecasts.batch_writer(overwrite_by_pkeys=["ground_id", "forecast_at"]) as batch:
            for record in records:
                item = to_dynamo_item(record.model_dump(mode="json"))
                batch.put_item(Item=item)
            for key in stale_keys:
                batch.delete_item(Key=key)
        return len(records)

    def get_forecast_series(self, ground_id: str) -> ForecastSeries | None:
        items = self._query_all(
            self._forecasts,
            KeyConditionExpression="ground_id = :ground_id",
            ExpressionAttributeValues={":ground_id": ground_id},
            ScanIndexForward=True,
        )
        if not items:
            return None
        records = [ForecastSlotRecord.model_validate(from_dynamo_value(item)) for item in items]
        return forecast_series_from_records(records)

    # ------------------------------------------------------------------ observed
    def put_observed(self, record: ObservedAQIRecord) -> bool:
        payload = record.model_dump(mode="json")
        item = to_dynamo_item(payload)
        try:
            self._observations.put_item(
                Item=item,
                ConditionExpression="attribute_not_exists(ground_id) AND attribute_not_exists(observed_at)",
            )
        except ClientError as exc:
            if _is_conditional_failure(exc):
                return False
            raise
        return True

    def get_latest_observed(self, ground_id: str) -> ObservedAQIRecord | None:
        response = self._observations.query(
            KeyConditionExpression="ground_id = :ground_id",
            ExpressionAttributeValues={":ground_id": ground_id},
            ScanIndexForward=False,
            Limit=1,
            ConsistentRead=True,
        )
        items = response.get("Items", [])
        if not items:
            return None
        return ObservedAQIRecord.model_validate(from_dynamo_value(items[0]))

    # ------------------------------------------------------------------ recommendations
    def save_recommendation(
        self,
        *,
        recommendation_key: str,
        recommendation_type: str,
        payload: dict[str, Any],
        computed_at: datetime,
        expires_at: int | None = None,
    ) -> None:
        item: dict[str, Any] = {
            "recommendation_key": recommendation_key,
            "computed_at": to_iso(computed_at),
            "recommendation_type": recommendation_type,
            "payload": json.dumps(payload, separators=(",", ":"), default=str),
        }
        if expires_at is not None:
            item["expires_at"] = expires_at
        self._recommendations.put_item(Item=to_dynamo_item(item))

    def get_latest_recommendation(self, recommendation_key: str) -> dict[str, Any] | None:
        response = self._recommendations.query(
            KeyConditionExpression="recommendation_key = :key",
            ExpressionAttributeValues={":key": recommendation_key},
            ScanIndexForward=False,
            Limit=1,
        )
        items = response.get("Items", [])
        if not items:
            return None
        item = from_dynamo_value(items[0])
        return {
            "recommendation_key": item["recommendation_key"],
            "recommendation_type": item.get("recommendation_type"),
            "computed_at": item.get("computed_at"),
            "payload": json.loads(item["payload"]),
        }

    # ------------------------------------------------------------------ subscriptions
    def put_subscription(self, subscription: NotificationSubscription) -> None:
        item = to_dynamo_item(subscription.model_dump(mode="json"))
        self._notifications.put_item(Item=item)

    def create_subscription(self, subscription: NotificationSubscription) -> bool:
        item = to_dynamo_item(
            subscription.model_copy(update={"version": 1}).model_dump(mode="json")
        )
        try:
            self._notifications.put_item(
                Item=item,
                ConditionExpression="attribute_not_exists(subscription_id)",
            )
        except ClientError as exc:
            if _is_conditional_failure(exc):
                return False
            raise
        return True

    def update_subscription(self, subscription: NotificationSubscription, *, expected_version: int) -> bool:
        item = to_dynamo_item(
            subscription.model_copy(update={"version": expected_version + 1}).model_dump(mode="json")
        )
        try:
            self._notifications.put_item(
                Item=item,
                ConditionExpression=(
                    "attribute_exists(subscription_id) AND "
                    "(attribute_not_exists(#version) OR #version = :expected)"
                ),
                ExpressionAttributeNames={"#version": "version"},
                ExpressionAttributeValues={":expected": expected_version},
            )
        except ClientError as exc:
            if _is_conditional_failure(exc):
                return False
            raise
        return True

    def get_subscription(self, ground_id: str, subscription_id: str) -> NotificationSubscription | None:
        response = self._notifications.get_item(
            Key={"ground_id": ground_id, "subscription_id": subscription_id},
            ConsistentRead=True,
        )
        item = response.get("Item")
        if not item:
            return None
        return NotificationSubscription.model_validate(from_dynamo_value(item))

    def find_subscription_by_owner(self, ground_id: str, owner_sub: str) -> NotificationSubscription | None:
        items = self._query_all(
            self._notifications,
            KeyConditionExpression="ground_id = :ground_id",
            FilterExpression="#owner = :owner",
            ExpressionAttributeNames={"#owner": "owner_sub"},
            ExpressionAttributeValues={":ground_id": ground_id, ":owner": owner_sub},
        )
        subscriptions = [NotificationSubscription.model_validate(from_dynamo_value(item)) for item in items]
        if not subscriptions:
            return None
        return max(
            subscriptions,
            key=lambda item: (
                item.lifecycle_state == "ACTIVE" and item.active,
                item.updated_at,
                item.subscription_id,
            ),
        )

    def list_subscriptions(self, ground_id: str, *, active_only: bool = True) -> list[NotificationSubscription]:
        items = self._query_all(
            self._notifications,
            KeyConditionExpression="ground_id = :ground_id",
            ExpressionAttributeValues={":ground_id": ground_id},
        )
        subscriptions = [NotificationSubscription.model_validate(from_dynamo_value(item)) for item in items]
        if active_only:
            subscriptions = [
                item for item in subscriptions if item.active and item.lifecycle_state == "ACTIVE"
            ]
        return sorted(subscriptions, key=lambda item: item.subscription_id)

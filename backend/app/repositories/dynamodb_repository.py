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
    ForecastSnapshotRecord,
    ForecastSlotRecord,
    ObservedAQIRecord,
    forecast_series_from_records,
    forecast_slot_records,
    forecast_snapshot_records,
)
from app.models.discovery import DiscoveredGround
from app.models.ground import Ground, normalize_city
from app.models.practice_session import PracticeSession, practice_session_partition
from app.models.recommendation import NotificationSubscription
from app.repositories.base import HistoryPage, Repository
from app.repositories.history import (
    DEFAULT_SNAPSHOT_RETENTION_DAYS,
    decode_snapshot_cursor,
    decode_time_cursor,
    encode_snapshot_cursor,
    encode_time_cursor,
    normalize_time_range,
    parse_snapshot_sort_key,
    snapshot_partition,
    snapshot_sort_key,
)
from app.utils.datetime_utils import ensure_utc, epoch_seconds, to_iso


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

    # ------------------------------------------------------------------ discovered grounds
    def put_discovered_ground(self, record: DiscoveredGround, *, overwrite: bool = False) -> bool:
        payload = record.model_dump(mode="json")
        payload["ground_id"] = record.discovery_id
        payload["record_type"] = "DISCOVERED_GROUND"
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

    def get_discovered_ground(self, discovery_id: str) -> DiscoveredGround | None:
        response = self._grounds.get_item(Key={"ground_id": discovery_id}, ConsistentRead=True)
        item = response.get("Item")
        if not item:
            return None
        raw = from_dynamo_value(item)
        if raw.get("record_type") != "DISCOVERED_GROUND":
            return None
        raw.pop("ground_id", None)
        raw.pop("record_type", None)
        return DiscoveredGround.model_validate(raw)

    def list_discovered_grounds(self, *, status: str | None = None, limit: int = 100) -> list[DiscoveredGround]:
        items = self._query_all(
            self._grounds,
            IndexName="all-grounds-index",
            KeyConditionExpression="record_type = :record_type",
            ExpressionAttributeValues={":record_type": "DISCOVERED_GROUND"},
        )
        records: list[DiscoveredGround] = []
        for item in items:
            raw = from_dynamo_value(item)
            raw.pop("ground_id", None)
            raw.pop("record_type", None)
            rec = DiscoveredGround.model_validate(raw)
            if status is not None and rec.verification_status.value != status:
                continue
            records.append(rec)
        records.sort(key=lambda r: r.discovered_at, reverse=True)
        return records[:limit]

    def update_discovered_ground(self, record: DiscoveredGround, *, expected_version: int) -> bool:
        payload = record.model_dump(mode="json")
        payload["ground_id"] = record.discovery_id
        payload["record_type"] = "DISCOVERED_GROUND"
        item = to_dynamo_item(payload)
        item_version = expected_version + 1
        item["version"] = item_version
        try:
            self._grounds.put_item(
                Item=item,
                ConditionExpression=(
                    "attribute_exists(ground_id) AND #version = :expected"
                ),
                ExpressionAttributeNames={"#version": "version"},
                ExpressionAttributeValues={":expected": expected_version},
            )
        except ClientError as exc:
            if _is_conditional_failure(exc):
                return False
            raise
        return True

    def _query_history_page(
        self,
        table: Any,
        *,
        key_condition: str,
        values: dict[str, Any],
        limit: int,
        exclusive_start: dict[str, Any] | None = None,
        filter_expression: str | None = None,
    ) -> tuple[list[dict[str, Any]], bool]:
        """Query ascending with Limit+1 paging. Never scans.

        When a FilterExpression is present, DynamoDB applies the filter after the
        raw page Limit is applied. The raw page can therefore reach Limit and still
        return a LastEvaluatedKey even though only a few filtered records were
        returned. We keep paging while the server has not finished the partition
        range, and only stop when we have enough filtered records or the partition
        range is genuinely exhausted.

        We must not stop merely because the filtered buffer has reached the
        requested limit while DynamoDB still returned LastEvaluatedKey. Instead,
        we request one more raw item (Limit = 1) to see whether another matching
        record exists. If it does, we keep that probe item only to establish
        has_more=True and return filtered[:limit]; the cursor is encoded from the
        last returned record, not from the probe item.
        """
        filtered: list[dict[str, Any]] = []
        exclusive = exclusive_start
        probe_key: dict[str, Any] | None = None
        while True:
            missing = limit - len(filtered)
            if missing <= 0:
                break
            kwargs: dict[str, Any] = {
                "KeyConditionExpression": key_condition,
                "ExpressionAttributeValues": values,
                "ScanIndexForward": True,
                "Limit": max(1, missing + 1),
            }
            if filter_expression:
                kwargs["FilterExpression"] = filter_expression
            if exclusive:
                kwargs["ExclusiveStartKey"] = exclusive
            response = table.query(**kwargs)
            page_items = response.get("Items", [])
            filtered.extend(page_items)
            last_key = response.get("LastEvaluatedKey")
            if len(filtered) > limit:
                probe_key = filtered[limit]["forecast_at"]
                filtered = filtered[:limit]
                break
            if not last_key:
                break
            if len(filtered) == limit:
                # Reached the limit with no excess; probe the next sort-key position
                # with Limit=1 to decide whether another matching record exists.
                probe_kwargs: dict[str, Any] = {
                    "KeyConditionExpression": key_condition,
                    "ExpressionAttributeValues": values,
                    "ScanIndexForward": True,
                    "Limit": 1,
                }
                if filter_expression:
                    probe_kwargs["FilterExpression"] = filter_expression
                if exclusive:
                    probe_kwargs["ExclusiveStartKey"] = exclusive
                probe_response = table.query(**probe_kwargs)
                probe_items = probe_response.get("Items", [])
                last_key = probe_response.get("LastEvaluatedKey")
                if probe_items:
                    probe_key = probe_items[0]["forecast_at"]
                    break
                if not last_key:
                    break
                exclusive = last_key
                continue
            exclusive = last_key
        has_more = probe_key is not None
        return filtered[:limit], has_more

    @staticmethod
    def _snapshot_item(snapshot_pk: str, snapshot: ForecastSnapshotRecord) -> dict[str, Any]:
        # Reuse the existing table keys: partition = snapshot#<ground_id>,
        # sort = <forecast_at>#<forecast_run_at>. The actual ground id and
        # forecast timestamp are reconstructed when the item is read.
        item = to_dynamo_item(snapshot.model_dump(mode="json"))
        item["ground_id"] = snapshot_pk
        item["forecast_at"] = snapshot_sort_key(snapshot.forecast_at, snapshot.forecast_run_at)
        return item

    def _parse_snapshot_item(self, ground_id: str, item: dict[str, Any]) -> ForecastSnapshotRecord:
        raw = from_dynamo_value(item)
        key = raw.get("forecast_at")
        forecast_at, _ = parse_snapshot_sort_key(key)
        raw["ground_id"] = ground_id
        raw["forecast_at"] = to_iso(forecast_at)
        return ForecastSnapshotRecord.model_validate(raw)

    # ------------------------------------------------------------------ forecasts
    def put_forecast_series(
        self,
        series: ForecastSeries,
        *,
        expires_at: int | None = None,
        snapshot_expires_at: int | None = None,
    ) -> int:
        records = forecast_slot_records(series, expires_at)
        snapshot_expiry = snapshot_expires_at
        if snapshot_expiry is None:
            snapshot_expiry = (
                expires_at
                if expires_at is not None
                else epoch_seconds(series.fetched_at) + DEFAULT_SNAPSHOT_RETENTION_DAYS * 86400
            )
        snapshot_pk = snapshot_partition(series.ground_id)
        # Preserve dated forecast-run snapshots before replacing current slots.
        # Conditional puts make identical ingestion runs idempotent and never
        # overwrite an existing historical snapshot.
        for snapshot in forecast_snapshot_records(series, expires_at=snapshot_expiry):
            item = self._snapshot_item(snapshot_pk, snapshot)
            try:
                self._forecasts.put_item(
                    Item=item,
                    ConditionExpression=(
                        "attribute_not_exists(ground_id) AND attribute_not_exists(forecast_at)"
                    ),
                )
            except ClientError as exc:
                if not _is_conditional_failure(exc):
                    raise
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

    def list_forecast_snapshots(
        self,
        ground_id: str,
        *,
        start: datetime | None = None,
        end: datetime | None = None,
        forecast_run_at: datetime | None = None,
        limit: int = 100,
        cursor: str | None = None,
    ) -> HistoryPage[ForecastSnapshotRecord]:
        if limit < 1:
            raise ValueError("limit must be at least 1.")
        start_utc, end_utc = normalize_time_range(start, end)
        run_utc = ensure_utc(forecast_run_at) if forecast_run_at is not None else None
        snapshot_pk = snapshot_partition(ground_id)
        key_condition = "ground_id = :pk"
        values: dict[str, Any] = {":pk": snapshot_pk}
        if start_utc is not None:
            key_condition += " AND forecast_at >= :start"
            values[":start"] = to_iso(start_utc)
        if end_utc is not None:
            key_condition += " AND forecast_at < :end"
            values[":end"] = to_iso(end_utc)
        filter_expression = None
        if run_utc is not None:
            filter_expression = "forecast_run_at = :run_at"
            values[":run_at"] = to_iso(run_utc)
        exclusive_start = None
        if cursor is not None:
            after_key = decode_snapshot_cursor(cursor)
            parse_snapshot_sort_key(after_key)
            exclusive_start = {"ground_id": snapshot_pk, "forecast_at": after_key}
        raw_items, has_more = self._query_history_page(
            self._forecasts,
            key_condition=key_condition,
            values=values,
            limit=limit,
            exclusive_start=exclusive_start,
            filter_expression=filter_expression,
        )
        items = [self._parse_snapshot_item(ground_id, item) for item in raw_items]
        next_cursor = None
        if has_more and raw_items:
            next_cursor = encode_snapshot_cursor(str(raw_items[-1]["forecast_at"]))
        return HistoryPage(items=items, next_cursor=next_cursor, has_more=has_more)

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

    def list_observations(
        self,
        ground_id: str,
        *,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int = 100,
        cursor: str | None = None,
    ) -> HistoryPage[ObservedAQIRecord]:
        if limit < 1:
            raise ValueError("limit must be at least 1.")
        start_utc, end_utc = normalize_time_range(start, end)
        key_condition = "ground_id = :ground_id"
        values: dict[str, Any] = {":ground_id": ground_id}
        if start_utc is not None:
            key_condition += " AND observed_at >= :start"
            values[":start"] = to_iso(start_utc)
        if end_utc is not None:
            key_condition += " AND observed_at < :end"
            values[":end"] = to_iso(end_utc)
        exclusive_start = None
        if cursor is not None:
            after = decode_time_cursor(cursor)
            exclusive_start = {"ground_id": ground_id, "observed_at": to_iso(after)}
        raw_items, has_more = self._query_history_page(
            self._observations,
            key_condition=key_condition,
            values=values,
            limit=limit,
            exclusive_start=exclusive_start,
        )
        items = [ObservedAQIRecord.model_validate(from_dynamo_value(item)) for item in raw_items]
        next_cursor = None
        if has_more and items:
            next_cursor = encode_time_cursor(items[-1].observed_at)
        return HistoryPage(items=items, next_cursor=next_cursor, has_more=has_more)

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

    # ------------------------------------------------------------------ practice sessions
    # Sessions reuse the existing recommendations table to avoid creating new AWS
    # resources. Partition = practice_session#<owner_sub>, sort key = session_id;
    # no expires_at attribute is written, so session records are durable.
    def _practice_session_item(self, session: PracticeSession, *, version: int | None = None) -> dict[str, Any]:
        stored = session if version is None else session.model_copy(update={"version": version})
        item = to_dynamo_item(stored.model_dump(mode="json"))
        item["recommendation_key"] = practice_session_partition(session.owner_sub)
        item["computed_at"] = session.session_id
        return item

    def create_practice_session(self, session: PracticeSession) -> bool:
        item = self._practice_session_item(session, version=1)
        try:
            self._recommendations.put_item(
                Item=item,
                ConditionExpression="attribute_not_exists(computed_at)",
            )
        except ClientError as exc:
            if _is_conditional_failure(exc):
                return False
            raise
        return True

    def get_practice_session(self, owner_sub: str, session_id: str) -> PracticeSession | None:
        response = self._recommendations.get_item(
            Key={
                "recommendation_key": practice_session_partition(owner_sub),
                "computed_at": session_id,
            },
            ConsistentRead=True,
        )
        item = response.get("Item")
        if not item:
            return None
        return PracticeSession.model_validate(from_dynamo_value(item))

    def list_practice_sessions(self, owner_sub: str) -> list[PracticeSession]:
        items = self._query_all(
            self._recommendations,
            KeyConditionExpression="recommendation_key = :partition",
            ExpressionAttributeValues={":partition": practice_session_partition(owner_sub)},
            ConsistentRead=True,
        )
        sessions = [PracticeSession.model_validate(from_dynamo_value(item)) for item in items]
        return sorted(sessions, key=lambda item: (item.created_at, item.session_id), reverse=True)

    def update_practice_session(self, session: PracticeSession, *, expected_version: int) -> bool:
        item = self._practice_session_item(session, version=expected_version + 1)
        try:
            self._recommendations.put_item(
                Item=item,
                ConditionExpression="attribute_exists(computed_at) AND #version = :expected",
                ExpressionAttributeNames={"#version": "version"},
                ExpressionAttributeValues={":expected": expected_version},
            )
        except ClientError as exc:
            if _is_conditional_failure(exc):
                return False
            raise
        return True

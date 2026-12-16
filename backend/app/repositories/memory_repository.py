"""Thread-safe in-memory repository for local development, tests and mock mode."""

from __future__ import annotations

from datetime import datetime
from threading import RLock
from typing import Any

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
from app.utils.datetime_utils import to_iso, utc_now


class InMemoryRepository(Repository):
    def __init__(self, now_fn=utc_now) -> None:
        self._lock = RLock()
        self._now_fn = now_fn
        self._grounds: dict[str, Ground] = {}
        self._forecasts: dict[str, dict[datetime, ForecastSlotRecord]] = {}
        self._observed: dict[str, dict[datetime, ObservedAQIRecord]] = {}
        self._recommendations: dict[str, dict[str, tuple[str, dict[str, Any], int | None]]] = {}
        self._subscriptions: dict[str, dict[str, NotificationSubscription]] = {}

    # ------------------------------------------------------------------ grounds
    def put_ground(self, ground: Ground, *, overwrite: bool = False) -> bool:
        with self._lock:
            if not overwrite and ground.ground_id in self._grounds:
                return False
            self._grounds[ground.ground_id] = ground.model_copy(deep=True)
            return True

    def get_ground(self, ground_id: str) -> Ground | None:
        with self._lock:
            ground = self._grounds.get(ground_id)
            return ground.model_copy(deep=True) if ground is not None else None

    def list_grounds(self, city: str | None = None) -> list[Ground]:
        with self._lock:
            items = [item.model_copy(deep=True) for item in self._grounds.values()]
        if city is not None:
            city_key = normalize_city(city)
            items = [item for item in items if item.city == city_key]
        return sorted(items, key=lambda item: (item.city.lower(), item.ground_name.lower(), item.ground_id))

    # ------------------------------------------------------------------ forecasts
    def put_forecast_series(self, series: ForecastSeries, *, expires_at: int | None = None) -> int:
        records = forecast_slot_records(series, expires_at)
        with self._lock:
            # Replace the whole stored forecast for the ground so stale slots from an older,
            # longer fetch cannot survive a shorter or partial fetch.
            self._forecasts[series.ground_id] = {
                record.forecast_at: record.model_copy(deep=True) for record in records
            }
        return len(records)

    def get_forecast_series(self, ground_id: str) -> ForecastSeries | None:
        with self._lock:
            bucket = self._forecasts.get(ground_id)
            if not bucket:
                return None
            records = [item.model_copy(deep=True) for item in bucket.values()]
        return forecast_series_from_records(records)

    # ------------------------------------------------------------------ observed
    def put_observed(self, record: ObservedAQIRecord) -> bool:
        with self._lock:
            bucket = self._observed.setdefault(record.ground_id, {})
            if record.observed_at in bucket:
                return False
            bucket[record.observed_at] = record.model_copy(deep=True)
            return True

    def get_latest_observed(self, ground_id: str) -> ObservedAQIRecord | None:
        with self._lock:
            bucket = self._observed.get(ground_id)
            if not bucket:
                return None
            latest = max(bucket)
            return bucket[latest].model_copy(deep=True)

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
        key = to_iso(computed_at)
        with self._lock:
            self._recommendations.setdefault(recommendation_key, {})[key] = (
                recommendation_type,
                dict(payload),
                expires_at,
            )

    def get_latest_recommendation(self, recommendation_key: str) -> dict[str, Any] | None:
        with self._lock:
            bucket = self._recommendations.get(recommendation_key)
            if not bucket:
                return None
            latest_key = max(bucket)
            recommendation_type, payload, _ = bucket[latest_key]
            return {
                "recommendation_key": recommendation_key,
                "recommendation_type": recommendation_type,
                "computed_at": latest_key,
                "payload": dict(payload),
            }

    # ------------------------------------------------------------------ subscriptions
    def put_subscription(self, subscription: NotificationSubscription) -> None:
        with self._lock:
            self._subscriptions.setdefault(subscription.ground_id, {})[subscription.subscription_id] = (
                subscription.model_copy(deep=True)
            )

    def create_subscription(self, subscription: NotificationSubscription) -> bool:
        with self._lock:
            bucket = self._subscriptions.setdefault(subscription.ground_id, {})
            if subscription.subscription_id in bucket:
                return False
            bucket[subscription.subscription_id] = subscription.model_copy(
                update={"version": 1}, deep=True
            )
            return True

    def update_subscription(self, subscription: NotificationSubscription, *, expected_version: int) -> bool:
        with self._lock:
            bucket = self._subscriptions.setdefault(subscription.ground_id, {})
            current = bucket.get(subscription.subscription_id)
            if current is None or current.version != expected_version:
                return False
            bucket[subscription.subscription_id] = subscription.model_copy(
                update={"version": expected_version + 1}, deep=True
            )
            return True

    def get_subscription(self, ground_id: str, subscription_id: str) -> NotificationSubscription | None:
        with self._lock:
            item = self._subscriptions.get(ground_id, {}).get(subscription_id)
            return item.model_copy(deep=True) if item is not None else None

    def find_subscription_by_owner(self, ground_id: str, owner_sub: str) -> NotificationSubscription | None:
        with self._lock:
            items = [
                item.model_copy(deep=True)
                for item in self._subscriptions.get(ground_id, {}).values()
                if item.owner_sub == owner_sub
            ]
        if not items:
            return None
        return max(
            items,
            key=lambda item: (
                item.lifecycle_state == "ACTIVE" and item.active,
                item.updated_at,
                item.subscription_id,
            ),
        )

    def list_subscriptions(self, ground_id: str, *, active_only: bool = True) -> list[NotificationSubscription]:
        with self._lock:
            items = [item.model_copy(deep=True) for item in self._subscriptions.get(ground_id, {}).values()]
        if active_only:
            items = [item for item in items if item.active and item.lifecycle_state == "ACTIVE"]
        return sorted(items, key=lambda item: item.subscription_id)

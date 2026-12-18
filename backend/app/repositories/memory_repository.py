"""Thread-safe in-memory repository for local development, tests and mock mode."""

from __future__ import annotations

from datetime import datetime
from threading import RLock
from typing import Any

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
from app.models.practice_session import PracticeSession
from app.models.recommendation import NotificationSubscription
from app.repositories.base import HistoryPage, Repository
from app.repositories.history import (
    DEFAULT_SNAPSHOT_RETENTION_DAYS,
    decode_snapshot_cursor,
    decode_time_cursor,
    encode_snapshot_cursor,
    encode_time_cursor,
    normalize_time_range,
    snapshot_sort_key,
)
from app.utils.datetime_utils import ensure_utc, epoch_seconds, to_iso, utc_now


class InMemoryRepository(Repository):
    def __init__(self, now_fn=utc_now) -> None:
        self._lock = RLock()
        self._now_fn = now_fn
        self._grounds: dict[str, Ground] = {}
        self._discovered: dict[str, DiscoveredGround] = {}
        self._forecasts: dict[str, dict[datetime, ForecastSlotRecord]] = {}
        self._forecast_snapshots: dict[str, dict[str, ForecastSnapshotRecord]] = {}
        self._observed: dict[str, dict[datetime, ObservedAQIRecord]] = {}
        self._recommendations: dict[str, dict[str, tuple[str, dict[str, Any], int | None]]] = {}
        self._subscriptions: dict[str, dict[str, NotificationSubscription]] = {}
        self._practice_sessions: dict[str, dict[str, PracticeSession]] = {}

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

    # ------------------------------------------------------------------ discovered grounds
    def put_discovered_ground(self, record: DiscoveredGround, *, overwrite: bool = False) -> bool:
        with self._lock:
            if not overwrite and record.discovery_id in self._discovered:
                return False
            self._discovered[record.discovery_id] = record.model_copy(deep=True)
            return True

    def get_discovered_ground(self, discovery_id: str) -> DiscoveredGround | None:
        with self._lock:
            rec = self._discovered.get(discovery_id)
            return rec.model_copy(deep=True) if rec is not None else None

    def list_discovered_grounds(self, *, status: str | None = None, limit: int = 100) -> list[DiscoveredGround]:
        with self._lock:
            items = [r.model_copy(deep=True) for r in self._discovered.values()]
        if status is not None:
            items = [r for r in items if r.verification_status.value == status]
        items.sort(key=lambda r: r.discovered_at, reverse=True)
        return items[:limit]

    def update_discovered_ground(self, record: DiscoveredGround, *, expected_version: int) -> bool:
        with self._lock:
            current = self._discovered.get(record.discovery_id)
            if current is None or current.version != expected_version:
                return False
            self._discovered[record.discovery_id] = record.model_copy(
                update={"version": expected_version + 1}, deep=True
            )
            return True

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
        snapshots = forecast_snapshot_records(series, expires_at=snapshot_expiry)
        with self._lock:
            # Preserve dated forecast-run snapshots before replacing current slots.
            # Existing snapshot keys are never overwritten (duplicate runs are ignored).
            snapshot_bucket = self._forecast_snapshots.setdefault(series.ground_id, {})
            for snapshot in snapshots:
                key = snapshot_sort_key(snapshot.forecast_at, snapshot.forecast_run_at)
                if key not in snapshot_bucket:
                    snapshot_bucket[key] = snapshot.model_copy(deep=True)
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
        after_key = decode_snapshot_cursor(cursor) if cursor is not None else None
        with self._lock:
            bucket = self._forecast_snapshots.get(ground_id, {})
            selected = [
                bucket[key].model_copy(deep=True)
                for key in sorted(bucket)
                if (start_utc is None or bucket[key].forecast_at >= start_utc)
                and (end_utc is None or bucket[key].forecast_at < end_utc)
                and (run_utc is None or bucket[key].forecast_run_at == run_utc)
                and (after_key is None or key > after_key)
            ]
        has_more = len(selected) > limit
        items = selected[:limit]
        next_cursor = None
        if has_more and items:
            last = items[-1]
            next_cursor = encode_snapshot_cursor(snapshot_sort_key(last.forecast_at, last.forecast_run_at))
        return HistoryPage(items=items, next_cursor=next_cursor, has_more=has_more)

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
        after = decode_time_cursor(cursor) if cursor is not None else None
        with self._lock:
            bucket = self._observed.get(ground_id, {})
            selected = [
                item.model_copy(deep=True)
                for observed_at, item in sorted(bucket.items())
                if (start_utc is None or observed_at >= start_utc)
                and (end_utc is None or observed_at < end_utc)
                and (after is None or observed_at > after)
            ]
        has_more = len(selected) > limit
        items = selected[:limit]
        next_cursor = encode_time_cursor(items[-1].observed_at) if has_more and items else None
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

    # ------------------------------------------------------------------ practice sessions
    def create_practice_session(self, session: PracticeSession) -> bool:
        with self._lock:
            bucket = self._practice_sessions.setdefault(session.owner_sub, {})
            if session.session_id in bucket:
                return False
            bucket[session.session_id] = session.model_copy(update={"version": 1}, deep=True)
            return True

    def get_practice_session(self, owner_sub: str, session_id: str) -> PracticeSession | None:
        with self._lock:
            item = self._practice_sessions.get(owner_sub, {}).get(session_id)
            return item.model_copy(deep=True) if item is not None else None

    def list_practice_sessions(self, owner_sub: str) -> list[PracticeSession]:
        with self._lock:
            items = [
                item.model_copy(deep=True)
                for item in self._practice_sessions.get(owner_sub, {}).values()
            ]
        return sorted(items, key=lambda item: (item.created_at, item.session_id), reverse=True)

    def update_practice_session(self, session: PracticeSession, *, expected_version: int) -> bool:
        with self._lock:
            bucket = self._practice_sessions.setdefault(session.owner_sub, {})
            current = bucket.get(session.session_id)
            if current is None or current.version != expected_version:
                return False
            bucket[session.session_id] = session.model_copy(
                update={"version": expected_version + 1}, deep=True
            )
            return True

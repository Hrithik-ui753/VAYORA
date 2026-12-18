"""Repository interface shared by the in-memory and DynamoDB backends."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Generic, TypeVar

from app.models.air_quality import ForecastSeries, ForecastSnapshotRecord, ObservedAQIRecord
from app.models.discovery import DiscoveredGround
from app.models.ground import Ground
from app.models.practice_session import PracticeSession
from app.models.recommendation import NotificationSubscription

T = TypeVar("T")


@dataclass(frozen=True)
class HistoryPage(Generic[T]):
    """One chronologically ordered page of history records."""

    items: list[T] = field(default_factory=list)
    next_cursor: str | None = None
    has_more: bool = False


class Repository(ABC):
    # Grounds
    @abstractmethod
    def put_ground(self, ground: Ground, *, overwrite: bool = False) -> bool: ...

    @abstractmethod
    def get_ground(self, ground_id: str) -> Ground | None: ...

    @abstractmethod
    def list_grounds(self, city: str | None = None) -> list[Ground]: ...

    # Discovered grounds (verification lifecycle)
    @abstractmethod
    def put_discovered_ground(self, record: DiscoveredGround, *, overwrite: bool = False) -> bool: ...

    @abstractmethod
    def get_discovered_ground(self, discovery_id: str) -> DiscoveredGround | None: ...

    @abstractmethod
    def list_discovered_grounds(
        self,
        *,
        status: str | None = None,
        limit: int = 100,
    ) -> list[DiscoveredGround]: ...

    @abstractmethod
    def update_discovered_ground(
        self, record: DiscoveredGround, *, expected_version: int
    ) -> bool: ...

    # Forecasts
    @abstractmethod
    def put_forecast_series(
        self,
        series: ForecastSeries,
        *,
        expires_at: int | None = None,
        snapshot_expires_at: int | None = None,
    ) -> int:
        """Store current forecast slots and keep dated forecast-run snapshots."""
        ...

    @abstractmethod
    def get_forecast_series(self, ground_id: str) -> ForecastSeries | None: ...

    @abstractmethod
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
        """Return forecast snapshots ordered by target time, then run time (ascending)."""
        ...

    # Observed AQI
    @abstractmethod
    def put_observed(self, record: ObservedAQIRecord) -> bool: ...

    @abstractmethod
    def get_latest_observed(self, ground_id: str) -> ObservedAQIRecord | None: ...

    @abstractmethod
    def list_observations(
        self,
        ground_id: str,
        *,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int = 100,
        cursor: str | None = None,
    ) -> HistoryPage[ObservedAQIRecord]:
        """Return observed AQI records in chronological ascending order."""
        ...

    # Recommendations cache
    @abstractmethod
    def save_recommendation(
        self,
        *,
        recommendation_key: str,
        recommendation_type: str,
        payload: dict[str, Any],
        computed_at: datetime,
        expires_at: int | None = None,
    ) -> None: ...

    @abstractmethod
    def get_latest_recommendation(self, recommendation_key: str) -> dict[str, Any] | None: ...

    # Notification preferences
    @abstractmethod
    def put_subscription(self, subscription: NotificationSubscription) -> None:
        """Unconditional write for seeding and tests. Runtime code uses the conditional methods."""
        ...

    @abstractmethod
    def create_subscription(self, subscription: NotificationSubscription) -> bool:
        """Create only if the subscription does not exist. Returns False on a duplicate."""
        ...

    @abstractmethod
    def update_subscription(self, subscription: NotificationSubscription, *, expected_version: int) -> bool:
        """Replace only if the stored version equals expected_version. Increments version on success."""
        ...

    @abstractmethod
    def get_subscription(self, ground_id: str, subscription_id: str) -> NotificationSubscription | None: ...

    @abstractmethod
    def find_subscription_by_owner(self, ground_id: str, owner_sub: str) -> NotificationSubscription | None:
        """Return the active (or newest) subscription for a ground owned by a verified identity."""
        ...

    @abstractmethod
    def list_subscriptions(self, ground_id: str, *, active_only: bool = True) -> list[NotificationSubscription]: ...

    # Practice sessions (owner-scoped; never queried across owners)
    @abstractmethod
    def create_practice_session(self, session: PracticeSession) -> bool:
        """Create only if the owner's session does not exist. Returns False on a duplicate."""
        ...

    @abstractmethod
    def get_practice_session(self, owner_sub: str, session_id: str) -> PracticeSession | None: ...

    @abstractmethod
    def list_practice_sessions(self, owner_sub: str) -> list[PracticeSession]:
        """Return only the verified owner's sessions, newest first."""
        ...

    @abstractmethod
    def update_practice_session(self, session: PracticeSession, *, expected_version: int) -> bool:
        """Replace only if the stored version equals expected_version. Increments version on success."""
        ...

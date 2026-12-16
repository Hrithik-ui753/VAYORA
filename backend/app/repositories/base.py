"""Repository interface shared by the in-memory and DynamoDB backends."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any

from app.models.air_quality import ForecastSeries, ObservedAQIRecord
from app.models.ground import Ground
from app.models.recommendation import NotificationSubscription


class Repository(ABC):
    # Grounds
    @abstractmethod
    def put_ground(self, ground: Ground, *, overwrite: bool = False) -> bool: ...

    @abstractmethod
    def get_ground(self, ground_id: str) -> Ground | None: ...

    @abstractmethod
    def list_grounds(self, city: str | None = None) -> list[Ground]: ...

    # Forecasts
    @abstractmethod
    def put_forecast_series(self, series: ForecastSeries, *, expires_at: int | None = None) -> int: ...

    @abstractmethod
    def get_forecast_series(self, ground_id: str) -> ForecastSeries | None: ...

    # Observed AQI
    @abstractmethod
    def put_observed(self, record: ObservedAQIRecord) -> bool: ...

    @abstractmethod
    def get_latest_observed(self, ground_id: str) -> ObservedAQIRecord | None: ...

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

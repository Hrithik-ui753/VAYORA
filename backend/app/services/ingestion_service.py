"""Scheduled ingestion workflow.

For each registered ground:
1. Fetch and validate the hourly forecast.
2. Normalize and store forecast slots.
3. Fetch, validate and store the latest observed CPCB record (when available).
4. Evaluate material change and publish notifications.

A failure for one source or one ground is logged and does not stop other grounds.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any, Protocol

from app.config import Settings
from app.errors import NotFoundError
from app.models.ground import Ground
from app.repositories.base import Repository
from app.services.cpcb_provider import ObservedProvider
from app.services.data_validator import DataValidator
from app.services.http_client import ProviderError
from app.services.intelligence_service import IntelligenceService
from app.services.notification_service import NotificationService
from app.utils.datetime_utils import epoch_seconds, to_iso, utc_now
from app.utils.logging import get_logger

logger = get_logger(__name__)


class ForecastProvider(Protocol):
    def fetch_forecast(self, ground: Ground): ...


class IngestionService:
    def __init__(
        self,
        repository: Repository,
        settings: Settings,
        forecast_provider: ForecastProvider,
        observed_provider: ObservedProvider,
        validator: DataValidator,
        notification_service: NotificationService,
        intelligence_service: IntelligenceService,
        *,
        now_fn=utc_now,
    ) -> None:
        self.repository = repository
        self.settings = settings
        self.forecast_provider = forecast_provider
        self.observed_provider = observed_provider
        self.validator = validator
        self.notification_service = notification_service
        self.intelligence_service = intelligence_service
        self.now_fn = now_fn

    def run(self, *, ground_id: str | None = None) -> dict[str, Any]:
        started = self.now_fn()
        deadline = started + timedelta(seconds=self.settings.ingestion_time_budget_seconds)
        if ground_id:
            ground = self.repository.get_ground(ground_id)
            if ground is None:
                raise NotFoundError(
                    f"Ground '{ground_id}' was not found.",
                    details={"ground_id": ground_id},
                    code="GROUND_NOT_FOUND",
                )
            grounds = [ground]
        else:
            grounds = self.repository.list_grounds()

        results: list[dict[str, Any]] = []
        skipped_deadline = 0
        for ground in grounds:
            if self.now_fn() >= deadline:
                # Stop before the Lambda timeout so unfinished grounds are reported, not killed.
                skipped_deadline += 1
                results.append(self._skipped_result(ground))
                logger.warning(
                    "ingestion_ground_skipped_deadline",
                    extra={"event": "ingestion_ground_skipped_deadline", "ground_id": ground.ground_id},
                )
                continue
            results.append(self._ingest_ground(ground))
        finished = self.now_fn()
        summary = {
            "event": "ingestion_completed",
            "status": "completed",
            "data_mode": "mock" if self.settings.mock_mode else "live",
            "started_at": to_iso(started),
            "finished_at": to_iso(finished),
            "ground_count": len(grounds),
            "grounds_skipped_deadline": skipped_deadline,
            "forecast_stored": sum(1 for item in results if item["forecast"]["status"] == "stored"),
            "forecast_failed": sum(1 for item in results if item["forecast"]["status"] == "failed"),
            "observed_stored": sum(1 for item in results if item["observed"]["status"] == "stored"),
            "observed_duplicate": sum(1 for item in results if item["observed"]["status"] == "duplicate"),
            "observed_unavailable": sum(
                1 for item in results if item["observed"]["status"] in ("unavailable", "not_configured")
            ),
            "notifications_published": sum(
                1
                for item in results
                for outcome in item.get("notifications", [])
                if outcome.get("status") == "published"
            ),
            "results": results,
        }
        logger.info(
            "ingestion_completed",
            extra={
                "event": "ingestion_completed",
                "ground_count": summary["ground_count"],
                "forecast_stored": summary["forecast_stored"],
                "forecast_failed": summary["forecast_failed"],
                "observed_stored": summary["observed_stored"],
                "notifications_published": summary["notifications_published"],
                "data_mode": summary["data_mode"],
            },
        )
        return summary

    @staticmethod
    def _skipped_result(ground: Ground) -> dict[str, Any]:
        return {
            "ground_id": ground.ground_id,
            "ground_name": ground.ground_name,
            "forecast": {
                "status": "skipped_deadline",
                "message": "Ingestion time budget was reached before this ground was processed.",
            },
            "observed": {
                "status": "skipped_deadline",
                "message": "Ingestion time budget was reached before this ground was processed.",
            },
            "notifications": [],
        }

    def _ingest_ground(self, ground: Ground) -> dict[str, Any]:
        now = self.now_fn()
        result: dict[str, Any] = {
            "ground_id": ground.ground_id,
            "ground_name": ground.ground_name,
            "forecast": {"status": "not_attempted"},
            "observed": {"status": "not_attempted"},
            "notifications": [],
        }

        # ---------------------------------------------------------- forecast
        try:
            series = self.forecast_provider.fetch_forecast(ground)
            expires_at = epoch_seconds(now) + self.settings.forecast_ttl_hours * 3600
            snapshot_expires_at = (
                epoch_seconds(now) + self.settings.forecast_snapshot_retention_days * 86400
            )
            stored_count = self.repository.put_forecast_series(
                series, expires_at=expires_at, snapshot_expires_at=snapshot_expires_at
            )
            result["forecast"] = {
                "status": "stored",
                "source": series.source,
                "source_type": series.source_type,
                "is_mock": series.is_mock,
                "fetched_at": to_iso(series.fetched_at),
                "slot_count": stored_count,
                "validation_status": series.validation_status.value,
                "warnings": series.warnings,
            }
            logger.info(
                "forecast_stored",
                extra={
                    "event": "forecast_stored",
                    "ground_id": ground.ground_id,
                    "slot_count": stored_count,
                    "source": series.source,
                    "validation_status": series.validation_status.value,
                    "is_mock": series.is_mock,
                },
            )
        except ProviderError as exc:
            result["forecast"] = {"status": "failed", "error": exc.to_dict()}
            logger.error(
                "forecast_ingestion_failed",
                extra={
                    "event": "forecast_ingestion_failed",
                    "ground_id": ground.ground_id,
                    "error": exc.to_dict(),
                },
            )
        except Exception as exc:  # noqa: BLE001 - one ground must not stop the run
            result["forecast"] = {
                "status": "failed",
                "error": {"category": "unexpected_error", "message": f"{type(exc).__name__}: {exc}"},
            }
            logger.exception(
                "forecast_ingestion_unexpected_error",
                extra={"event": "forecast_ingestion_unexpected_error", "ground_id": ground.ground_id},
            )

        # ---------------------------------------------------------- observed
        try:
            records = self.observed_provider.fetch_observed(ground)
            if not records:
                result["observed"] = {
                    "status": "unavailable",
                    "message": "No matching CPCB/OGD observed reading was found; this ground is forecast-only.",
                }
                logger.info(
                    "observed_unavailable",
                    extra={"event": "observed_unavailable", "ground_id": ground.ground_id},
                )
            else:
                record = records[0]
                inserted = self.repository.put_observed(record)
                result["observed"] = {
                    "status": "stored" if inserted else "duplicate",
                    "source": record.source,
                    "source_type": record.source_type,
                    "is_mock": record.is_mock,
                    "station_name": record.station_name,
                    "station_distance_km": record.station_distance_km,
                    "observed_at": to_iso(record.observed_at),
                    "cpcb_aqi": record.cpcb_aqi,
                    "validation_status": record.validation_status.value,
                    "warnings": record.warnings,
                }
                logger.info(
                    "observed_processed",
                    extra={
                        "event": "observed_processed",
                        "ground_id": ground.ground_id,
                        "inserted": inserted,
                        "source": record.source,
                        "is_mock": record.is_mock,
                    },
                )
        except ProviderError as exc:
            if exc.category == "not_configured":
                result["observed"] = {"status": "not_configured", "message": exc.message}
                logger.info(
                    "observed_not_configured",
                    extra={"event": "observed_not_configured", "ground_id": ground.ground_id, "provider_message": exc.message},
                )
            else:
                result["observed"] = {"status": "failed", "error": exc.to_dict()}
                logger.error(
                    "observed_ingestion_failed",
                    extra={"event": "observed_ingestion_failed", "ground_id": ground.ground_id, "error": exc.to_dict()},
                )
        except Exception as exc:  # noqa: BLE001 - observed failure must not stop the run
            result["observed"] = {
                "status": "failed",
                "error": {"category": "unexpected_error", "message": f"{type(exc).__name__}: {exc}"},
            }
            logger.exception(
                "observed_ingestion_unexpected_error",
                extra={"event": "observed_ingestion_unexpected_error", "ground_id": ground.ground_id},
            )

        # ---------------------------------------------------------- alerts
        try:
            if not self.repository.list_subscriptions(ground.ground_id, active_only=True):
                result["notifications"] = []
            else:
                score, windows = self.intelligence_service.evaluate_ground_for_alerts(ground, now=self.now_fn())
                outcomes = self.notification_service.process_ground(ground, score, windows)
                result["notifications"] = outcomes
        except Exception as exc:  # noqa: BLE001 - alerts must not fail ingestion
            result["notifications"] = []
            result["notification_error"] = f"{type(exc).__name__}: {exc}"
            logger.exception(
                "notification_evaluation_failed",
                extra={"event": "notification_evaluation_failed", "ground_id": ground.ground_id},
            )

        return result

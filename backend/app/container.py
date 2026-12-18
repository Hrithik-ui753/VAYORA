"""Composition root: choose providers and repositories from settings."""

from __future__ import annotations

from typing import Any, Callable

from app.config import Settings, get_settings
from app.models.ground import GroundCreate
from app.repositories.base import Repository
from app.repositories.memory_repository import InMemoryRepository
from app.sample_data import SAMPLE_GROUNDS
from app.services.confidence_engine import ConfidenceEngine
from app.services.cpcb_provider import CPCBOGDProvider
from app.services.data_validator import DataValidator
from app.services.discovery_service import DiscoveryService
from app.services.ground_service import GroundService
from app.services.ground_verification_service import GroundVerificationService
from app.services.historical_conditions_service import HistoricalConditionsService
from app.services.environmental_coverage_service import EnvironmentalCoverageService
from app.services.forecast_accuracy_service import ForecastAccuracyService
from app.services.ingestion_service import IngestionService
from app.services.intelligence_service import IntelligenceService
from app.services.microclimate_service import MicroclimateService
from app.services.mock_providers import MockForecastProvider, MockObservedProvider
from app.services.notification_service import (
    LoggingPublisher,
    NotificationDeliveryRegistrar,
    NotificationPublisher,
    NotificationService,
    SnsPublisher,
    SnsSubscriptionManager,
)
from app.services.open_meteo import OpenMeteoProvider
from app.services.places.overpass import OverpassPlacesProvider
from app.services.practice_session_service import PracticeSessionService
from app.services.practice_window_engine import PracticeWindowEngine
from app.services.ranking_engine import RankingEngine
from app.utils.datetime_utils import utc_now
from app.utils.logging import get_logger

logger = get_logger(__name__)


class Container:
    def __init__(
        self,
        settings: Settings,
        *,
        repository: Repository | None = None,
        forecast_provider: Any | None = None,
        observed_provider: Any | None = None,
        places_provider: Any | None = None,
        publisher: NotificationPublisher | None = None,
        registrar: NotificationDeliveryRegistrar | None = None,
        now_fn: Callable = utc_now,
    ) -> None:
        self.settings = settings
        self.now_fn = now_fn
        self.validator = DataValidator(settings.default_timezone)

        if repository is not None:
            self.repository = repository
        elif settings.storage_backend == "dynamodb":
            from app.repositories.dynamodb_repository import DynamoDBRepository

            self.repository = DynamoDBRepository(settings)
        else:
            self.repository = InMemoryRepository(now_fn=now_fn)

        if forecast_provider is not None:
            self.forecast_provider = forecast_provider
        elif settings.mock_mode:
            self.forecast_provider = MockForecastProvider(settings, validator=self.validator, now_fn=now_fn)
        else:
            self.forecast_provider = OpenMeteoProvider(settings, validator=self.validator, now_fn=now_fn)

        if observed_provider is not None:
            self.observed_provider = observed_provider
        elif settings.mock_mode:
            self.observed_provider = MockObservedProvider(settings, now_fn=now_fn)
        else:
            self.observed_provider = CPCBOGDProvider(settings, validator=self.validator, now_fn=now_fn)

        if places_provider is not None:
            self.places_provider = places_provider
        elif settings.places_provider == "overpass":
            self.places_provider = OverpassPlacesProvider(settings)
        else:
            self.places_provider = None

        if publisher is not None:
            self.publisher = publisher
        elif settings.mock_mode:
            self.publisher = LoggingPublisher()
        else:
            self.publisher = SnsPublisher(settings)

        if registrar is not None:
            self.registrar: NotificationDeliveryRegistrar | None = registrar
        elif not settings.mock_mode and publisher is None:
            self.registrar = SnsSubscriptionManager(settings)
        else:
            self.registrar = None

        self.ground_service = GroundService(self.repository, now_fn=now_fn)
        self.ground_verification_service = GroundVerificationService(self.repository, now_fn=now_fn)
        self.confidence_engine = ConfidenceEngine(settings)
        self.ranking_engine = RankingEngine(
            settings, confidence_engine=self.confidence_engine, validator=self.validator, now_fn=now_fn
        )
        self.window_engine = PracticeWindowEngine(
            settings, confidence_engine=self.confidence_engine, validator=self.validator, now_fn=now_fn
        )
        self.intelligence_service = IntelligenceService(
            self.repository,
            settings,
            self.ranking_engine,
            self.window_engine,
            validator=self.validator,
            now_fn=now_fn,
        )
        self.microclimate_service = MicroclimateService(
            self.repository,
            settings,
            now_fn=now_fn,
        )
        self.discovery_service = DiscoveryService(
            self.repository,
            settings,
            self.places_provider,
            forecast_provider=self.forecast_provider,
            observed_provider=self.observed_provider,
            now_fn=now_fn,
        )
        self.historical_conditions_service = HistoricalConditionsService(
            self.repository,
            settings,
            microclimate_service=self.microclimate_service,
            now_fn=now_fn,
        )
        self.environmental_coverage_service = EnvironmentalCoverageService(
            self.repository, settings, now_fn=now_fn
        )
        self.forecast_accuracy_service = ForecastAccuracyService(
            self.repository, settings, now_fn=now_fn
        )
        self.notification_service = NotificationService(
            self.repository,
            settings,
            publisher=self.publisher,
            registrar=self.registrar,
            now_fn=now_fn,
        )
        self.practice_session_service = PracticeSessionService(
            self.repository,
            settings,
            self.ground_service,
            self.window_engine,
            self.confidence_engine,
            validator=self.validator,
            now_fn=now_fn,
        )
        self.ingestion_service = IngestionService(
            self.repository,
            settings,
            self.forecast_provider,
            self.observed_provider,
            self.validator,
            self.notification_service,
            self.intelligence_service,
            now_fn=now_fn,
        )

    def seed_mock_if_needed(self) -> None:
        """Populate local mock grounds and data when mock mode is on and the registry is empty."""
        if self.settings.deployed:
            return
        if not self.settings.mock_mode or not self.settings.auto_seed_mock:
            return
        if self.repository.list_grounds():
            return
        logger.info("mock_seed_started", extra={"event": "mock_seed_started"})
        for payload in SAMPLE_GROUNDS:
            if self.repository.get_ground(payload.ground_id or "") is None:
                self.ground_service.add_ground(GroundCreate.model_validate(payload.model_dump()))
        summary = self.ingestion_service.run()
        logger.info(
            "mock_seed_completed",
            extra={
                "event": "mock_seed_completed",
                "ground_count": summary["ground_count"],
                "forecast_stored": summary["forecast_stored"],
                "observed_stored": summary["observed_stored"],
            },
        )


def build_container(
    settings: Settings | None = None,
    *,
    repository: Repository | None = None,
    forecast_provider: Any | None = None,
    observed_provider: Any | None = None,
    places_provider: Any | None = None,
    publisher: NotificationPublisher | None = None,
    registrar: NotificationDeliveryRegistrar | None = None,
    now_fn: Callable = utc_now,
) -> Container:
    return Container(
        settings or get_settings(),
        repository=repository,
        forecast_provider=forecast_provider,
        observed_provider=observed_provider,
        places_provider=places_provider,
        publisher=publisher,
        registrar=registrar,
        now_fn=now_fn,
    )

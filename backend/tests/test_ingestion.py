"""Tests for mock ingestion, failure isolation and the ingestion Lambda entry point."""

from __future__ import annotations

from datetime import timedelta

import pytest

from app.config import Settings
from app.container import build_container
from app.handlers.ingest_handler import _extract_ground_id
from app.repositories.memory_repository import InMemoryRepository
from app.services.http_client import ProviderError
from app.services.mock_providers import MockForecastProvider, MockObservedProvider
from tests.conftest import FIXED_NOW, make_ground, make_series


class FakePublisher:
    def __init__(self) -> None:
        self.messages: list[dict] = []

    def publish(self, *, subject: str, message: str, attributes: dict[str, str]) -> str:
        self.messages.append({"subject": subject, "message": message, "attributes": attributes})
        return f"fake-message-{len(self.messages)}"


class StaticForecastProvider:
    def __init__(self, factory):
        self.factory = factory
        self.calls: list[str] = []

    def fetch_forecast(self, ground):
        self.calls.append(ground.ground_id)
        return self.factory(ground)


def _mock_container(
    settings,
    *,
    auto_seed=False,
    now_fn=lambda: FIXED_NOW,
    publisher=None,
    repository=None,
    forecast_provider=None,
    observed_provider=None,
):
    cfg = settings.model_copy(update={"auto_seed_mock": auto_seed})
    return build_container(
        cfg,
        repository=repository or InMemoryRepository(),
        forecast_provider=forecast_provider,
        observed_provider=observed_provider,
        publisher=publisher,
        now_fn=now_fn,
    )


def test_mock_ingestion_stores_marked_data_and_rerun_is_idempotent(settings):
    container = _mock_container(settings)
    g1 = container.ground_service.add_ground(
        {"ground_id": "g1", "ground_name": "Ground One", "city": "Bengaluru", "latitude": 12.97,
         "longitude": 77.59, "address": "Test", "nearest_monitoring_station_id": "MOCK-1"}
    )
    container.ground_service.add_ground(
        {"ground_id": "g2", "ground_name": "Ground Two", "city": "Bengaluru", "latitude": 12.98,
         "longitude": 77.60, "address": "Test", "nearest_monitoring_station_id": None}
    )

    summary = container.ingestion_service.run()

    assert summary["status"] == "completed"
    assert summary["data_mode"] == "mock"
    assert summary["ground_count"] == 2
    assert summary["forecast_stored"] == 2
    assert summary["forecast_failed"] == 0
    assert summary["observed_stored"] == 1
    assert summary["observed_unavailable"] == 1

    series = container.repository.get_forecast_series("g1")
    assert series is not None
    assert len(series.slots) == 48
    assert series.is_mock is True
    assert series.source == "mock_open_meteo_synthetic"
    assert series.source_type == "synthetic_forecast"
    assert series.slots[0].forecast_at == FIXED_NOW
    assert all(slot.validation_status.value == "valid" for slot in series.slots)

    observed = container.repository.get_latest_observed("g1")
    assert observed is not None
    assert observed.is_mock is True
    assert observed.source_type == "synthetic_observed"
    assert 0 <= observed.cpcb_aqi <= 500
    assert observed.cpcb_aqi == max(observed.pollutant_subindices.values())
    assert observed.station_distance_km is not None
    assert container.repository.get_latest_observed("g2") is None

    forecast_result = next(item for item in summary["results"] if item["ground_id"] == "g1")["forecast"]
    assert forecast_result["is_mock"] is True
    observed_result = next(item for item in summary["results"] if item["ground_id"] == "g1")["observed"]
    assert observed_result["is_mock"] is True
    g2_observed = next(item for item in summary["results"] if item["ground_id"] == "g2")["observed"]
    assert g2_observed["status"] == "unavailable"

    # Run again at the same time: forecast slots overwrite by deterministic key; observed duplicates are rejected.
    second = container.ingestion_service.run()
    assert second["forecast_stored"] == 2
    assert second["observed_stored"] == 0
    assert second["observed_duplicate"] == 1
    assert second["observed_unavailable"] == 1
    assert len(container.repository.get_forecast_series("g1").slots) == 48


def test_forecast_failure_for_one_ground_does_not_stop_others(settings):
    mock_forecast = MockForecastProvider(settings, now_fn=lambda: FIXED_NOW)
    mock_observed = MockObservedProvider(settings, now_fn=lambda: FIXED_NOW)

    class FlakyForecast:
        def fetch_forecast(self, ground):
            if ground.ground_id == "g1":
                raise ProviderError("upstream timeout", provider="test", category="timeout", retryable=True, attempts=3)
            return mock_forecast.fetch_forecast(ground)

    class FlakyObserved:
        def fetch_observed(self, ground):
            if ground.ground_id == "g2":
                raise RuntimeError("observed provider exploded")
            return mock_observed.fetch_observed(ground)

    container = _mock_container(
        settings, forecast_provider=FlakyForecast(), observed_provider=FlakyObserved()
    )
    for ground_id in ("g1", "g2"):
        container.ground_service.add_ground(
            {"ground_id": ground_id, "ground_name": f"Ground {ground_id}", "city": "Bengaluru",
             "latitude": 12.97, "longitude": 77.59, "address": "Test", "nearest_monitoring_station_id": "MOCK-1"}
        )

    summary = container.ingestion_service.run()

    assert summary["ground_count"] == 2
    assert summary["forecast_stored"] == 1
    assert summary["forecast_failed"] == 1
    assert summary["observed_stored"] == 1
    results = {item["ground_id"]: item for item in summary["results"]}

    # g1: forecast failed, but observed data still stored.
    assert results["g1"]["forecast"]["status"] == "failed"
    assert results["g1"]["forecast"]["error"]["category"] == "timeout"
    assert results["g1"]["observed"]["status"] == "stored"
    assert container.repository.get_forecast_series("g1") is None
    assert container.repository.get_latest_observed("g1") is not None

    # g2: observed provider crashed, but forecast was still stored.
    assert results["g2"]["forecast"]["status"] == "stored"
    assert results["g2"]["observed"]["status"] == "failed"
    assert "RuntimeError" in results["g2"]["observed"]["error"]["message"]
    assert container.repository.get_forecast_series("g2") is not None
    assert container.repository.get_latest_observed("g2") is None


def test_unconfigured_observed_provider_does_not_fail_ingestion(settings):
    mock_series = MockForecastProvider(settings, now_fn=lambda: FIXED_NOW)
    provider = StaticForecastProvider(lambda ground: mock_series.fetch_forecast(ground))
    live_like = Settings(
        _env_file=None,
        mock_mode=False,
        storage_backend="memory",
        auto_seed_mock=False,
        log_level="CRITICAL",
        cpcb_enabled=False,
    )
    # Build with explicit providers: mock forecast + real CPCB adapter (not configured).
    from app.services.cpcb_provider import CPCBOGDProvider

    container = build_container(
        live_like,
        repository=InMemoryRepository(),
        forecast_provider=provider,
        observed_provider=CPCBOGDProvider(live_like, now_fn=lambda: FIXED_NOW),
        publisher=FakePublisher(),
        now_fn=lambda: FIXED_NOW,
    )
    container.ground_service.add_ground(
        {"ground_id": "g1", "ground_name": "Ground One", "city": "Bengaluru", "latitude": 12.97,
         "longitude": 77.59, "address": "Test", "nearest_monitoring_station_id": None}
    )
    summary = container.ingestion_service.run()
    result = summary["results"][0]
    assert result["forecast"]["status"] == "stored"
    assert result["observed"]["status"] == "not_configured"
    assert summary["forecast_stored"] == 1
    assert summary["observed_unavailable"] == 1
    # The injected provider returned test data marked as mock; nothing is relabelled live.
    series = container.repository.get_forecast_series("g1")
    assert series is not None and series.is_mock is True


def test_missing_series_warnings_survive_repository_round_trip(settings):
    repo = InMemoryRepository()
    ground = make_ground("g1")
    partial = make_series(ground, hours=24, ozone=[None if index == 0 else 50.0 for index in range(24)])
    assert partial.validation_status.value == "partially_valid"
    repo.put_forecast_series(partial)
    restored = repo.get_forecast_series("g1")
    assert restored is not None
    assert restored.validation_status.value == "partially_valid"
    assert restored.warnings == partial.warnings
    assert restored.slots[0].ozone is None
    assert restored.slots[1].ozone == 50.0


def test_ingestion_handler_reads_ground_id_from_event_shapes():
    assert _extract_ground_id(None) is None
    assert _extract_ground_id({}) is None
    assert _extract_ground_id({"ground_id": "g1"}) == "g1"
    assert _extract_ground_id({"detail": {"ground_id": "g2"}}) == "g2"
    assert _extract_ground_id({"detail": {"ground_id": "  "}}) is None
    assert _extract_ground_id({"ground_id": 123}) is None


def test_seed_mock_if_needed_populates_three_demo_grounds_once(settings):
    container = _mock_container(settings, auto_seed=True)
    container.seed_mock_if_needed()
    grounds = container.repository.list_grounds()
    assert len(grounds) == 3
    assert all("Demo" in ground.ground_name for ground in grounds)
    assert all("not a real venue" in ground.address for ground in grounds)
    assert len(container.repository.get_forecast_series("sample-ground-blr-1").slots) == 48
    assert container.repository.get_latest_observed("sample-ground-blr-1") is not None
    assert container.repository.get_latest_observed("sample-ground-blr-3") is None
    # A second call does nothing.
    count_before = len(container.repository.list_grounds())
    container.seed_mock_if_needed()
    assert len(container.repository.list_grounds()) == count_before == 3


def test_ingestion_stops_before_lambda_timeout_and_reports_skipped_grounds(settings):
    clock = {"now": FIXED_NOW}
    mock_forecast = MockForecastProvider(settings, now_fn=lambda: FIXED_NOW)

    class SlowForecast:
        def fetch_forecast(self, ground):
            clock["now"] = clock["now"] + timedelta(seconds=60)
            return mock_forecast.fetch_forecast(ground)

    class EmptyObserved:
        def fetch_observed(self, ground):
            return []

    cfg = settings.model_copy(update={"ingestion_time_budget_seconds": 100.0})
    container = build_container(
        cfg,
        repository=InMemoryRepository(),
        forecast_provider=SlowForecast(),
        observed_provider=EmptyObserved(),
        publisher=FakePublisher(),
        now_fn=lambda: clock["now"],
    )
    for ground_id in ("g1", "g2", "g3"):
        container.ground_service.add_ground(
            {"ground_id": ground_id, "ground_name": f"Ground {ground_id}", "city": "Bengaluru",
             "latitude": 12.97, "longitude": 77.59, "address": "Test", "nearest_monitoring_station_id": None}
        )

    summary = container.ingestion_service.run()

    assert summary["ground_count"] == 3
    assert summary["forecast_stored"] == 2
    assert summary["grounds_skipped_deadline"] == 1
    assert [item["forecast"]["status"] for item in summary["results"]] == [
        "stored",
        "stored",
        "skipped_deadline",
    ]
    assert summary["results"][2]["observed"]["status"] == "skipped_deadline"
    assert container.repository.get_forecast_series("g3") is None


def test_ingestion_skips_alert_scoring_when_no_subscriptions_exist(settings):
    container = _mock_container(settings)
    container.ground_service.add_ground(
        {"ground_id": "g1", "ground_name": "Ground One", "city": "Bengaluru", "latitude": 12.97,
         "longitude": 77.59, "address": "Test", "nearest_monitoring_station_id": "MOCK-1"}
    )
    calls = {"count": 0}
    original = container.intelligence_service.evaluate_ground_for_alerts

    def spy(*args, **kwargs):
        calls["count"] += 1
        return original(*args, **kwargs)

    container.intelligence_service.evaluate_ground_for_alerts = spy
    summary = container.ingestion_service.run()
    assert summary["forecast_stored"] == 1
    assert calls["count"] == 0
    assert summary["results"][0]["notifications"] == []


def test_ingestion_sends_baseline_then_material_change_alert_and_suppresses_repeat(settings):
    repo = InMemoryRepository()
    publisher = FakePublisher()
    clock = {"now": FIXED_NOW}
    clean_series = {
        "g1": lambda ground: make_series(ground, pm2_5=15.0, pm10=25.0, ozone=30.0, nitrogen_dioxide=5.0, is_mock=True)
    }
    dirty_series = {
        "g1": lambda ground: make_series(ground, pm2_5=115.0, pm10=240.0, ozone=190.0, nitrogen_dioxide=95.0, is_mock=True)
    }

    def run(provider, now):
        container = build_container(
            settings,
            repository=repo,
            forecast_provider=provider,
            publisher=publisher,
            now_fn=lambda: now,
        )
        return container

    first = run(StaticForecastProvider(clean_series["g1"]), FIXED_NOW)
    first.ground_service.add_ground(
        {"ground_id": "g1", "ground_name": "Ground One", "city": "Bengaluru", "latitude": 12.97,
         "longitude": 77.59, "address": "Test", "nearest_monitoring_station_id": "MOCK-1"}
    )
    from app.models.recommendation import NotificationSubscriptionRequest

    subscription = first.notification_service.subscribe(
        NotificationSubscriptionRequest(ground_id="g1", email="demo@example.com", score_change_threshold=8)
    )
    baseline = first.ingestion_service.run()
    assert baseline["notifications_published"] == 0
    assert baseline["results"][0]["notifications"][0]["status"] == "baseline_recorded"
    assert publisher.messages == []
    baseline_score = repo.get_subscription("g1", subscription.subscription_id).last_notified_score
    assert baseline_score is not None

    # One hour later, conditions get much worse: score moves past the threshold and one alert is sent.
    later = FIXED_NOW + timedelta(hours=1)
    second = run(StaticForecastProvider(dirty_series["g1"]), later)
    changed = second.ingestion_service.run()
    assert changed["notifications_published"] == 1
    outcome = changed["results"][0]["notifications"][0]
    assert outcome["status"] == "published"
    assert "ground_score_changed" in outcome["reasons"]
    assert len(publisher.messages) == 1
    alert = publisher.messages[0]
    assert "Ground One" in alert["message"]
    assert "not a medical safety rating" in alert["message"].lower()
    assert alert["attributes"]["ground_id"] == "g1"
    after = repo.get_subscription("g1", subscription.subscription_id)
    assert after.last_notified_score < baseline_score
    assert after.last_notified_at == later

    # Same conditions again immediately: no new alert.
    third = run(StaticForecastProvider(dirty_series["g1"]), later + timedelta(hours=1))
    repeated = third.ingestion_service.run()
    assert repeated["notifications_published"] == 0
    assert repeated["results"][0]["notifications"][0]["status"] == "skipped_no_material_change"
    assert len(publisher.messages) == 1

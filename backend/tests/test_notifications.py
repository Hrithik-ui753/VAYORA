"""Tests for notification preferences, material-change rules, cooldown and SNS publishing."""

from __future__ import annotations

from datetime import timedelta

import pytest

from app.config import Settings
from app.errors import NotFoundError
from app.models.ground import GroundCreate
from app.models.recommendation import (
    NotificationSubscriptionRequest,
    PracticeWindowsResult,
)
from app.repositories.memory_repository import InMemoryRepository
from app.services.http_client import ProviderError
from app.services.notification_service import (
    LoggingPublisher,
    NotificationService,
    SnsPublisher,
    planning_status_for,
    sanitize_sns_subject,
)
from app.services.practice_window_engine import PracticeWindowEngine
from app.services.ranking_engine import RankingEngine
from tests.conftest import FIXED_NOW, make_ground, make_observed, make_series


class FakePublisher:
    def __init__(self, fail: bool = False) -> None:
        self.messages: list[dict] = []
        self.fail = fail

    def publish(self, *, subject: str, message: str, attributes: dict[str, str]) -> str:
        if self.fail:
            raise ProviderError("sns unavailable", provider="sns", category="server_error", retryable=True)
        self.messages.append({"subject": subject, "message": message, "attributes": attributes})
        return f"msg-{len(self.messages)}"


def _evaluate(settings, ground, *, aqi=None, forecast_score_values=(30.0, 60.0, 60.0, 20.0), fetched_at=FIXED_NOW, now=FIXED_NOW):
    observed = make_observed(ground, aqi=aqi, observed_at=now, fetched_at=now) if aqi is not None else None
    series = make_series(
        ground,
        pm2_5=5.0,
        pm10=10.0,
        ozone=10.0,
        nitrogen_dioxide=2.0,
        fetched_at=fetched_at,
        is_mock=True,
    )
    score = RankingEngine(settings, now_fn=lambda: now).compare_grounds(
        [ground], {"g1": series}, {"g1": observed}, now=now
    ).grounds[0]
    windows = PracticeWindowEngine(settings, now_fn=lambda: now).predict(ground, series, now=now)
    return score, windows


def _setup(settings, *, aqi=100.0, threshold=5.0):
    repo = InMemoryRepository()
    ground = GroundCreate(
        ground_id="g1", ground_name="Ground One", city="Bengaluru", latitude=12.97, longitude=77.59,
        address="Test", nearest_monitoring_station_id="STN-1",
    )
    from app.services.ground_service import GroundService

    ground_obj = GroundService(repo, now_fn=lambda: FIXED_NOW).add_ground(ground)
    publisher = FakePublisher()
    clock = {"now": FIXED_NOW}
    service = NotificationService(repo, settings, publisher=publisher, now_fn=lambda: clock["now"])
    subscription = service.subscribe(
        NotificationSubscriptionRequest(ground_id="g1", email="demo@example.com", score_change_threshold=threshold)
    )
    return repo, ground_obj, publisher, service, subscription, clock


def test_subscribe_creates_preference_and_validates_ground(settings):
    repo = InMemoryRepository()
    service = NotificationService(repo, settings, publisher=FakePublisher(), now_fn=lambda: FIXED_NOW)
    with pytest.raises(NotFoundError):
        service.subscribe(NotificationSubscriptionRequest(ground_id="ghost", email="demo@example.com"))

    from app.services.ground_service import GroundService

    GroundService(repo, now_fn=lambda: FIXED_NOW).add_ground(
        {"ground_id": "g1", "ground_name": "Ground One", "city": "Bengaluru", "latitude": 12.97,
         "longitude": 77.59, "address": "Test", "nearest_monitoring_station_id": None}
    )
    first = service.subscribe(
        NotificationSubscriptionRequest(ground_id="g1", email="Demo@Example.com")
    )
    assert first.email == "demo@example.com"
    assert first.score_change_threshold == settings.notification_score_change_threshold
    assert len(first.subscription_id) == 16

    second = service.subscribe(
        NotificationSubscriptionRequest(ground_id="g1", email="demo@example.com", score_change_threshold=22)
    )
    assert second.subscription_id == first.subscription_id
    assert second.created_at == first.created_at
    assert second.score_change_threshold == 22


def test_first_evaluation_records_baseline_without_sending(settings):
    repo, ground, publisher, service, subscription, clock = _setup(settings)
    score, windows = _evaluate(settings, ground, aqi=100.0)
    outcomes = service.process_ground(ground, score, windows)
    assert outcomes == [{"subscription_id": subscription.subscription_id, "status": "baseline_recorded"}]
    assert publisher.messages == []
    stored = repo.get_subscription("g1", subscription.subscription_id)
    assert stored.last_notified_score == score.score
    assert stored.last_planning_status == "observed_and_forecast"
    assert stored.last_notified_at is None
    assert not stored.last_alert_signature


def test_small_change_does_not_notify_and_large_change_notifies_once(settings):
    repo, ground, publisher, service, subscription, clock = _setup(settings, threshold=5.0)
    baseline_score, baseline_windows = _evaluate(settings, ground, aqi=100.0)
    service.process_ground(ground, baseline_score, baseline_windows)

    # A tiny score shift under the threshold is ignored.
    small_windows = baseline_windows.model_copy(deep=True)
    small_score = baseline_score.model_copy(deep=True)
    small_score.score = round((baseline_score.score or 0.0) - 1.0, 2)
    clock["now"] = FIXED_NOW + timedelta(minutes=5)
    outcomes = service.process_ground(ground, small_score, small_windows)
    assert outcomes[0]["status"] == "skipped_no_material_change"
    assert publisher.messages == []

    # A substantial score drop publishes one alert.
    clock["now"] = FIXED_NOW + timedelta(minutes=10)
    drop_score = baseline_score.model_copy(deep=True)
    drop_score.score = round(max(0.0, (baseline_score.score or 0.0) - 12.0), 2)
    outcomes = service.process_ground(ground, drop_score, baseline_windows)
    assert outcomes[0]["status"] == "published"
    assert "ground_score_changed" in outcomes[0]["reasons"]
    assert len(publisher.messages) == 1
    message = publisher.messages[0]["message"]
    assert "Ground One" in message
    assert "Planning status: observed_and_forecast" in message
    assert "Best forecast practice window:" in message
    assert "not a medical safety rating" in message.lower()
    assert "not measured readings" in message.lower() or "modelled estimates" in message.lower()
    alert_attrs = publisher.messages[0]["attributes"]
    assert alert_attrs == {
        "ground_id": "g1",
        "planning_status": "observed_and_forecast",
        "alert_type": "material_condition_change",
    }

    stored = repo.get_subscription("g1", subscription.subscription_id)
    assert stored.last_notified_score == drop_score.score
    assert stored.last_notified_at == clock["now"]
    assert stored.last_alert_signature.startswith("observed_and_forecast|")

    # Re-evaluating the same state does not repeat the alert.
    repeat = service.process_ground(ground, drop_score, baseline_windows)
    assert repeat[0]["status"] == "skipped_no_material_change"
    assert len(publisher.messages) == 1


def test_cooldown_suppresses_second_change_until_window_passes(settings):
    repo, ground, publisher, service, subscription, clock = _setup(settings, threshold=5.0)
    # Baseline.
    score, windows = _evaluate(settings, ground, aqi=100.0)
    service.process_ground(ground, score, windows)
    base_value = score.score

    # First material change (no previous alert, so cooldown does not block).
    clock["now"] = FIXED_NOW + timedelta(minutes=10)
    score1 = score.model_copy(deep=True)
    score1.score = round(base_value - 10.0, 2)
    assert service.process_ground(ground, score1, windows)[0]["status"] == "published"

    # Second material change 30 minutes later is inside the 180-minute cooldown.
    clock["now"] = FIXED_NOW + timedelta(minutes=40)
    score2 = score.model_copy(deep=True)
    score2.score = round(base_value - 25.0, 2)
    skipped = service.process_ground(ground, score2, windows)
    assert skipped[0]["status"] == "skipped_cooldown"
    assert skipped[0]["minutes_until_allowed"] == pytest.approx(150.0, abs=0.1)
    assert len(publisher.messages) == 1

    # After the cooldown the change is sent.
    clock["now"] = FIXED_NOW + timedelta(minutes=191)
    sent = service.process_ground(ground, score2, windows)
    assert sent[0]["status"] == "published"
    assert len(publisher.messages) == 2


def test_planning_status_change_triggers_even_when_score_does_not_move(settings):
    repo, ground, publisher, service, subscription, clock = _setup(settings)
    observed_score, windows = _evaluate(settings, ground, aqi=100.0)
    service.process_ground(ground, observed_score, windows)

    # Observations disappear (for example the station stops reporting): the ground becomes forecast-only.
    forecast_only_score, forecast_only_windows = _evaluate(settings, ground, aqi=None)
    clock["now"] = FIXED_NOW + timedelta(minutes=1)
    outcomes = service.process_ground(ground, forecast_only_score, forecast_only_windows)
    assert outcomes[0]["status"] == "published"
    assert "planning_status_changed" in outcomes[0]["reasons"]
    message = publisher.messages[0]["message"]
    assert "Planning status: forecast_only" in message
    assert "forecast-only" in message.lower()
    stored = repo.get_subscription("g1", subscription.subscription_id)
    assert stored.last_planning_status == "forecast_only"


def test_unavailable_ground_status_change_notifies(settings):
    repo, ground, publisher, service, subscription, clock = _setup(settings)
    score, windows = _evaluate(settings, ground, aqi=100.0)
    service.process_ground(ground, score, windows)

    unavailable = score.model_copy(deep=True)
    unavailable.available = False
    unavailable.score = None
    windows_unavailable = windows.model_copy(deep=True)
    windows_unavailable.available = False
    windows_unavailable.best_windows = []
    clock["now"] = FIXED_NOW + timedelta(minutes=2)
    outcomes = service.process_ground(ground, unavailable, windows_unavailable)
    assert outcomes[0]["status"] == "published"
    assert "planning_status_changed" in outcomes[0]["reasons"]
    message = publisher.messages[0]["message"]
    assert "Planning status: unavailable" in message
    assert "currently unranked" in message.lower()
    assert repo.get_subscription("g1", subscription.subscription_id).last_planning_status == "unavailable"


def test_no_subscribers_means_no_work(settings):
    repo = InMemoryRepository()
    ground = make_ground("g1")
    service = NotificationService(repo, settings, publisher=FakePublisher(), now_fn=lambda: FIXED_NOW)
    score, windows = _evaluate(settings, ground, aqi=100.0)
    assert service.process_ground(ground, score, windows) == []


def test_duplicate_signature_is_suppressed_even_after_cooldown(settings):
    repo, ground, publisher, service, subscription, clock = _setup(settings, threshold=5.0)
    score, windows = _evaluate(settings, ground, aqi=100.0)
    service.process_ground(ground, score, windows)
    base_value = score.score
    best_start = windows.best_windows[0].start.isoformat().replace("+00:00", "Z")

    clock["now"] = FIXED_NOW + timedelta(minutes=10)
    current = score.model_copy(deep=True)
    current.score = round(base_value - 12.0, 2)
    prospective_signature = f"observed_and_forecast|{round(current.score)}|{best_start}"

    # Simulate a prior alert with this exact signature, but an old baseline score and old timestamp.
    stored = repo.get_subscription("g1", subscription.subscription_id)
    repo.put_subscription(
        stored.model_copy(
            update={
                "last_alert_signature": prospective_signature,
                "last_notified_score": base_value,
                "last_notified_at": FIXED_NOW - timedelta(days=1),
                "last_planning_status": "observed_and_forecast",
            }
        )
    )
    outcomes = service.process_ground(ground, current, windows)
    assert outcomes[0]["status"] == "skipped_duplicate"
    assert publisher.messages == []


def test_publish_failure_does_not_update_state_and_can_retry(settings):
    repo, ground, publisher, service, subscription, clock = _setup(settings)
    score, windows = _evaluate(settings, ground, aqi=100.0)
    service.process_ground(ground, score, windows)

    service.publisher = FakePublisher(fail=True)
    clock["now"] = FIXED_NOW + timedelta(minutes=20)
    changed = score.model_copy(deep=True)
    changed.score = round((score.score or 0.0) - 20.0, 2)
    failed = service.process_ground(ground, changed, windows)
    assert failed[0]["status"] == "publish_failed"
    stored = repo.get_subscription("g1", subscription.subscription_id)
    assert stored.last_notified_score == score.score
    assert stored.last_notified_at is None

    # A later run with a working publisher sends the alert.
    good = FakePublisher()
    service.publisher = good
    clock["now"] = FIXED_NOW + timedelta(minutes=25)
    sent = service.process_ground(ground, changed, windows)
    assert sent[0]["status"] == "published"
    assert len(good.messages) == 1


def test_planning_status_helper():
    ground = make_ground("g1")
    assert planning_status_for(make_observed_placeholder(ground)) == "unavailable"


def make_observed_placeholder(ground):
    from app.models.recommendation import DataConfidence, GroundScore

    return GroundScore(
        ground_id=ground.ground_id,
        ground_name=ground.ground_name,
        city=ground.city,
        available=False,
        forecast_only=True,
        explanation="test",
        confidence=DataConfidence(
            confidence_level="unknown", confidence_score=0.0, data_source="No usable data source"
        ),
    )


def test_logging_publisher_returns_mock_id_without_aws():
    publisher = LoggingPublisher()
    result = publisher.publish(subject="Test", message="Hello", attributes={"ground_id": "g1"})
    assert result == "mock-notification"


def test_sns_publisher_builds_publish_request_with_message_attributes():
    captured = {}

    class FakeSnsClient:
        def publish(self, **kwargs):
            captured.update(kwargs)
            return {"MessageId": "real-looking-id"}

    settings = Settings(
        _env_file=None,
        mock_mode=False,
        storage_backend="memory",
        auto_seed_mock=False,
        log_level="CRITICAL",
        sns_topic_arn="arn:aws:sns:ap-south-1:123456789012:clear-air-window-alerts",
    )
    publisher = SnsPublisher(settings, client=FakeSnsClient())
    message_id = publisher.publish(
        subject="Clear Air Window: Test",
        message="Body text",
        attributes={"ground_id": "g1"},
    )
    assert message_id == "real-looking-id"
    assert captured["TopicArn"] == settings.sns_topic_arn
    assert captured["Subject"] == "Clear Air Window: Test"
    assert captured["Message"] == "Body text"
    assert captured["MessageAttributes"] == {
        "ground_id": {"DataType": "String", "StringValue": "g1"}
    }


def test_sns_subject_is_sanitized_to_single_line_ascii():
    captured = {}

    class FakeSnsClient:
        def publish(self, **kwargs):
            captured.update(kwargs)
            return {"MessageId": "id-1"}

    settings = Settings(
        _env_file=None,
        mock_mode=False,
        storage_backend="memory",
        auto_seed_mock=False,
        log_level="CRITICAL",
        sns_topic_arn="arn:aws:sns:ap-south-1:123456789012:clear-air-window-alerts",
    )
    publisher = SnsPublisher(settings, client=FakeSnsClient())
    publisher.publish(
        subject="Clear Air Window: Café — Ground\nupdate",
        message="Body",
        attributes={},
    )
    subject = captured["Subject"]
    assert subject.isascii()
    assert "\n" not in subject
    assert subject == "Clear Air Window: Cafe Ground update"
    assert sanitize_sns_subject("") == "Clear Air Window planning alert"
    assert len(sanitize_sns_subject("x" * 300)) == 100


def test_sns_publisher_without_topic_raises_not_configured():
    settings = Settings(
        _env_file=None, mock_mode=False, storage_backend="memory", auto_seed_mock=False,
        log_level="CRITICAL", sns_topic_arn=None,
    )
    publisher = SnsPublisher(settings, client=object())
    with pytest.raises(ProviderError) as info:
        publisher.publish(subject="s", message="m", attributes={})
    assert info.value.category == "not_configured"

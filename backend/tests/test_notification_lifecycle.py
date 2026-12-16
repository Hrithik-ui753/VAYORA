"""Lifecycle, ownership, idempotency and publishing eligibility tests."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest

from app.config import Settings
from app.errors import AppError, NotFoundError, ServiceUnavailableError
from app.models.recommendation import (
    NotificationSubscription,
    NotificationSubscriptionRequest,
)
from app.repositories.memory_repository import InMemoryRepository
from app.services.ground_service import GroundService
from app.services.http_client import ProviderError
from app.services.notification_service import (
    NotificationService,
    REGISTRATION_CLAIM_TIMEOUT_SECONDS,
    SnsRegistrationResult,
    SnsUnsubscribeResult,
)
from tests.conftest import FIXED_NOW, make_ground
from tests.test_notifications import _evaluate


class FakeRegistrar:
    def __init__(self) -> None:
        self.registration_result: Any = SnsRegistrationResult("ACTIVE", "arn:aws:sns:ap-south-1:000000000000:topic:sub-1")
        self.registration_error: Exception | None = None
        self.unsubscribe_result: Any = SnsUnsubscribeResult("UNSUBSCRIBED")
        self.unsubscribe_error: Exception | None = None
        self.registration_calls: list[dict[str, str]] = []
        self.unsubscribe_calls: list[str] = []

    def ensure_email_subscription(self, *, email: str, ground_id: str, subscription_id: str):
        self.registration_calls.append(
            {"email": email, "ground_id": ground_id, "subscription_id": subscription_id}
        )
        if self.registration_error:
            raise self.registration_error
        return self.registration_result

    def unsubscribe_subscription(self, subscription_arn: str):
        self.unsubscribe_calls.append(subscription_arn)
        if self.unsubscribe_error:
            raise self.unsubscribe_error
        return self.unsubscribe_result


def make_service(settings: Settings, *, registrar: FakeRegistrar | None = None, repo: InMemoryRepository | None = None):
    repo = repo or InMemoryRepository()
    ground = GroundService(repo, now_fn=lambda: FIXED_NOW).add_ground(make_ground("g1").model_dump(exclude={"created_at", "updated_at"}))
    service = NotificationService(repo, settings, publisher=object(), registrar=registrar or FakeRegistrar(), now_fn=lambda: FIXED_NOW)
    return repo, ground, service


def subscribe(service: NotificationService, *, owner="user-1", email="user@example.com", threshold=10.0):
    return service.subscribe(
        NotificationSubscriptionRequest(ground_id="g1", email=email, score_change_threshold=threshold),
        owner_sub=owner,
    )


def test_subscribe_active_registration_stores_real_arn_and_owner() -> None:
    settings = Settings(_env_file=None, mock_mode=True, storage_backend="memory", auto_seed_mock=False, log_level="CRITICAL")
    registrar = FakeRegistrar()
    repo, _, service = make_service(settings, registrar=registrar)
    subscription = subscribe(service)
    assert subscription.lifecycle_state == "ACTIVE"
    assert subscription.active is True
    assert subscription.owner_sub == "user-1"
    assert subscription.sns_subscription_arn == "arn:aws:sns:ap-south-1:000000000000:topic:sub-1"
    assert len(registrar.registration_calls) == 1
    assert registrar.registration_calls[0]["email"] == "user@example.com"


def test_pending_confirmation_is_not_active_delivery() -> None:
    settings = Settings(_env_file=None, mock_mode=True, storage_backend="memory", auto_seed_mock=False, log_level="CRITICAL")
    registrar = FakeRegistrar()
    registrar.registration_result = SnsRegistrationResult("PENDING_CONFIRMATION", None, "pending")
    repo, _, service = make_service(settings, registrar=registrar)
    subscription = subscribe(service)
    assert subscription.lifecycle_state == "PENDING_CONFIRMATION"
    assert subscription.active is False
    assert subscription.sns_subscription_arn is None
    stored = repo.get_subscription("g1", subscription.subscription_id)
    assert stored.lifecycle_state == "PENDING_CONFIRMATION"


def test_registration_failure_is_retryable() -> None:
    settings = Settings(_env_file=None, mock_mode=True, storage_backend="memory", auto_seed_mock=False, log_level="CRITICAL")
    registrar = FakeRegistrar()
    registrar.registration_error = ProviderError("throttled", provider="sns", category="throttled", retryable=True)
    repo, _, service = make_service(settings, registrar=registrar)
    with pytest.raises(ServiceUnavailableError) as info:
        subscribe(service)
    assert info.value.code == "SNS_REGISTRATION_FAILED"
    stored = repo.get_subscription("g1", NotificationService.subscription_id_for("user@example.com"))
    assert stored.lifecycle_state == "REGISTRATION_FAILED"
    assert stored.active is False

    registrar.registration_error = None
    retried = subscribe(service)
    assert retried.lifecycle_state == "ACTIVE"
    assert retried.sns_subscription_arn
    assert len(registrar.registration_calls) == 2


def test_repeated_subscribe_does_not_register_again_when_active() -> None:
    settings = Settings(_env_file=None, mock_mode=True, storage_backend="memory", auto_seed_mock=False, log_level="CRITICAL")
    registrar = FakeRegistrar()
    _, _, service = make_service(settings, registrar=registrar)
    first = subscribe(service)
    second = subscribe(service, threshold=20.0)
    assert second.subscription_id == first.subscription_id
    assert second.score_change_threshold == 20.0
    assert second.lifecycle_state == "ACTIVE"
    assert len(registrar.registration_calls) == 1


def test_recent_pending_registration_is_not_duplicated() -> None:
    settings = Settings(_env_file=None, mock_mode=True, storage_backend="memory", auto_seed_mock=False, log_level="CRITICAL")
    registrar = FakeRegistrar()
    repo, _, service = make_service(settings, registrar=registrar)
    subscription_id = NotificationService.subscription_id_for("user@example.com")
    repo.put_subscription(
        NotificationSubscription(
            subscription_id=subscription_id,
            ground_id="g1",
            email="user@example.com",
            score_change_threshold=10.0,
            owner_sub="user-1",
            active=False,
            lifecycle_state="PENDING_REGISTRATION",
            registration_started_at=FIXED_NOW,
            created_at=FIXED_NOW,
            updated_at=FIXED_NOW,
        )
    )
    result = subscribe(service)
    assert result.lifecycle_state == "PENDING_REGISTRATION"
    assert registrar.registration_calls == []


def test_interrupted_registration_can_be_retried_after_claim_timeout() -> None:
    settings = Settings(_env_file=None, mock_mode=True, storage_backend="memory", auto_seed_mock=False, log_level="CRITICAL")
    registrar = FakeRegistrar()
    repo, _, service = make_service(settings, registrar=registrar)
    subscription_id = NotificationService.subscription_id_for("user@example.com")
    repo.put_subscription(
        NotificationSubscription(
            subscription_id=subscription_id,
            ground_id="g1",
            email="user@example.com",
            score_change_threshold=10.0,
            owner_sub="user-1",
            active=False,
            lifecycle_state="PENDING_REGISTRATION",
            registration_started_at=FIXED_NOW - timedelta(seconds=REGISTRATION_CLAIM_TIMEOUT_SECONDS + 1),
            created_at=FIXED_NOW,
            updated_at=FIXED_NOW,
        )
    )
    result = subscribe(service)
    assert result.lifecycle_state == "ACTIVE"
    assert len(registrar.registration_calls) == 1


class FlakyUpdateRepository(InMemoryRepository):
    def __init__(self) -> None:
        super().__init__()
        self.fail_first_update = True

    def update_subscription(self, subscription, *, expected_version):
        if self.fail_first_update:
            self.fail_first_update = False
            return False
        return super().update_subscription(subscription, expected_version=expected_version)


def test_conditional_write_conflict_is_retried_by_cas() -> None:
    settings = Settings(_env_file=None, mock_mode=True, storage_backend="memory", auto_seed_mock=False, log_level="CRITICAL")
    registrar = FakeRegistrar()
    repo, _, service = make_service(settings, registrar=registrar, repo=FlakyUpdateRepository())
    repo.put_subscription(
        NotificationSubscription(
            subscription_id=NotificationService.subscription_id_for("user@example.com"),
            ground_id="g1",
            email="user@example.com",
            score_change_threshold=10.0,
            owner_sub="user-1",
            created_at=FIXED_NOW,
            updated_at=FIXED_NOW,
        )
    )
    result = subscribe(service)
    assert result.lifecycle_state == "ACTIVE"
    assert len(registrar.registration_calls) == 1


def test_cleanup_required_registration_is_not_reported_as_active() -> None:
    settings = Settings(_env_file=None, mock_mode=True, storage_backend="memory", auto_seed_mock=False, log_level="CRITICAL")
    registrar = FakeRegistrar()
    registrar.registration_result = SnsRegistrationResult("CLEANUP_REQUIRED", None, "conflict")
    repo, _, service = make_service(settings, registrar=registrar)
    with pytest.raises(AppError) as info:
        subscribe(service)
    assert info.value.code == "SNS_SUBSCRIPTION_CLEANUP_REQUIRED"
    stored = repo.get_subscription("g1", NotificationService.subscription_id_for("user@example.com"))
    assert stored.lifecycle_state == "CLEANUP_REQUIRED"
    assert stored.active is False


def test_unsubscribe_own_active_subscription() -> None:
    settings = Settings(_env_file=None, mock_mode=True, storage_backend="memory", auto_seed_mock=False, log_level="CRITICAL")
    registrar = FakeRegistrar()
    repo, _, service = make_service(settings, registrar=registrar)
    subscription = subscribe(service)
    result = service.unsubscribe(ground_id="g1", owner_sub="user-1", verified_email="user@example.com")
    assert result.lifecycle_state == "INACTIVE"
    assert result.active is False
    assert result.sns_subscription_arn is None
    assert registrar.unsubscribe_calls == [subscription.sns_subscription_arn]
    repeated = service.unsubscribe(ground_id="g1", owner_sub="user-1", verified_email="user@example.com")
    assert repeated.lifecycle_state == "INACTIVE"
    assert len(registrar.unsubscribe_calls) == 1


def test_unsubscribe_missing_subscription_is_not_found() -> None:
    settings = Settings(_env_file=None, mock_mode=True, storage_backend="memory", auto_seed_mock=False, log_level="CRITICAL")
    _, _, service = make_service(settings)
    with pytest.raises(NotFoundError) as info:
        service.unsubscribe(ground_id="g1", owner_sub="user-1", verified_email="user@example.com")
    assert info.value.code == "SUBSCRIPTION_NOT_FOUND"


def test_unsubscribe_pending_confirmation_requires_cleanup() -> None:
    settings = Settings(_env_file=None, mock_mode=True, storage_backend="memory", auto_seed_mock=False, log_level="CRITICAL")
    registrar = FakeRegistrar()
    registrar.registration_result = SnsRegistrationResult("PENDING_CONFIRMATION", None, "pending")
    repo, _, service = make_service(settings, registrar=registrar)
    subscribe(service)
    with pytest.raises(AppError) as info:
        service.unsubscribe(ground_id="g1", owner_sub="user-1", verified_email="user@example.com")
    assert info.value.code == "SNS_CLEANUP_REQUIRED"
    stored = repo.get_subscription("g1", NotificationService.subscription_id_for("user@example.com"))
    assert stored.lifecycle_state == "CLEANUP_REQUIRED"
    assert stored.active is False
    assert registrar.unsubscribe_calls == []


def test_unsubscribe_failure_is_retryable_and_excluded_from_publishing() -> None:
    settings = Settings(_env_file=None, mock_mode=True, storage_backend="memory", auto_seed_mock=False, log_level="CRITICAL")
    registrar = FakeRegistrar()
    repo, ground, service = make_service(settings, registrar=registrar)
    subscription = subscribe(service)
    registrar.unsubscribe_error = ProviderError("failed", provider="sns", category="aws_error", retryable=True)
    with pytest.raises(ServiceUnavailableError) as info:
        service.unsubscribe(ground_id="g1", owner_sub="user-1", verified_email="user@example.com")
    assert info.value.code == "SNS_UNSUBSCRIBE_FAILED"
    stored = repo.get_subscription("g1", subscription.subscription_id)
    assert stored.lifecycle_state == "UNSUBSCRIBING"
    assert stored.active is False
    score, windows = _evaluate(settings, ground)
    assert service.process_ground(ground, score, windows) == []

    registrar.unsubscribe_error = None
    retried = service.unsubscribe(ground_id="g1", owner_sub="user-1", verified_email="user@example.com")
    assert retried.lifecycle_state == "INACTIVE"
    assert len(registrar.unsubscribe_calls) == 2


def test_unsubscribe_rejects_cross_user_and_legacy_ownership() -> None:
    settings = Settings(_env_file=None, mock_mode=True, storage_backend="memory", auto_seed_mock=False, log_level="CRITICAL")
    registrar = FakeRegistrar()
    repo, _, service = make_service(settings, registrar=registrar)
    subscribe(service, owner="user-1", email="user@example.com")

    with pytest.raises(AppError) as info:
        service.unsubscribe(ground_id="g1", owner_sub="user-2", verified_email="user@example.com")
    assert info.value.status_code == 403
    assert info.value.code == "FORBIDDEN"

    # Legacy record without an owner must fail closed.
    legacy_id = NotificationService.subscription_id_for("legacy@example.com")
    repo.put_subscription(
        NotificationSubscription(
            subscription_id=legacy_id,
            ground_id="g1",
            email="legacy@example.com",
            score_change_threshold=10.0,
            owner_sub=None,
            created_at=FIXED_NOW,
            updated_at=FIXED_NOW,
        )
    )
    with pytest.raises(AppError) as legacy_info:
        service.unsubscribe(ground_id="g1", owner_sub="user-2", verified_email="legacy@example.com")
    assert legacy_info.value.status_code == 403
    assert legacy_info.value.code == "OWNERSHIP_UNVERIFIED"


def test_admin_can_unsubscribe_target_email_but_non_admin_cannot() -> None:
    settings = Settings(_env_file=None, mock_mode=True, storage_backend="memory", auto_seed_mock=False, log_level="CRITICAL")
    registrar = FakeRegistrar()
    _, _, service = make_service(settings, registrar=registrar)
    subscribe(service, owner="user-1", email="user@example.com")
    with pytest.raises(AppError) as info:
        service.unsubscribe(ground_id="g1", owner_sub="user-2", target_email="user@example.com", is_admin=False)
    assert info.value.status_code == 403
    result = service.unsubscribe(
        ground_id="g1", owner_sub="admin-1", target_email="user@example.com", is_admin=True
    )
    assert result.lifecycle_state == "INACTIVE"


def test_only_active_lifecycle_participates_in_publishing() -> None:
    settings = Settings(_env_file=None, mock_mode=True, storage_backend="memory", auto_seed_mock=False, log_level="CRITICAL")
    repo = InMemoryRepository()
    ground = GroundService(repo, now_fn=lambda: FIXED_NOW).add_ground(make_ground("g1").model_dump(exclude={"created_at", "updated_at"}))
    service = NotificationService(repo, settings, publisher=object(), registrar=None, now_fn=lambda: FIXED_NOW)
    now = FIXED_NOW
    states = ["ACTIVE", "PENDING_CONFIRMATION", "INACTIVE", "UNSUBSCRIBING", "CLEANUP_REQUIRED", "REGISTRATION_FAILED"]
    for index, state in enumerate(states):
        repo.put_subscription(
            NotificationSubscription(
                subscription_id=f"sub-{index}",
                ground_id="g1",
                email=f"user{index}@example.com",
                score_change_threshold=10.0,
                owner_sub=f"user-{index}",
                active=(state == "ACTIVE"),
                lifecycle_state=state,
                created_at=now,
                updated_at=now,
            )
        )
    score, windows = _evaluate(settings, ground)
    outcomes = service.process_ground(ground, score, windows)
    assert len(outcomes) == 1
    assert outcomes[0]["subscription_id"] == "sub-0"
    assert outcomes[0]["status"] == "baseline_recorded"
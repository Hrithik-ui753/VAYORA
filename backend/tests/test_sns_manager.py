"""Deterministic tests for SnsSubscriptionManager using a fake SNS client."""

from __future__ import annotations

import json
from typing import Any

import pytest
from botocore.exceptions import ClientError, EndpointConnectionError

from app.config import Settings
from app.services.http_client import ProviderError
from app.services.notification_service import (
    PENDING_CONFIRMATION_MARKER,
    SnsSubscriptionManager,
    SnsUnsubscribeResult,
)

TOPIC_ARN = "arn:aws:sns:ap-south-1:000000000000:test-topic"
SUB_ARN = f"{TOPIC_ARN}:11111111-1111-1111-1111-111111111111"
OTHER_ARN = f"{TOPIC_ARN}:22222222-2222-2222-2222-222222222222"


def settings() -> Settings:
    return Settings(
        _env_file=None,
        mock_mode=False,
        storage_backend="memory",
        auto_seed_mock=False,
        log_level="CRITICAL",
        sns_topic_arn=TOPIC_ARN,
    )


def client_error(code: str) -> ClientError:
    return ClientError({"Error": {"Code": code, "Message": "test error"}}, "TestOperation")


class FakeSnsClient:
    def __init__(self) -> None:
        self.pages: list[dict[str, Any]] = [{"Subscriptions": []}]
        self.attributes: dict[str, dict[str, Any]] = {}
        self.subscribe_response: Any = {"SubscriptionArn": SUB_ARN}
        self.subscribe_error: Exception | None = None
        self.list_error: Exception | None = None
        self.attributes_error: Exception | None = None
        self.unsubscribe_results: list[Any] = [None]
        self.unsubscribe_calls: list[str] = []
        self.subscribe_calls: list[dict[str, Any]] = []
        self.list_calls: list[dict[str, Any]] = []

    def list_subscriptions_by_topic(self, **kwargs):
        self.list_calls.append(kwargs)
        if self.list_error:
            raise self.list_error
        index = 0 if "NextToken" not in kwargs else int(kwargs["NextToken"])
        page = self.pages[index]
        if isinstance(page, Exception):
            raise page
        return page

    def get_subscription_attributes(self, SubscriptionArn: str):
        if self.attributes_error:
            raise self.attributes_error
        return {"Attributes": self.attributes.get(SubscriptionArn, {})}

    def subscribe(self, **kwargs):
        self.subscribe_calls.append(kwargs)
        if self.subscribe_error:
            raise self.subscribe_error
        if callable(self.subscribe_response):
            return self.subscribe_response(kwargs)
        return self.subscribe_response

    def unsubscribe(self, SubscriptionArn: str):
        self.unsubscribe_calls.append(SubscriptionArn)
        result = self.unsubscribe_results.pop(0) if self.unsubscribe_results else None
        if isinstance(result, Exception):
            raise result
        return {} if result is None else result


def existing_subscription(*, arn: str = SUB_ARN, endpoint: str = "user@example.com") -> dict[str, Any]:
    return {
        "SubscriptionArn": arn,
        "Protocol": "email",
        "Endpoint": endpoint,
        "TopicArn": TOPIC_ARN,
    }


def filter_attributes(ground_ids: list[str], *, scope: str = "MessageAttributes") -> dict[str, Any]:
    return {
        "FilterPolicy": json.dumps({"ground_id": ground_ids}),
        "FilterPolicyScope": scope,
    }


def test_new_email_ground_subscription() -> None:
    client = FakeSnsClient()
    manager = SnsSubscriptionManager(settings(), client=client)
    result = manager.ensure_email_subscription(
        email="User@Example.com", ground_id="g1", subscription_id="sub1"
    )
    assert result.lifecycle_state == "ACTIVE"
    assert result.subscription_arn == SUB_ARN
    assert len(client.subscribe_calls) == 1
    call = client.subscribe_calls[0]
    assert call["Endpoint"] == "user@example.com"
    assert call["Protocol"] == "email"
    assert json.loads(call["Attributes"]["FilterPolicy"]) == {"ground_id": ["g1"]}
    assert call["Attributes"]["FilterPolicyScope"] == "MessageAttributes"


def test_existing_active_subscription_reused() -> None:
    client = FakeSnsClient()
    client.pages = [{"Subscriptions": [existing_subscription(endpoint="USER@example.com")]}]
    client.attributes[SUB_ARN] = filter_attributes(["g1"])
    manager = SnsSubscriptionManager(settings(), client=client)
    result = manager.ensure_email_subscription(
        email="user@example.com", ground_id="g1", subscription_id="sub1"
    )
    assert result.lifecycle_state == "ACTIVE"
    assert result.subscription_arn == SUB_ARN
    assert client.subscribe_calls == []


def test_existing_pending_confirmation_is_not_duplicated() -> None:
    client = FakeSnsClient()
    client.pages = [
        {"Subscriptions": [existing_subscription(arn=PENDING_CONFIRMATION_MARKER)]}
    ]
    manager = SnsSubscriptionManager(settings(), client=client)
    result = manager.ensure_email_subscription(
        email="user@example.com", ground_id="g1", subscription_id="sub1"
    )
    assert result.lifecycle_state == "PENDING_CONFIRMATION"
    assert result.subscription_arn is None
    assert client.subscribe_calls == []


def test_pending_confirmation_subscribe_response_is_not_stored_as_arn() -> None:
    client = FakeSnsClient()
    client.subscribe_response = {"SubscriptionArn": PENDING_CONFIRMATION_MARKER}
    manager = SnsSubscriptionManager(settings(), client=client)
    result = manager.ensure_email_subscription(
        email="user@example.com", ground_id="g1", subscription_id="sub1"
    )
    assert result.lifecycle_state == "PENDING_CONFIRMATION"
    assert result.subscription_arn is None
    assert len(client.subscribe_calls) == 1


def test_existing_subscription_with_conflicting_filter_requires_cleanup() -> None:
    client = FakeSnsClient()
    client.pages = [{"Subscriptions": [existing_subscription()]}]
    client.attributes[SUB_ARN] = filter_attributes(["g1", "g2"])
    manager = SnsSubscriptionManager(settings(), client=client)
    result = manager.ensure_email_subscription(
        email="user@example.com", ground_id="g1", subscription_id="sub1"
    )
    assert result.lifecycle_state == "CLEANUP_REQUIRED"
    assert result.subscription_arn is None
    assert client.subscribe_calls == []


def test_existing_subscription_for_other_ground_does_not_block_new_ground() -> None:
    client = FakeSnsClient()
    client.pages = [{"Subscriptions": [existing_subscription()]}]
    client.attributes[SUB_ARN] = filter_attributes(["g2"])
    manager = SnsSubscriptionManager(settings(), client=client)
    result = manager.ensure_email_subscription(
        email="user@example.com", ground_id="g1", subscription_id="sub1"
    )
    assert result.lifecycle_state == "ACTIVE"
    assert result.subscription_arn == SUB_ARN
    assert len(client.subscribe_calls) == 1


def test_existing_subscription_with_invalid_filter_policy_requires_cleanup() -> None:
    client = FakeSnsClient()
    client.pages = [{"Subscriptions": [existing_subscription()]}]
    client.attributes[SUB_ARN] = {"FilterPolicy": "not-json", "FilterPolicyScope": "MessageAttributes"}
    manager = SnsSubscriptionManager(settings(), client=client)
    result = manager.ensure_email_subscription(
        email="user@example.com", ground_id="g1", subscription_id="sub1"
    )
    assert result.lifecycle_state == "CLEANUP_REQUIRED"


def test_pagination_finds_existing_subscription() -> None:
    client = FakeSnsClient()
    client.pages = [
        {"Subscriptions": [], "NextToken": "1"},
        {"Subscriptions": [existing_subscription()]},
    ]
    client.attributes[SUB_ARN] = filter_attributes(["g1"])
    manager = SnsSubscriptionManager(settings(), client=client)
    result = manager.ensure_email_subscription(
        email="user@example.com", ground_id="g1", subscription_id="sub1"
    )
    assert result.lifecycle_state == "ACTIVE"
    assert len(client.list_calls) == 2
    assert client.list_calls[1]["NextToken"] == "1"
    assert client.subscribe_calls == []


def test_invalid_subscribe_response_raises_provider_error() -> None:
    client = FakeSnsClient()
    client.subscribe_response = {}
    manager = SnsSubscriptionManager(settings(), client=client)
    with pytest.raises(ProviderError) as info:
        manager.ensure_email_subscription(
            email="user@example.com", ground_id="g1", subscription_id="sub1"
        )
    assert info.value.category == "invalid_response"
    assert info.value.retryable is False


def test_invalid_subscription_arn_response_raises_provider_error() -> None:
    client = FakeSnsClient()
    client.subscribe_response = {"SubscriptionArn": "not-an-arn"}
    manager = SnsSubscriptionManager(settings(), client=client)
    with pytest.raises(ProviderError) as info:
        manager.ensure_email_subscription(
            email="user@example.com", ground_id="g1", subscription_id="sub1"
        )
    assert info.value.category == "invalid_response"


def test_throttling_error_is_normalized_and_retry_succeeds() -> None:
    client = FakeSnsClient()
    client.subscribe_error = client_error("ThrottlingException")
    manager = SnsSubscriptionManager(settings(), client=client)
    with pytest.raises(ProviderError) as info:
        manager.ensure_email_subscription(
            email="user@example.com", ground_id="g1", subscription_id="sub1"
        )
    assert info.value.category == "throttled"
    assert info.value.retryable is True

    client.subscribe_error = None
    result = manager.ensure_email_subscription(
        email="user@example.com", ground_id="g1", subscription_id="sub1"
    )
    assert result.lifecycle_state == "ACTIVE"
    assert len(client.subscribe_calls) == 2


def test_access_denied_and_invalid_parameter_are_not_retryable() -> None:
    for code, expected in (
        ("AccessDeniedException", "access_denied"),
        ("InvalidParameterValue", "invalid_parameter"),
    ):
        client = FakeSnsClient()
        client.subscribe_error = client_error(code)
        manager = SnsSubscriptionManager(settings(), client=client)
        with pytest.raises(ProviderError) as info:
            manager.ensure_email_subscription(
                email="user@example.com", ground_id="g1", subscription_id="sub1"
            )
        assert info.value.category == expected
        assert info.value.retryable is False


def test_network_failure_is_retryable() -> None:
    client = FakeSnsClient()
    client.list_error = EndpointConnectionError(endpoint_url="https://sns.example.invalid")
    manager = SnsSubscriptionManager(settings(), client=client)
    with pytest.raises(ProviderError) as info:
        manager.ensure_email_subscription(
            email="user@example.com", ground_id="g1", subscription_id="sub1"
        )
    assert info.value.category == "network_error"
    assert info.value.retryable is True


def test_missing_topic_configuration_fails_safely() -> None:
    configured = settings().model_copy(update={"sns_topic_arn": None})
    manager = SnsSubscriptionManager(configured, client=FakeSnsClient())
    with pytest.raises(ProviderError) as info:
        manager.ensure_email_subscription(
            email="user@example.com", ground_id="g1", subscription_id="sub1"
        )
    assert info.value.category == "not_configured"


def test_unsubscribe_success() -> None:
    client = FakeSnsClient()
    manager = SnsSubscriptionManager(settings(), client=client)
    result = manager.unsubscribe_subscription(SUB_ARN)
    assert isinstance(result, SnsUnsubscribeResult)
    assert result.status == "UNSUBSCRIBED"
    assert client.unsubscribe_calls == [SUB_ARN]


def test_unsubscribe_already_removed() -> None:
    client = FakeSnsClient()
    client.unsubscribe_results = [client_error("NotFoundException")]
    manager = SnsSubscriptionManager(settings(), client=client)
    result = manager.unsubscribe_subscription(SUB_ARN)
    assert result.status == "ALREADY_UNSUBSCRIBED"


def test_unsubscribe_pending_confirmation_does_not_call_aws() -> None:
    client = FakeSnsClient()
    manager = SnsSubscriptionManager(settings(), client=client)
    result = manager.unsubscribe_subscription(PENDING_CONFIRMATION_MARKER)
    assert result.status == "PENDING_CONFIRMATION"
    assert client.unsubscribe_calls == []


def test_unsubscribe_invalid_arn_does_not_call_aws() -> None:
    client = FakeSnsClient()
    manager = SnsSubscriptionManager(settings(), client=client)
    result = manager.unsubscribe_subscription("not-an-arn")
    assert result.status == "INVALID_ARN"
    assert client.unsubscribe_calls == []


def test_unsubscribe_failure_is_visible_and_retryable() -> None:
    client = FakeSnsClient()
    client.unsubscribe_results = [client_error("InternalError"), None]
    manager = SnsSubscriptionManager(settings(), client=client)
    with pytest.raises(ProviderError) as info:
        manager.unsubscribe_subscription(SUB_ARN)
    assert info.value.category == "aws_error"
    assert info.value.retryable is True
    assert manager.unsubscribe_subscription(SUB_ARN).status == "UNSUBSCRIBED"
    assert len(client.unsubscribe_calls) == 2
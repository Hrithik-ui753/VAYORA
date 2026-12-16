"""SNS-backed change notifications with per-ground preferences and duplicate prevention.

A new subscription records a baseline and sends no alert. Later runs send an
alert only when the planning status changes or the Ground Intelligence Score
moves by at least the subscription's threshold, and only after the cooldown.
"""

from __future__ import annotations

import hashlib
import json
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Protocol

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from app.config import Settings
from app.errors import AppError, ConflictError, NotFoundError, ServiceUnavailableError
from app.models.ground import Ground
from app.models.recommendation import (
    NotificationSubscription,
    NotificationSubscriptionRequest,
    PracticeWindowsResult,
    GroundScore,
)
from app.repositories.base import Repository
from app.services.http_client import ProviderError
from app.utils.datetime_utils import age_minutes, format_local, to_iso, utc_now
from app.utils.logging import get_logger

logger = get_logger(__name__)


class NotificationPublisher(Protocol):
    def publish(self, *, subject: str, message: str, attributes: dict[str, str]) -> str: ...


class LoggingPublisher:
    """Local/mock publisher. It logs the alert and never calls AWS."""

    def publish(self, *, subject: str, message: str, attributes: dict[str, str]) -> str:
        logger.info(
            "mock_notification_published",
            extra={
                "event": "mock_notification_published",
                "subject": subject,
                "attributes": attributes,
                "message": message,
            },
        )
        return "mock-notification"


def sanitize_sns_subject(subject: str, max_length: int = 100) -> str:
    """SNS subjects must be single-line ASCII text. Keep them safe for any ground name."""
    normalized = unicodedata.normalize("NFKD", subject)
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii")
    cleaned = " ".join(ascii_text.replace("\r", " ").replace("\n", " ").split())
    if not cleaned:
        cleaned = "Clear Air Window planning alert"
    return cleaned[:max_length]


class SnsPublisher:
    def __init__(self, settings: Settings, *, client: Any | None = None) -> None:
        self.settings = settings
        self._client = client

    @property
    def client(self) -> Any:
        if self._client is None:
            self._client = boto3.client("sns", region_name=self.settings.aws_region)
        return self._client

    def publish(self, *, subject: str, message: str, attributes: dict[str, str]) -> str:
        if not self.settings.sns_topic_arn:
            raise ProviderError(
                "SNS_TOPIC_ARN is not configured; notification was not sent.",
                provider="sns",
                category="not_configured",
                retryable=False,
            )
        message_attributes = {
            key: {"DataType": "String", "StringValue": str(value)} for key, value in attributes.items()
        }
        response = self.client.publish(
            TopicArn=self.settings.sns_topic_arn,
            Subject=sanitize_sns_subject(subject),
            Message=message,
            MessageAttributes=message_attributes,
        )
        return str(response.get("MessageId", "unknown"))


PENDING_CONFIRMATION_MARKER = "PendingConfirmation"
LOCAL_OWNER_SUB = "local-development"
REGISTRATION_CLAIM_TIMEOUT_SECONDS = 120


def normalize_email(email: str) -> str:
    return str(email).strip().lower()


def is_real_sns_subscription_arn(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    text = value.strip()
    return text.startswith("arn:") and ":sns:" in text and not text.lower().startswith("pending")


@dataclass(frozen=True)
class SnsRegistrationResult:
    lifecycle_state: str
    subscription_arn: str | None = None
    detail: str | None = None


@dataclass(frozen=True)
class SnsUnsubscribeResult:
    status: str
    detail: str | None = None


class NotificationDeliveryRegistrar(Protocol):
    def ensure_email_subscription(
        self, *, email: str, ground_id: str, subscription_id: str
    ) -> SnsRegistrationResult: ...

    def unsubscribe_subscription(self, subscription_arn: str) -> SnsUnsubscribeResult: ...


class SnsSubscriptionManager:
    """Idempotent SNS email subscription registration and unsubscribe helper.

    Registration inspects existing topic subscriptions first. A matching confirmed
    subscription with the exact ground filter is reused. Pending subscriptions are
    reported as pending and are not duplicated. A conflicting filter is reported
    for cleanup. All AWS errors become safe ProviderError values.
    """

    def __init__(self, settings: Settings, *, client: Any | None = None) -> None:
        self.settings = settings
        self._client = client

    @property
    def client(self) -> Any:
        if self._client is None:
            self._client = boto3.client("sns", region_name=self.settings.aws_region)
        return self._client

    @staticmethod
    def _provider_error(action: str, exc: Exception) -> ProviderError:
        if isinstance(exc, ClientError):
            code = str(exc.response.get("Error", {}).get("Code", "Unknown"))
            lower = code.lower()
            if "throttl" in lower or lower in {"toomanyrequestsexception", "requestlimitexceeded"}:
                category, retryable = "throttled", True
            elif "accessdenied" in lower or "notauthorized" in lower or "authorization" in lower:
                category, retryable = "access_denied", False
            elif "invalidparameter" in lower or "validation" in lower:
                category, retryable = "invalid_parameter", False
            elif "notfound" in lower:
                category, retryable = "not_found", False
            else:
                category, retryable = "aws_error", True
            return ProviderError(
                f"SNS {action} failed ({code}).",
                provider="sns",
                category=category,
                retryable=retryable,
            )
        if isinstance(exc, BotoCoreError):
            name = type(exc).__name__
            category = "timeout" if "timeout" in name.lower() else "network_error"
            return ProviderError(
                f"SNS {action} failed ({name}).",
                provider="sns",
                category=category,
                retryable=True,
            )
        return ProviderError(
            f"SNS {action} failed ({type(exc).__name__}).",
            provider="sns",
            category="unexpected_error",
            retryable=False,
        )

    def _call(self, action: str, fn: Callable[[], Any]) -> Any:
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001 - normalized below
            raise self._provider_error(action, exc) from None

    def list_topic_subscriptions(self) -> list[dict[str, Any]]:
        topic_arn = self.settings.sns_topic_arn
        if not topic_arn:
            raise ProviderError(
                "SNS_TOPIC_ARN is not configured; no delivery subscription was inspected.",
                provider="sns",
                category="not_configured",
                retryable=False,
            )
        subscriptions: list[dict[str, Any]] = []
        next_token: str | None = None
        seen_tokens: set[str] = set()
        for _ in range(1000):
            kwargs: dict[str, Any] = {"TopicArn": topic_arn}
            if next_token:
                kwargs["NextToken"] = next_token
            response = self._call(
                "ListSubscriptionsByTopic",
                lambda: self.client.list_subscriptions_by_topic(**kwargs),
            )
            if not isinstance(response, dict):
                raise ProviderError(
                    "SNS returned an invalid subscription list response.",
                    provider="sns",
                    category="invalid_response",
                    retryable=False,
                )
            page = response.get("Subscriptions", [])
            if not isinstance(page, list):
                raise ProviderError(
                    "SNS returned an invalid subscription list response.",
                    provider="sns",
                    category="invalid_response",
                    retryable=False,
                )
            subscriptions.extend(item for item in page if isinstance(item, dict))
            next_token = response.get("NextToken")
            if not next_token:
                return subscriptions
            if next_token in seen_tokens:
                raise ProviderError(
                    "SNS subscription pagination repeated a token.",
                    provider="sns",
                    category="invalid_response",
                    retryable=False,
                )
            seen_tokens.add(next_token)
        raise ProviderError(
            "SNS subscription pagination exceeded the safety limit.",
            provider="sns",
            category="invalid_response",
            retryable=False,
        )

    def get_subscription_attributes(self, subscription_arn: str) -> dict[str, Any]:
        response = self._call(
            "GetSubscriptionAttributes",
            lambda: self.client.get_subscription_attributes(SubscriptionArn=subscription_arn),
        )
        if not isinstance(response, dict) or not isinstance(response.get("Attributes"), dict):
            raise ProviderError(
                "SNS returned invalid subscription attributes.",
                provider="sns",
                category="invalid_response",
                retryable=False,
            )
        return response["Attributes"]

    @staticmethod
    def _filter_match(attributes: dict[str, Any], ground_id: str) -> str:
        raw = attributes.get("FilterPolicy")
        scope = str(attributes.get("FilterPolicyScope") or "MessageAttributes")
        if not isinstance(raw, str) or not raw.strip():
            return "none"
        try:
            parsed = json.loads(raw)
        except (TypeError, ValueError):
            return "invalid"
        if not isinstance(parsed, dict):
            return "invalid"
        grounds = parsed.get("ground_id")
        if not isinstance(grounds, list) or not all(isinstance(item, str) for item in grounds):
            return "invalid"
        if scope != "MessageAttributes":
            return "overlaps" if ground_id in grounds else "none"
        if grounds == [ground_id]:
            return "exact"
        if ground_id in grounds:
            return "overlaps"
        return "none"

    def ensure_email_subscription(
        self, *, email: str, ground_id: str, subscription_id: str
    ) -> SnsRegistrationResult:
        topic_arn = self.settings.sns_topic_arn
        if not topic_arn:
            raise ProviderError(
                "SNS_TOPIC_ARN is not configured; no delivery subscription was created.",
                provider="sns",
                category="not_configured",
                retryable=False,
            )
        normalized_email = normalize_email(email)
        subscriptions = self.list_topic_subscriptions()
        pending_found = False
        overlap_found = False
        for item in subscriptions:
            if str(item.get("Protocol", "")).lower() != "email":
                continue
            if normalize_email(str(item.get("Endpoint", ""))) != normalized_email:
                continue
            arn = item.get("SubscriptionArn")
            if isinstance(arn, str) and arn.strip().lower().startswith("pending"):
                pending_found = True
                continue
            if not is_real_sns_subscription_arn(arn):
                continue
            attributes = self.get_subscription_attributes(str(arn))
            match = self._filter_match(attributes, ground_id)
            if match == "exact":
                return SnsRegistrationResult("ACTIVE", str(arn))
            if match in {"overlaps", "invalid"}:
                overlap_found = True
        if overlap_found:
            return SnsRegistrationResult(
                "CLEANUP_REQUIRED",
                None,
                "An existing email subscription has a conflicting filter policy.",
            )
        if pending_found:
            return SnsRegistrationResult(
                "PENDING_CONFIRMATION",
                None,
                "An existing email subscription is awaiting confirmation.",
            )

        filter_policy = json.dumps({"ground_id": [ground_id]}, separators=(",", ":"))
        response = self._call(
            "Subscribe",
            lambda: self.client.subscribe(
                TopicArn=topic_arn,
                Protocol="email",
                Endpoint=normalized_email,
                Attributes={
                    "FilterPolicy": filter_policy,
                    "FilterPolicyScope": "MessageAttributes",
                },
                ReturnSubscriptionArn=True,
            ),
        )
        if not isinstance(response, dict) or "SubscriptionArn" not in response:
            raise ProviderError(
                "SNS returned an invalid subscribe response.",
                provider="sns",
                category="invalid_response",
                retryable=False,
            )
        value = response.get("SubscriptionArn")
        if value is None:
            raise ProviderError(
                "SNS returned an invalid subscribe response.",
                provider="sns",
                category="invalid_response",
                retryable=False,
            )
        text = str(value).strip()
        if text == PENDING_CONFIRMATION_MARKER:
            return SnsRegistrationResult(
                "PENDING_CONFIRMATION",
                None,
                "SNS returned pending confirmation.",
            )
        if not is_real_sns_subscription_arn(text):
            raise ProviderError(
                "SNS Subscribe returned an invalid subscription ARN.",
                provider="sns",
                category="invalid_response",
                retryable=False,
            )
        return SnsRegistrationResult("ACTIVE", text)

    def unsubscribe_subscription(self, subscription_arn: str) -> SnsUnsubscribeResult:
        text = str(subscription_arn or "").strip()
        if text == PENDING_CONFIRMATION_MARKER:
            return SnsUnsubscribeResult("PENDING_CONFIRMATION", "Subscription is awaiting confirmation.")
        if not is_real_sns_subscription_arn(text):
            return SnsUnsubscribeResult("INVALID_ARN", "Subscription ARN is invalid.")
        try:
            self.client.unsubscribe(SubscriptionArn=text)
        except ClientError as exc:
            code = str(exc.response.get("Error", {}).get("Code", "")).lower()
            if "notfound" in code:
                return SnsUnsubscribeResult("ALREADY_UNSUBSCRIBED", "Subscription was already removed.")
            raise self._provider_error("Unsubscribe", exc) from None
        except Exception as exc:  # noqa: BLE001 - normalized below
            raise self._provider_error("Unsubscribe", exc) from None
        return SnsUnsubscribeResult("UNSUBSCRIBED", "Subscription removed.")


def planning_status_for(score: GroundScore) -> str:
    if not score.available:
        return "unavailable"
    return "forecast_only" if score.forecast_only else "observed_and_forecast"


class NotificationService:
    MAX_CAS_ATTEMPTS = 5

    def __init__(
        self,
        repository: Repository,
        settings: Settings,
        *,
        publisher: NotificationPublisher | None = None,
        registrar: NotificationDeliveryRegistrar | None = None,
        now_fn=utc_now,
    ) -> None:
        self.repository = repository
        self.settings = settings
        self.publisher: NotificationPublisher = publisher or LoggingPublisher()
        self.registrar = registrar
        self.now_fn = now_fn

    @staticmethod
    def subscription_id_for(email: str) -> str:
        normalized = normalize_email(email).encode("utf-8")
        return hashlib.sha256(normalized).hexdigest()[:16]

    def _cas_update(
        self,
        base: NotificationSubscription,
        changes: dict[str, Any],
        *,
        abort_if: Callable[[NotificationSubscription], bool] | None = None,
    ) -> NotificationSubscription | None:
        """Apply changes with optimistic locking. Returns None on conflict or abort.

        A conflict re-reads the record and applies only the requested fields, so
        unrelated preference edits (threshold, active flag) are never overwritten.
        """
        current = base
        for _ in range(self.MAX_CAS_ATTEMPTS):
            candidate = current.model_copy(update={**changes, "version": current.version + 1})
            if self.repository.update_subscription(candidate, expected_version=current.version):
                return candidate
            fresh = self.repository.get_subscription(base.ground_id, base.subscription_id)
            if fresh is None:
                return None
            if abort_if is not None and abort_if(fresh):
                return None
            current = fresh
        return None

    @staticmethod
    def _coerce_registration_result(result: Any) -> SnsRegistrationResult:
        if isinstance(result, SnsRegistrationResult):
            return result
        if result is None:
            return SnsRegistrationResult("PENDING_CONFIRMATION", None, "SNS returned pending confirmation.")
        if isinstance(result, str):
            text = result.strip()
            if not text or text == PENDING_CONFIRMATION_MARKER:
                return SnsRegistrationResult("PENDING_CONFIRMATION", None, "SNS returned pending confirmation.")
            if is_real_sns_subscription_arn(text):
                return SnsRegistrationResult("ACTIVE", text)
        return SnsRegistrationResult("REGISTRATION_FAILED", None, "SNS returned an invalid registration response.")

    def _claim_registration(
        self, subscription: NotificationSubscription
    ) -> tuple[NotificationSubscription | None, NotificationSubscription]:
        current = subscription
        now = self.now_fn()
        for _ in range(self.MAX_CAS_ATTEMPTS):
            if current.lifecycle_state == "ACTIVE" and is_real_sns_subscription_arn(current.sns_subscription_arn):
                return None, current
            if current.lifecycle_state == "PENDING_CONFIRMATION":
                return None, current
            if current.lifecycle_state == "PENDING_REGISTRATION" and current.registration_started_at is not None:
                elapsed = (now - current.registration_started_at).total_seconds()
                if elapsed < REGISTRATION_CLAIM_TIMEOUT_SECONDS:
                    return None, current
            candidate = current.model_copy(
                update={
                    "lifecycle_state": "PENDING_REGISTRATION",
                    "active": False,
                    "registration_started_at": now,
                    "updated_at": now,
                    "version": current.version + 1,
                }
            )
            if self.repository.update_subscription(candidate, expected_version=current.version):
                return candidate, candidate
            fresh = self.repository.get_subscription(current.ground_id, current.subscription_id)
            if fresh is None:
                return None, current
            current = fresh
        return None, current

    def _ensure_delivery_subscription(self, subscription: NotificationSubscription) -> NotificationSubscription:
        now = self.now_fn()
        if self.registrar is None:
            if subscription.lifecycle_state == "ACTIVE" and subscription.active:
                return subscription
            updated = self._cas_update(
                subscription,
                {"lifecycle_state": "ACTIVE", "active": True, "registration_started_at": None, "updated_at": now},
            )
            return updated or subscription
        if subscription.lifecycle_state == "ACTIVE" and is_real_sns_subscription_arn(subscription.sns_subscription_arn):
            return subscription
        if subscription.lifecycle_state == "PENDING_CONFIRMATION":
            return subscription

        claimed, current = self._claim_registration(subscription)
        if claimed is None:
            return current
        try:
            raw_result = self.registrar.ensure_email_subscription(
                email=normalize_email(subscription.email),
                ground_id=subscription.ground_id,
                subscription_id=subscription.subscription_id,
            )
            result = self._coerce_registration_result(raw_result)
        except ProviderError as exc:
            self._cas_update(
                claimed,
                {"lifecycle_state": "REGISTRATION_FAILED", "active": False, "registration_started_at": None, "updated_at": now},
            )
            logger.warning(
                "notification_registration_failed",
                extra={
                    "event": "notification_registration_failed",
                    "ground_id": subscription.ground_id,
                    "subscription_id": subscription.subscription_id,
                    "category": exc.category,
                },
            )
            raise ServiceUnavailableError(
                "Notification delivery registration failed. Your preference was saved and can be retried.",
                code="SNS_REGISTRATION_FAILED",
                details={"ground_id": subscription.ground_id},
            ) from None
        except Exception as exc:  # noqa: BLE001 - safe normalized failure
            self._cas_update(
                claimed,
                {"lifecycle_state": "REGISTRATION_FAILED", "active": False, "registration_started_at": None, "updated_at": now},
            )
            logger.warning(
                "notification_registration_failed",
                extra={
                    "event": "notification_registration_failed",
                    "ground_id": subscription.ground_id,
                    "subscription_id": subscription.subscription_id,
                    "error_type": type(exc).__name__,
                },
            )
            raise ServiceUnavailableError(
                "Notification delivery registration failed. Your preference was saved and can be retried.",
                code="SNS_REGISTRATION_FAILED",
                details={"ground_id": subscription.ground_id},
            ) from None

        if result.lifecycle_state == "ACTIVE" and is_real_sns_subscription_arn(result.subscription_arn):
            updated = self._cas_update(
                claimed,
                {
                    "lifecycle_state": "ACTIVE",
                    "active": True,
                    "sns_subscription_arn": result.subscription_arn,
                    "registration_started_at": None,
                    "updated_at": now,
                },
            )
            return updated or claimed
        if result.lifecycle_state == "PENDING_CONFIRMATION":
            updated = self._cas_update(
                claimed,
                {
                    "lifecycle_state": "PENDING_CONFIRMATION",
                    "active": False,
                    "sns_subscription_arn": None,
                    "registration_started_at": None,
                    "updated_at": now,
                },
            )
            return updated or claimed
        if result.lifecycle_state == "CLEANUP_REQUIRED":
            self._cas_update(
                claimed,
                {
                    "lifecycle_state": "CLEANUP_REQUIRED",
                    "active": False,
                    "sns_subscription_arn": None,
                    "registration_started_at": None,
                    "updated_at": now,
                },
            )
            logger.warning(
                "notification_registration_cleanup_required",
                extra={
                    "event": "notification_registration_cleanup_required",
                    "ground_id": subscription.ground_id,
                    "subscription_id": subscription.subscription_id,
                },
            )
            raise AppError(
                "An existing SNS subscription needs cleanup before delivery can be registered.",
                status_code=409,
                code="SNS_SUBSCRIPTION_CLEANUP_REQUIRED",
                details={"ground_id": subscription.ground_id},
            )
        self._cas_update(
            claimed,
            {"lifecycle_state": "REGISTRATION_FAILED", "active": False, "registration_started_at": None, "updated_at": now},
        )
        raise ServiceUnavailableError(
            "Notification delivery registration returned an invalid response.",
            code="SNS_REGISTRATION_FAILED",
            details={"ground_id": subscription.ground_id},
        )

    def subscribe(
        self,
        payload: NotificationSubscriptionRequest,
        *,
        owner_sub: str | None = None,
        is_admin: bool = False,
    ) -> NotificationSubscription:
        ground: Ground | None = self.repository.get_ground(payload.ground_id)
        if ground is None:
            raise NotFoundError(
                f"Ground '{payload.ground_id}' was not found.",
                details={"ground_id": payload.ground_id},
                code="GROUND_NOT_FOUND",
            )
        now = self.now_fn()
        email = normalize_email(str(payload.email))
        subscription_id = self.subscription_id_for(email)
        owner = owner_sub.strip() if owner_sub and owner_sub.strip() else None
        for _ in range(self.MAX_CAS_ATTEMPTS):
            existing = self.repository.get_subscription(ground.ground_id, subscription_id)
            threshold = (
                payload.score_change_threshold
                if payload.score_change_threshold is not None
                else (
                    existing.score_change_threshold
                    if existing is not None
                    else self.settings.notification_score_change_threshold
                )
            )
            if existing is not None:
                if not is_admin and owner is not None and existing.owner_sub is None:
                    raise AppError(
                        "Ownership of this legacy notification preference cannot be verified. Contact an administrator.",
                        status_code=403,
                        code="OWNERSHIP_UNVERIFIED",
                    )
                if existing.owner_sub is not None and owner is not None and existing.owner_sub != owner and not is_admin:
                    raise AppError(
                        "You do not have permission to manage this notification preference.",
                        status_code=403,
                        code="FORBIDDEN",
                    )
                if self.registrar is None:
                    lifecycle_state = "ACTIVE"
                    active = True
                    registration_started_at = None
                elif existing.lifecycle_state in {"ACTIVE", "PENDING_CONFIRMATION", "PENDING_REGISTRATION"}:
                    lifecycle_state = existing.lifecycle_state
                    active = existing.active
                    registration_started_at = existing.registration_started_at
                else:
                    lifecycle_state = "PENDING_REGISTRATION"
                    active = False
                    registration_started_at = None
                candidate = existing.model_copy(
                    update={
                        "email": email,
                        "score_change_threshold": threshold,
                        "active": active,
                        "lifecycle_state": lifecycle_state,
                        "registration_started_at": registration_started_at,
                        "updated_at": now,
                        "version": existing.version + 1,
                    }
                )
                if self.repository.update_subscription(candidate, expected_version=existing.version):
                    return self._ensure_delivery_subscription(candidate)
                continue
            if self.registrar is None:
                lifecycle_state = "ACTIVE"
                active = True
            else:
                lifecycle_state = "PENDING_REGISTRATION"
                active = False
            candidate = NotificationSubscription(
                subscription_id=subscription_id,
                ground_id=ground.ground_id,
                email=email,
                score_change_threshold=threshold,
                active=active,
                created_at=now,
                updated_at=now,
                version=1,
                owner_sub=owner,
                lifecycle_state=lifecycle_state,
            )
            if self.repository.create_subscription(candidate):
                return self._ensure_delivery_subscription(candidate)
        raise ConflictError(
            "Notification preference was updated by another request. Retry the request.",
            code="SUBSCRIPTION_CONFLICT",
            details={"ground_id": ground.ground_id},
        )

    def unsubscribe(
        self,
        *,
        ground_id: str,
        owner_sub: str,
        verified_email: str | None = None,
        target_email: str | None = None,
        is_admin: bool = False,
    ) -> NotificationSubscription:
        if target_email and not is_admin:
            raise AppError(
                "Only administrators can manage another user's notification preference.",
                status_code=403,
                code="FORBIDDEN",
            )
        subscription: NotificationSubscription | None = None
        if target_email:
            subscription = self.repository.get_subscription(
                ground_id, self.subscription_id_for(normalize_email(target_email))
            )
        else:
            subscription = self.repository.find_subscription_by_owner(ground_id, owner_sub)
            if subscription is None and verified_email:
                candidate = self.repository.get_subscription(
                    ground_id, self.subscription_id_for(normalize_email(verified_email))
                )
                if candidate is not None:
                    if candidate.owner_sub is None:
                        raise AppError(
                            "Ownership of this legacy notification preference cannot be verified. Contact an administrator.",
                            status_code=403,
                            code="OWNERSHIP_UNVERIFIED",
                        )
                    if candidate.owner_sub != owner_sub:
                        raise AppError(
                            "You do not have permission to manage this notification preference.",
                            status_code=403,
                            code="FORBIDDEN",
                        )
                    subscription = candidate
        if subscription is None:
            raise NotFoundError(
                "No notification preference was found for this ground.",
                details={"ground_id": ground_id},
                code="SUBSCRIPTION_NOT_FOUND",
            )
        if not is_admin:
            if subscription.owner_sub is None:
                raise AppError(
                    "Ownership of this legacy notification preference cannot be verified. Contact an administrator.",
                    status_code=403,
                    code="OWNERSHIP_UNVERIFIED",
                )
            if subscription.owner_sub != owner_sub:
                raise AppError(
                    "You do not have permission to manage this notification preference.",
                    status_code=403,
                    code="FORBIDDEN",
                )

        current = subscription
        for _ in range(self.MAX_CAS_ATTEMPTS):
            now = self.now_fn()
            if current.lifecycle_state == "INACTIVE" and not current.sns_subscription_arn:
                return current
            arn = current.sns_subscription_arn
            if self.registrar is None:
                updated = self._cas_update(
                    current,
                    {
                        "lifecycle_state": "INACTIVE",
                        "active": False,
                        "sns_subscription_arn": None,
                        "registration_started_at": None,
                        "updated_at": now,
                    },
                )
                if updated is not None:
                    return updated
                fresh = self.repository.get_subscription(ground_id, current.subscription_id)
                if fresh is None:
                    raise NotFoundError("No notification preference was found for this ground.", code="SUBSCRIPTION_NOT_FOUND")
                current = fresh
                continue
            if not is_real_sns_subscription_arn(arn):
                updated = self._cas_update(
                    current,
                    {
                        "lifecycle_state": "CLEANUP_REQUIRED",
                        "active": False,
                        "registration_started_at": None,
                        "updated_at": now,
                    },
                )
                if updated is not None:
                    logger.warning(
                        "notification_unsubscribe_cleanup_required",
                        extra={
                            "event": "notification_unsubscribe_cleanup_required",
                            "ground_id": ground_id,
                            "subscription_id": current.subscription_id,
                        },
                    )
                    raise AppError(
                        "This subscription needs cleanup before it can be marked inactive.",
                        status_code=409,
                        code="SNS_CLEANUP_REQUIRED",
                        details={"ground_id": ground_id},
                    )
                fresh = self.repository.get_subscription(ground_id, current.subscription_id)
                if fresh is None:
                    raise NotFoundError("No notification preference was found for this ground.", code="SUBSCRIPTION_NOT_FOUND")
                current = fresh
                continue

            claimed = self._cas_update(
                current,
                {"lifecycle_state": "UNSUBSCRIBING", "active": False, "updated_at": now},
            )
            if claimed is None:
                fresh = self.repository.get_subscription(ground_id, current.subscription_id)
                if fresh is None:
                    raise NotFoundError("No notification preference was found for this ground.", code="SUBSCRIPTION_NOT_FOUND")
                current = fresh
                continue
            try:
                result = self.registrar.unsubscribe_subscription(str(arn))
            except ProviderError as exc:
                next_state = "CLEANUP_REQUIRED" if exc.category in {"invalid_parameter", "invalid_response"} else "UNSUBSCRIBING"
                self._cas_update(
                    claimed,
                    {"lifecycle_state": next_state, "active": False, "updated_at": self.now_fn()},
                )
                logger.warning(
                    "notification_unsubscribe_failed",
                    extra={
                        "event": "notification_unsubscribe_failed",
                        "ground_id": ground_id,
                        "subscription_id": current.subscription_id,
                        "category": exc.category,
                    },
                )
                raise ServiceUnavailableError(
                    "Notification delivery unsubscribe failed. Please retry.",
                    code="SNS_UNSUBSCRIBE_FAILED",
                    details={"ground_id": ground_id},
                ) from None
            except Exception as exc:  # noqa: BLE001 - safe normalized failure
                self._cas_update(
                    claimed,
                    {"lifecycle_state": "UNSUBSCRIBING", "active": False, "updated_at": self.now_fn()},
                )
                logger.warning(
                    "notification_unsubscribe_failed",
                    extra={
                        "event": "notification_unsubscribe_failed",
                        "ground_id": ground_id,
                        "subscription_id": current.subscription_id,
                        "error_type": type(exc).__name__,
                    },
                )
                raise ServiceUnavailableError(
                    "Notification delivery unsubscribe failed. Please retry.",
                    code="SNS_UNSUBSCRIBE_FAILED",
                    details={"ground_id": ground_id},
                ) from None
            status = getattr(result, "status", None)
            if status in {"UNSUBSCRIBED", "ALREADY_UNSUBSCRIBED"}:
                updated = self._cas_update(
                    claimed,
                    {
                        "lifecycle_state": "INACTIVE",
                        "active": False,
                        "sns_subscription_arn": None,
                        "registration_started_at": None,
                        "updated_at": self.now_fn(),
                    },
                )
                if updated is not None:
                    return updated
                fresh = self.repository.get_subscription(ground_id, current.subscription_id)
                if fresh is None:
                    raise NotFoundError("No notification preference was found for this ground.", code="SUBSCRIPTION_NOT_FOUND")
                current = fresh
                continue
            self._cas_update(
                claimed,
                {
                    "lifecycle_state": "CLEANUP_REQUIRED",
                    "active": False,
                    "registration_started_at": None,
                    "updated_at": self.now_fn(),
                },
            )
            logger.warning(
                "notification_unsubscribe_cleanup_required",
                extra={
                    "event": "notification_unsubscribe_cleanup_required",
                    "ground_id": ground_id,
                    "subscription_id": current.subscription_id,
                },
            )
            raise AppError(
                "This subscription needs cleanup before it can be marked inactive.",
                status_code=409,
                code="SNS_CLEANUP_REQUIRED",
                details={"ground_id": ground_id},
            )
        raise ConflictError(
            "Notification preference was updated by another request. Retry the request.",
            code="SUBSCRIPTION_CONFLICT",
            details={"ground_id": ground_id},
        )

    def process_ground(
        self,
        ground: Ground,
        ground_score: GroundScore,
        windows: PracticeWindowsResult,
    ) -> list[dict[str, Any]]:
        subscriptions = self.repository.list_subscriptions(ground.ground_id, active_only=True)
        if not subscriptions:
            return []

        current = self.now_fn()
        status = planning_status_for(ground_score)
        current_score = ground_score.score if ground_score.available else None
        best_window = windows.best_windows[0] if windows.available and windows.best_windows else None
        window_start = to_iso(best_window.start) if best_window is not None else "none"
        outcomes: list[dict[str, Any]] = []

        for subscription in subscriptions:
            # First evaluation after subscribing records a baseline only.
            if subscription.last_notified_score is None and subscription.last_planning_status is None:
                baseline = self._cas_update(
                    subscription,
                    {
                        "last_notified_score": current_score,
                        "last_planning_status": status,
                        "updated_at": current,
                    },
                    abort_if=lambda fresh: (
                        fresh.last_notified_score is not None or fresh.last_planning_status is not None
                    ),
                )
                if baseline is None:
                    outcomes.append(
                        {
                            "subscription_id": subscription.subscription_id,
                            "status": "skipped_concurrent_update",
                        }
                    )
                else:
                    outcomes.append(
                        {"subscription_id": subscription.subscription_id, "status": "baseline_recorded"}
                    )
                continue

            reasons: list[str] = []
            if subscription.last_planning_status is not None and status != subscription.last_planning_status:
                reasons.append("planning_status_changed")

            score_change: float | None = None
            if current_score is not None and subscription.last_notified_score is not None:
                score_change = abs(current_score - subscription.last_notified_score)
                if score_change >= subscription.score_change_threshold:
                    reasons.append("ground_score_changed")
            elif current_score is None and subscription.last_notified_score is None:
                score_change = 0.0
            else:
                if "planning_status_changed" not in reasons:
                    reasons.append("availability_changed")

            if not reasons:
                outcomes.append(
                    {"subscription_id": subscription.subscription_id, "status": "skipped_no_material_change"}
                )
                continue

            if subscription.last_notified_at is not None:
                elapsed = age_minutes(current, subscription.last_notified_at)
                if elapsed < self.settings.notification_cooldown_minutes:
                    outcomes.append(
                        {
                            "subscription_id": subscription.subscription_id,
                            "status": "skipped_cooldown",
                            "minutes_until_allowed": round(
                                self.settings.notification_cooldown_minutes - elapsed, 1
                            ),
                        }
                    )
                    continue

            signature = f"{status}|{round(current_score or 0.0)}|{window_start}"
            if signature == subscription.last_alert_signature:
                outcomes.append(
                    {"subscription_id": subscription.subscription_id, "status": "skipped_duplicate"}
                )
                continue

            subject = f"Clear Air Window: {ground.ground_name} planning update"
            message = self._build_message(
                ground=ground,
                ground_score=ground_score,
                status=status,
                reasons=reasons,
                score_change=score_change,
                threshold=subscription.score_change_threshold,
                windows=windows,
                best_window=best_window,
            )
            attributes = {
                "ground_id": ground.ground_id,
                "planning_status": status,
                "alert_type": "material_condition_change",
            }
            next_state = {
                "last_notified_at": current,
                "last_notified_score": current_score,
                "last_planning_status": status,
                "last_alert_signature": signature,
                "updated_at": current,
            }
            # Claim the alert before publishing. A concurrent run with the same
            # signature loses the conditional write and does not publish again.
            claimed = self._cas_update(
                subscription,
                next_state,
                abort_if=lambda fresh: fresh.last_alert_signature == signature,
            )
            if claimed is None:
                outcomes.append(
                    {
                        "subscription_id": subscription.subscription_id,
                        "status": "skipped_concurrent_update",
                    }
                )
                continue
            try:
                message_id = self.publisher.publish(subject=subject, message=message, attributes=attributes)
            except Exception as exc:  # noqa: BLE001 - notification failure must not break ingestion
                restored = self._cas_update(
                    claimed,
                    {
                        "last_notified_at": subscription.last_notified_at,
                        "last_notified_score": subscription.last_notified_score,
                        "last_planning_status": subscription.last_planning_status,
                        "last_alert_signature": subscription.last_alert_signature,
                        "updated_at": subscription.updated_at,
                    },
                )
                logger.error(
                    "notification_publish_failed",
                    extra={
                        "event": "notification_publish_failed",
                        "ground_id": ground.ground_id,
                        "subscription_id": subscription.subscription_id,
                        "error": str(exc),
                        "state_restored": restored is not None,
                    },
                )
                outcomes.append(
                    {
                        "subscription_id": subscription.subscription_id,
                        "status": "publish_failed",
                        "error": str(exc),
                    }
                )
                continue

            logger.info(
                "notification_published",
                extra={
                    "event": "notification_published",
                    "ground_id": ground.ground_id,
                    "subscription_id": subscription.subscription_id,
                    "reasons": reasons,
                    "planning_status": status,
                    "message_id": message_id,
                },
            )
            outcomes.append(
                {
                    "subscription_id": subscription.subscription_id,
                    "status": "published",
                    "reasons": reasons,
                    "message_id": message_id,
                }
            )

        return outcomes

    def _build_message(
        self,
        *,
        ground: Ground,
        ground_score: GroundScore,
        status: str,
        reasons: list[str],
        score_change: float | None,
        threshold: float,
        windows: PracticeWindowsResult,
        best_window: Any,
    ) -> str:
        lines = [
            "Clear Air Window — material change in planning conditions",
            "",
            f"Ground: {ground.ground_name} ({ground.ground_id}), {ground.city}",
            f"Planning status: {status}",
        ]
        if best_window is not None:
            lines.append(
                "Best forecast practice window: "
                f"{format_local(best_window.start, fmt='%d %b %Y %H:%M %Z')} to "
                f"{format_local(best_window.end, fmt='%H:%M %Z')} "
                f"(score {best_window.score:.1f}/100, confidence {best_window.confidence.confidence_level})."
            )
        else:
            lines.append("Best forecast practice window: none available right now.")

        if ground_score.available and ground_score.score is not None:
            if score_change is not None and "ground_score_changed" in reasons:
                lines.append(
                    f"Ground Intelligence Score is now {ground_score.score:.1f}/100 "
                    f"(change {score_change:.1f} points; threshold {threshold:.1f})."
                )
            else:
                lines.append(f"Ground Intelligence Score is now {ground_score.score:.1f}/100.")
        else:
            lines.append("Ground Intelligence Score is unavailable; the ground is currently unranked.")

        reason_text = {
            "planning_status_changed": "planning status changed",
            "ground_score_changed": "ground score moved past the threshold",
            "availability_changed": "data availability changed",
        }
        lines.append("Why this alert: " + "; ".join(reason_text.get(item, item) for item in reasons) + ".")
        lines.append(
            f"Data confidence: {ground_score.confidence.confidence_level} "
            f"({ground_score.confidence.confidence_score:.1f}/100). "
            f"Source: {ground_score.confidence.data_source}."
        )
        if ground_score.forecast_only and ground_score.available:
            lines.append("This is a forecast-only result; no current observed CPCB AQI was used.")
        if ground_score.forecast_only is False:
            lines.append("Observed CPCB AQI uses the Indian CPCB scale and is scored separately from forecast concentrations.")
        if ground_score.limitations:
            lines.append("Limitations: " + " | ".join(ground_score.limitations[:4]))
        lines.extend(
            [
                "",
                "The Ground Intelligence Score is a comparative planning indicator, not a medical safety rating.",
                "Forecast values are modelled estimates, not measured ground-level readings.",
                f"Generated at {to_iso(windows.generated_at)}.",
            ]
        )
        return "\n".join(lines)

"""JSON HTTP client with timeout, retry, exponential backoff and rate-limit handling."""

from __future__ import annotations

import random
import time
from typing import Any, Callable

import httpx

from app.utils.logging import get_logger

logger = get_logger(__name__)

RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}

# Explicit failure categories used for routing decisions. Keeping these as stable
# strings preserves backwards compatibility with existing callers and tests.
CATEGORY_TRANSIENT_TRANSPORT = "transient_transport"
# The historical string categories remain the public wire values.
CATEGORY_TIMEOUT = "timeout"
CATEGORY_NETWORK_ERROR = "network_error"
CATEGORY_RATE_LIMITED = "rate_limited"
CATEGORY_SERVER_ERROR = "server_error"
CATEGORY_HTTP_ERROR = "http_error"
CATEGORY_INVALID_RESPONSE = "invalid_response"
CATEGORY_INVALID_REQUEST = "invalid_request"
CATEGORY_NOT_CONFIGURED = "not_configured"
CATEGORY_CONFIGURATION_ERROR = "configuration_error"
CATEGORY_INTERNAL_ERROR = "internal_error"

TRANSIENT_TRANSPORT_CATEGORIES = {CATEGORY_TIMEOUT, CATEGORY_NETWORK_ERROR}
RETRYABLE_HTTP_CATEGORIES = {CATEGORY_RATE_LIMITED, CATEGORY_SERVER_ERROR}
PERMANENT_REQUEST_CATEGORIES = {CATEGORY_HTTP_ERROR, CATEGORY_INVALID_REQUEST}
PROVIDER_RESPONSE_CATEGORIES = {CATEGORY_INVALID_RESPONSE}
CONFIGURATION_CATEGORIES = {CATEGORY_NOT_CONFIGURED, CATEGORY_CONFIGURATION_ERROR}

# Failover is only attempted for failures that are plausibly transient or
# specific to one provider endpoint. Permanent request/configuration failures
# and unexpected programming errors never trigger failover.
FAILOVER_ELIGIBLE_CATEGORIES = {
    CATEGORY_TIMEOUT,
    CATEGORY_NETWORK_ERROR,
    CATEGORY_RATE_LIMITED,
    CATEGORY_SERVER_ERROR,
}


def is_failover_eligible(category: str | None) -> bool:
    """Return whether an HTTP/provider failure may try an alternate endpoint."""
    return bool(category) and category in FAILOVER_ELIGIBLE_CATEGORIES


# Human-readable policy table. Values are booleans for simple categories and
# the string "conditional" where suitability must be verified by the caller.
FAILOVER_POLICY = {
    "transient_transport": True,
    "http_429_rate_limited": "conditional",
    "http_502_503_504": True,
    "http_400_permanent_request": False,
    "invalid_query_or_coordinates": False,
    "missing_configuration": False,
    "valid_empty_response": False,
    "malformed_provider_response": "conditional",
    "unexpected_programming_exception": False,
}


class ProviderError(Exception):
    """A normalized provider failure. Error messages never contain API keys."""

    def __init__(
        self,
        message: str,
        *,
        provider: str,
        category: str,
        retryable: bool = False,
        status_code: int | None = None,
        attempts: int | None = None,
        failover_eligible: bool | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.provider = provider
        self.category = category
        self.retryable = retryable
        self.status_code = status_code
        self.attempts = attempts
        if failover_eligible is None:
            failover_eligible = is_failover_eligible(category)
        self.failover_eligible = bool(failover_eligible)

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "category": self.category,
            "retryable": self.retryable,
            "failover_eligible": self.failover_eligible,
            "status_code": self.status_code,
            "attempts": self.attempts,
            "message": self.message,
        }


class JsonHttpClient:
    def __init__(
        self,
        *,
        timeout_seconds: float,
        max_attempts: int = 3,
        backoff_base_seconds: float = 0.5,
        backoff_max_seconds: float = 8.0,
        backoff_jitter_seconds: float = 0.0,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.timeout_seconds = timeout_seconds
        self.max_attempts = max(1, max_attempts)
        self.backoff_base_seconds = max(0.0, backoff_base_seconds)
        self.backoff_max_seconds = max(0.0, backoff_max_seconds)
        self.backoff_jitter_seconds = max(0.0, backoff_jitter_seconds)
        self.transport = transport
        self.sleep = sleep

    def _backoff_seconds(self, attempt: int) -> float:
        delay = self.backoff_base_seconds * (2 ** (attempt - 1))
        if self.backoff_jitter_seconds > 0:
            delay += random.uniform(0.0, self.backoff_jitter_seconds)
        return min(delay, self.backoff_max_seconds)

    @staticmethod
    def _retry_after_seconds(response: httpx.Response) -> float | None:
        raw = response.headers.get("Retry-After")
        if raw is None:
            return None
        try:
            value = float(raw)
        except ValueError:
            return None
        return max(0.0, value)

    def get_json(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        provider: str = "provider",
    ) -> dict[str, Any]:
        last_error: ProviderError | None = None

        for attempt in range(1, self.max_attempts + 1):
            wait_seconds: float | None = None
            try:
                with httpx.Client(
                    timeout=self.timeout_seconds,
                    transport=self.transport,
                    follow_redirects=True,
                ) as client:
                    response = client.get(url, params=params, headers=headers)
            except httpx.TimeoutException:
                last_error = ProviderError(
                    f"{provider} request timed out after {self.timeout_seconds} seconds.",
                    provider=provider,
                    category="timeout",
                    retryable=True,
                    attempts=attempt,
                )
            except httpx.HTTPError as exc:
                last_error = ProviderError(
                    f"{provider} network error: {type(exc).__name__}.",
                    provider=provider,
                    category="network_error",
                    retryable=True,
                    attempts=attempt,
                )
            else:
                status = response.status_code
                if status == 200:
                    try:
                        payload = response.json()
                    except ValueError:
                        raise ProviderError(
                            f"{provider} returned a non-JSON response.",
                            provider=provider,
                            category="invalid_response",
                            retryable=False,
                            status_code=status,
                            attempts=attempt,
                        )
                    if not isinstance(payload, dict):
                        raise ProviderError(
                            f"{provider} returned JSON that is not an object.",
                            provider=provider,
                            category="invalid_response",
                            retryable=False,
                            status_code=status,
                            attempts=attempt,
                        )
                    return payload

                if status == 429:
                    last_error = ProviderError(
                        f"{provider} rate limit reached (HTTP 429).",
                        provider=provider,
                        category="rate_limited",
                        retryable=True,
                        status_code=status,
                        attempts=attempt,
                    )
                    wait_seconds = self._retry_after_seconds(response)
                elif status in RETRYABLE_STATUS_CODES or 500 <= status <= 599:
                    last_error = ProviderError(
                        f"{provider} server error (HTTP {status}).",
                        provider=provider,
                        category="server_error",
                        retryable=True,
                        status_code=status,
                        attempts=attempt,
                    )
                else:
                    raise ProviderError(
                        f"{provider} rejected the request (HTTP {status}).",
                        provider=provider,
                        category="http_error",
                        retryable=False,
                        status_code=status,
                        attempts=attempt,
                    )

            if attempt >= self.max_attempts:
                assert last_error is not None
                last_error.attempts = attempt
                raise last_error

            delay = wait_seconds if wait_seconds is not None else self._backoff_seconds(attempt)
            delay = min(delay, self.backoff_max_seconds) if wait_seconds is not None else delay
            logger.warning(
                "http_retry",
                extra={
                    "event": "http_retry",
                    "provider": provider,
                    "attempt": attempt,
                    "next_attempt": attempt + 1,
                    "wait_seconds": delay,
                    "category": last_error.category if last_error else "unknown",
                    "status_code": last_error.status_code if last_error else None,
                },
            )
            if delay > 0:
                self.sleep(delay)

        assert last_error is not None
        raise last_error

    def post_json(
        self,
        url: str,
        *,
        json_body: dict[str, Any],
        headers: dict[str, str] | None = None,
        provider: str = "provider",
    ) -> dict[str, Any]:
        """POST a JSON body with the same timeout/retry policy as ``get_json``.

        Used by provider APIs whose search endpoints require a JSON body, such as
        take a JSON body and return a JSON object.
        """
        last_error: ProviderError | None = None

        for attempt in range(1, self.max_attempts + 1):
            wait_seconds: float | None = None
            try:
                with httpx.Client(
                    timeout=self.timeout_seconds,
                    transport=self.transport,
                    follow_redirects=True,
                ) as client:
                    response = client.post(url, json=json_body, headers=headers)
            except httpx.TimeoutException:
                last_error = ProviderError(
                    f"{provider} request timed out after {self.timeout_seconds} seconds.",
                    provider=provider,
                    category="timeout",
                    retryable=True,
                    attempts=attempt,
                )
            except httpx.HTTPError as exc:
                last_error = ProviderError(
                    f"{provider} network error: {type(exc).__name__}.",
                    provider=provider,
                    category="network_error",
                    retryable=True,
                    attempts=attempt,
                )
            else:
                status = response.status_code
                if status == 200:
                    try:
                        payload = response.json()
                    except ValueError:
                        raise ProviderError(
                            f"{provider} returned a non-JSON response.",
                            provider=provider,
                            category="invalid_response",
                            retryable=False,
                            status_code=status,
                            attempts=attempt,
                        )
                    if not isinstance(payload, dict):
                        raise ProviderError(
                            f"{provider} returned JSON that is not an object.",
                            provider=provider,
                            category="invalid_response",
                            retryable=False,
                            status_code=status,
                            attempts=attempt,
                        )
                    return payload

                if status == 429:
                    last_error = ProviderError(
                        f"{provider} rate limit reached (HTTP 429).",
                        provider=provider,
                        category="rate_limited",
                        retryable=True,
                        status_code=status,
                        attempts=attempt,
                    )
                    wait_seconds = self._retry_after_seconds(response)
                elif status in RETRYABLE_STATUS_CODES or 500 <= status <= 599:
                    last_error = ProviderError(
                        f"{provider} server error (HTTP {status}).",
                        provider=provider,
                        category="server_error",
                        retryable=True,
                        status_code=status,
                        attempts=attempt,
                    )
                else:
                    raise ProviderError(
                        f"{provider} rejected the request (HTTP {status}).",
                        provider=provider,
                        category="http_error",
                        retryable=False,
                        status_code=status,
                        attempts=attempt,
                    )

            if attempt >= self.max_attempts:
                assert last_error is not None
                last_error.attempts = attempt
                raise last_error

            delay = wait_seconds if wait_seconds is not None else self._backoff_seconds(attempt)
            delay = min(delay, self.backoff_max_seconds) if wait_seconds is not None else delay
            logger.warning(
                "http_retry",
                extra={
                    "event": "http_retry",
                    "provider": provider,
                    "attempt": attempt,
                    "next_attempt": attempt + 1,
                    "wait_seconds": delay,
                    "category": last_error.category if last_error else "unknown",
                    "status_code": last_error.status_code if last_error else None,
                },
            )
            if delay > 0:
                self.sleep(delay)

        assert last_error is not None
        raise last_error

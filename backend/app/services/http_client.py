"""JSON HTTP client with timeout, retry, exponential backoff and rate-limit handling."""

from __future__ import annotations

import time
from typing import Any, Callable

import httpx

from app.utils.logging import get_logger

logger = get_logger(__name__)

RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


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
    ) -> None:
        super().__init__(message)
        self.message = message
        self.provider = provider
        self.category = category
        self.retryable = retryable
        self.status_code = status_code
        self.attempts = attempts

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "category": self.category,
            "retryable": self.retryable,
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
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.timeout_seconds = timeout_seconds
        self.max_attempts = max(1, max_attempts)
        self.backoff_base_seconds = max(0.0, backoff_base_seconds)
        self.backoff_max_seconds = max(0.0, backoff_max_seconds)
        self.transport = transport
        self.sleep = sleep

    def _backoff_seconds(self, attempt: int) -> float:
        delay = self.backoff_base_seconds * (2 ** (attempt - 1))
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

"""Resolve the CPCB/OGD API key from the environment, Secrets Manager or SSM.

The key is never logged. Successful reads are cached in memory per (provider,
secret name) for a short TTL so repeated calls do not hit AWS on every request.
Local development keeps using CPCB_API_KEY.
"""

from __future__ import annotations

import json
import time
from typing import Any, Callable

import boto3
from botocore.exceptions import ClientError

from app.config import Settings
from app.services.http_client import ProviderError
from app.utils.logging import get_logger

logger = get_logger(__name__)

_SECRET_JSON_KEYS = ("CPCB_API_KEY", "cpcb_api_key", "api_key")
_DEFAULT_CACHE_TTL_SECONDS = 300.0


class SecretNotConfigured(ProviderError):
    def __init__(self, message: str) -> None:
        super().__init__(message, provider="cpcb_ogd", category="not_configured", retryable=False)


def _extract_secret_value(raw: str) -> str:
    text = raw.strip()
    if not text:
        raise ProviderError(
            "CPCB API key secret is empty.",
            provider="cpcb_ogd",
            category="secret_unavailable",
            retryable=False,
        )
    if text.startswith("{"):
        try:
            parsed = json.loads(text)
        except (ValueError, TypeError):
            raise ProviderError(
                "CPCB API key secret contains invalid JSON.",
                provider="cpcb_ogd",
                category="secret_unavailable",
                retryable=False,
            ) from None
        if not isinstance(parsed, dict):
            raise ProviderError(
                "CPCB API key secret contains invalid JSON.",
                provider="cpcb_ogd",
                category="secret_unavailable",
                retryable=False,
            )
        for key in _SECRET_JSON_KEYS:
            value = parsed.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        raise ProviderError(
            "CPCB API key secret JSON does not contain CPCB_API_KEY.",
            provider="cpcb_ogd",
            category="secret_unavailable",
            retryable=False,
        )
    return text


class CpcbApiKeyResolver:
    def __init__(
        self,
        settings: Settings,
        *,
        secrets_client: Any | None = None,
        ssm_client: Any | None = None,
        cache_ttl_seconds: float = _DEFAULT_CACHE_TTL_SECONDS,
        now_fn: Callable[[], float] | None = None,
    ) -> None:
        self.settings = settings
        self._secrets_client = secrets_client
        self._ssm_client = ssm_client
        self._cache_ttl_seconds = float(cache_ttl_seconds)
        self._now_fn = now_fn if now_fn is not None else (lambda: time.monotonic())
        # Cached state. ``_cached`` is retained as the primary value for
        # backwards compatibility; ``_cached_key`` makes sure different secret
        # identifiers never share one cached value.
        self._cached: str | None = None
        self._cached_key: tuple[str, str] | None = None
        self._cached_at: float | None = None
        self._cached_expires_at: float | None = None
        # Aliases that tests or callers may use.
        self._cached_value = None
        self._cached_identifier = None

    @property
    def secrets_client(self) -> Any:
        if self._secrets_client is None:
            self._secrets_client = boto3.client("secretsmanager", region_name=self.settings.aws_region)
        return self._secrets_client

    @property
    def ssm_client(self) -> Any:
        if self._ssm_client is None:
            self._ssm_client = boto3.client("ssm", region_name=self.settings.aws_region)
        return self._ssm_client

    @property
    def cache_ttl_seconds(self) -> float:
        return self._cache_ttl_seconds

    @cache_ttl_seconds.setter
    def cache_ttl_seconds(self, value: Any) -> None:
        try:
            self._cache_ttl_seconds = float(value)
        except (TypeError, ValueError):
            self._cache_ttl_seconds = _DEFAULT_CACHE_TTL_SECONDS

    def get_api_key(self) -> str | None:
        provider = (self.settings.cpcb_secret_provider or "").strip().lower()
        if provider == "env":
            return self.settings.cpcb_api_key_value

        if provider not in {"secretsmanager", "ssm"}:
            raise SecretNotConfigured(f"Unsupported CPCB secret provider: {provider or '<empty>'}.")

        name = self.settings.cpcb_secret_name_value
        if not name:
            raise SecretNotConfigured(
                "CPCB_API_KEY_SECRET_NAME is not configured for the selected secret provider."
            )

        cache_key = (provider, name)
        now = self._now_fn()
        if (
            self._cached is not None
            and self._cached_key == cache_key
            and not self._cache_expired(now)
        ):
            return self._cached

        if provider == "secretsmanager":
            value = self._read_secrets_manager(name)
        else:
            value = self._read_ssm(name)

        self._cached = value
        self._cached_value = value
        self._cached_key = cache_key
        self._cached_identifier = cache_key
        self._cached_at = now
        self._cached_expires_at = now + self._cache_ttl_seconds
        return value

    def _cache_expired(self, now: float) -> bool:
        ttl = self._cache_ttl_seconds
        if self._cached_at is None:
            return True
        if self._cached_expires_at is not None and now >= self._cached_expires_at:
            return True
        if ttl <= 0:
            return True
        return (now - self._cached_at) >= ttl

    def _read_secrets_manager(self, secret_id: str) -> str:
        try:
            response = self.secrets_client.get_secret_value(SecretId=secret_id)
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "unknown")
            self._log_failure("secretsmanager", secret_id, code)
            raise ProviderError(
                "CPCB API key could not be loaded from AWS Secrets Manager.",
                provider="cpcb_ogd",
                category="secret_unavailable",
                retryable=False,
            ) from None
        except Exception as exc:  # noqa: BLE001 - never leak client details
            self._log_failure("secretsmanager", secret_id, type(exc).__name__)
            raise ProviderError(
                "CPCB API key could not be loaded from AWS Secrets Manager.",
                provider="cpcb_ogd",
                category="secret_unavailable",
                retryable=False,
            ) from None
        raw = response.get("SecretString")
        if raw is None and response.get("SecretBinary") is not None:
            binary = response["SecretBinary"]
            raw = binary.decode("utf-8") if isinstance(binary, (bytes, bytearray)) else str(binary)
        if not isinstance(raw, str):
            raise ProviderError(
                "CPCB API key secret has no string value.",
                provider="cpcb_ogd",
                category="secret_unavailable",
                retryable=False,
            )
        return _extract_secret_value(raw)

    def _read_ssm(self, parameter_name: str) -> str:
        try:
            response = self.ssm_client.get_parameter(Name=parameter_name, WithDecryption=True)
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "unknown")
            self._log_failure("ssm", parameter_name, code)
            raise ProviderError(
                "CPCB API key could not be loaded from AWS Systems Manager Parameter Store.",
                provider="cpcb_ogd",
                category="secret_unavailable",
                retryable=False,
            ) from None
        except Exception as exc:  # noqa: BLE001 - never leak client details
            self._log_failure("ssm", parameter_name, type(exc).__name__)
            raise ProviderError(
                "CPCB API key could not be loaded from AWS Systems Manager Parameter Store.",
                provider="cpcb_ogd",
                category="secret_unavailable",
                retryable=False,
            ) from None
        value = (response.get("Parameter") or {}).get("Value")
        if not isinstance(value, str) or not value.strip():
            raise ProviderError(
                "CPCB API key parameter is empty.",
                provider="cpcb_ogd",
                category="secret_unavailable",
                retryable=False,
            )
        return _extract_secret_value(value)

    @staticmethod
    def _log_failure(provider: str, name: str, reason: str) -> None:
        # Log only the secret name and error code/type, never the secret value.
        logger.error(
            "cpcb_secret_fetch_failed",
            extra={
                "event": "cpcb_secret_fetch_failed",
                "secret_provider": provider,
                "secret_name": name,
                "reason": reason,
            },
        )

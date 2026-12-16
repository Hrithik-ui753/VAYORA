"""JWT verification for Amazon Cognito User Pools.

The API accepts Cognito **access tokens** only. The verifier checks:

- RS256 algorithm and the signing key ID against trusted JWKS keys.
- Token signature, exact issuer, expiry, not-before (when present), and issue time.
- `token_use == "access"`.
- `client_id` against the configured Cognito App Client ID.
- Required `sub` identity and well-formed group/email claims.

It does not require `aud` for access tokens because Cognito access tokens use
`client_id` instead. If an `aud` claim is present, it is still validated.
Token values, passwords and emails are never logged.
"""

from __future__ import annotations

import json
import time
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable

import jwt
from jwt.algorithms import RSAAlgorithm

from app.config import Settings
from app.errors import AppError
from app.utils.logging import get_logger

logger = get_logger(__name__)

JWKS_CACHE_TTL_SECONDS = 300.0


@dataclass
class AuthenticatedUser:
    sub: str
    email: str | None = None
    groups: list[str] = field(default_factory=list)
    claims: dict[str, Any] = field(default_factory=dict)


def _fetch_jwks(url: str) -> dict[str, Any]:
    with urllib.request.urlopen(url, timeout=5) as response:  # noqa: S310 - configured Cognito URL
        return json.loads(response.read().decode("utf-8"))


class TokenVerifier:
    def __init__(
        self,
        settings: Settings,
        *,
        jwks_provider: Callable[[], dict[str, Any]] | None = None,
        static_public_key: str | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.settings = settings
        self._jwks_provider = jwks_provider
        self._static_public_key = static_public_key
        self._clock = clock or time.monotonic
        self._jwks_cache: dict[str, Any] | None = None
        self._jwks_cached_at = 0.0

    @property
    def issuer(self) -> str | None:
        return self.settings.cognito_issuer

    @property
    def audience(self) -> str | None:
        return self.settings.cognito_app_client_id

    def verify(self, token: str) -> AuthenticatedUser:
        if not self.settings.auth_enabled:
            raise AppError("Authentication is not configured.", status_code=503, code="AUTH_NOT_CONFIGURED")
        if not self.issuer or not self.audience:
            raise AppError("Authentication is not configured.", status_code=503, code="AUTH_NOT_CONFIGURED")
        if not isinstance(token, str) or not token.strip():
            raise AppError("Missing bearer token.", status_code=401, code="UNAUTHENTICATED")

        try:
            header = jwt.get_unverified_header(token)
            if not isinstance(header, dict):
                raise ValueError("invalid token header")
            if header.get("alg") != "RS256":
                raise ValueError("unsupported signing algorithm")

            if self._static_public_key:
                key: Any = self._static_public_key
            else:
                kid = header.get("kid")
                if not isinstance(kid, str) or not kid.strip():
                    raise ValueError("missing signing key id")
                key = self._resolve_key(kid)

            claims = jwt.decode(
                token,
                key,
                algorithms=["RS256"],
                issuer=self.issuer,
                options={
                    "require": ["exp", "iat", "iss", "sub", "token_use", "client_id"],
                    "verify_aud": False,
                },
            )

            if not isinstance(claims, dict):
                raise ValueError("invalid claims")
            if claims.get("token_use") != "access":
                raise ValueError("wrong token type")
            if claims.get("client_id") != self.audience:
                raise ValueError("wrong app client id")
            if "aud" in claims:
                self._validate_audience_claim(claims.get("aud"), self.audience)

            for numeric_claim in ("exp", "iat", "nbf"):
                if numeric_claim in claims:
                    value = claims[numeric_claim]
                    if isinstance(value, bool) or not isinstance(value, (int, float)):
                        raise ValueError("invalid numeric claim")

            sub = claims.get("sub")
            if not isinstance(sub, str) or not sub.strip():
                raise ValueError("missing subject")
            if len(sub) > 256:
                raise ValueError("invalid subject")

            groups = self._parse_groups(claims.get("cognito:groups"))
            email = self._parse_email(claims.get("email"))
        except AppError:
            raise
        except (jwt.PyJWTError, ValueError, KeyError, TypeError) as exc:
            logger.warning(
                "jwt_validation_failed",
                extra={"event": "jwt_validation_failed", "reason": type(exc).__name__},
            )
            raise AppError("Invalid or expired token.", status_code=401, code="INVALID_TOKEN") from None

        return AuthenticatedUser(
            sub=sub,
            email=email,
            groups=groups,
            claims=claims,
        )

    @staticmethod
    def _validate_audience_claim(aud: Any, client_id: str) -> None:
        if isinstance(aud, str):
            if aud != client_id:
                raise ValueError("invalid audience")
            return
        if isinstance(aud, list) and aud and all(isinstance(item, str) for item in aud):
            if client_id not in aud:
                raise ValueError("invalid audience")
            return
        raise ValueError("invalid audience")

    @staticmethod
    def _parse_groups(raw: Any) -> list[str]:
        if raw is None:
            return []
        if not isinstance(raw, list) or not all(isinstance(item, str) for item in raw):
            raise ValueError("invalid groups claim")
        return [item for item in raw if item]

    @staticmethod
    def _parse_email(raw: Any) -> str | None:
        if raw is None:
            return None
        if not isinstance(raw, str) or not raw.strip():
            raise ValueError("invalid email claim")
        return raw.strip()

    def _resolve_key(self, kid: str) -> Any:
        jwks = self._load_jwks()
        key = self._find_key(jwks, kid)
        if key is not None:
            return key
        # An unknown kid may mean key rotation. Refresh once, then fail closed.
        refreshed = self._load_jwks(force_refresh=True)
        key = self._find_key(refreshed, kid)
        if key is None:
            raise ValueError("signing key not found")
        return key

    @staticmethod
    def _find_key(jwks: dict[str, Any], kid: str) -> Any | None:
        for item in jwks.get("keys", []):
            if not isinstance(item, dict):
                continue
            if item.get("kid") != kid or item.get("kty") != "RSA":
                continue
            try:
                return RSAAlgorithm.from_jwk(json.dumps(item))
            except (jwt.PyJWTError, ValueError, KeyError, TypeError) as exc:
                logger.warning(
                    "jwks_key_invalid",
                    extra={"event": "jwks_key_invalid", "reason": type(exc).__name__},
                )
                raise AppError(
                    "Authentication service is unavailable.",
                    status_code=503,
                    code="AUTH_PROVIDER_UNAVAILABLE",
                ) from None
        return None

    def _load_jwks(self, *, force_refresh: bool = False) -> dict[str, Any]:
        url = self.settings.cognito_jwks_url
        if self._jwks_provider is None and not url:
            raise AppError("Authentication is not configured.", status_code=503, code="AUTH_NOT_CONFIGURED")

        now = self._clock()
        if (
            not force_refresh
            and self._jwks_cache is not None
            and (now - self._jwks_cached_at) < JWKS_CACHE_TTL_SECONDS
        ):
            return self._jwks_cache

        try:
            data = self._jwks_provider() if self._jwks_provider is not None else _fetch_jwks(str(url))
        except AppError:
            raise
        except Exception as exc:  # noqa: BLE001 - fail closed with a safe error
            logger.warning(
                "jwks_fetch_failed",
                extra={"event": "jwks_fetch_failed", "reason": type(exc).__name__},
            )
            raise AppError(
                "Authentication service is unavailable.",
                status_code=503,
                code="AUTH_PROVIDER_UNAVAILABLE",
            ) from None

        if not isinstance(data, dict) or not isinstance(data.get("keys"), list):
            logger.warning("jwks_invalid_response", extra={"event": "jwks_invalid_response"})
            raise AppError(
                "Authentication service is unavailable.",
                status_code=503,
                code="AUTH_PROVIDER_UNAVAILABLE",
            )
        self._jwks_cache = data
        self._jwks_cached_at = now
        return data

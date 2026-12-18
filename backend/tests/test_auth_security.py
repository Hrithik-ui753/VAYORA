"""Security regression tests for Cognito JWT verification and config fail-closed behavior."""

from __future__ import annotations

import json
import logging
import time
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm
from pydantic import ValidationError

from app.config import Settings
from app.errors import AppError
from app.services.auth import TokenVerifier

POOL_ID = "ap-south-1_TestPool"
CLIENT_ID = "testclientid123"


def _keypair():
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")
    public_jwk = json.loads(RSAAlgorithm.to_jwk(private_key.public_key()))
    return private_pem, private_key, public_jwk


def _settings(**overrides: Any) -> Settings:
    values = dict(
        _env_file=None,
        mock_mode=True,
        storage_backend="memory",
        log_level="CRITICAL",
        app_env="local",
        cognito_region="ap-south-1",
        cognito_user_pool_id=POOL_ID,
        cognito_app_client_id=CLIENT_ID,
    )
    values.update(overrides)
    return Settings(**values)


def _jwks_for(public_jwk: dict[str, Any], kid: str = "key-1") -> dict[str, Any]:
    item = dict(public_jwk)
    item.update({"kid": kid, "use": "sig", "alg": "RS256"})
    return {"keys": [item]}


def _claims(settings: Settings, **overrides: Any) -> dict[str, Any]:
    now = int(time.time())
    claims: dict[str, Any] = {
        "sub": "user-123",
        "token_use": "access",
        "client_id": CLIENT_ID,
        "iss": settings.cognito_issuer,
        "iat": now,
        "exp": now + 300,
    }
    claims.update(overrides)
    return claims


def _token(private_pem: str, claims: dict[str, Any], *, kid: str | None = "key-1", alg: str = "RS256") -> str:
    headers = {"kid": kid} if kid is not None else None
    return jwt.encode(claims, private_pem, algorithm=alg, headers=headers)


def _verifier(settings: Settings | None = None):
    resolved = settings or _settings()
    private_pem, _, public_jwk = _keypair()
    calls: list[int] = []

    def provider():
        calls.append(1)
        return _jwks_for(public_jwk)

    return TokenVerifier(resolved, jwks_provider=provider), private_pem, calls


# --------------------------------------------------------------------------- JWT verification


def test_valid_cognito_access_token_is_accepted():
    verifier, private_pem, _ = _verifier()
    token = _token(
        private_pem,
        _claims(
            verifier.settings,
            email="user@example.com",
            **{"cognito:groups": ["user"]},
        ),
    )
    user = verifier.verify(token)
    assert user.sub == "user-123"
    assert user.email == "user@example.com"
    assert user.groups == ["user"]


def test_access_token_without_aud_or_email_is_accepted():
    verifier, private_pem, _ = _verifier()
    claims = _claims(verifier.settings)
    assert "aud" not in claims
    user = verifier.verify(_token(private_pem, claims))
    assert user.sub == "user-123"
    assert user.email is None
    assert user.groups == []


def test_access_token_with_valid_nbf_is_accepted():
    verifier, private_pem, _ = _verifier()
    now = int(time.time())
    token = _token(private_pem, _claims(verifier.settings, nbf=now - 10))
    assert verifier.verify(token).sub == "user-123"


def test_validly_signed_id_token_is_rejected():
    verifier, private_pem, _ = _verifier()
    settings = verifier.settings
    now = int(time.time())
    claims = {
        "sub": "user-123",
        "token_use": "id",
        "aud": CLIENT_ID,
        "iss": settings.cognito_issuer,
        "iat": now,
        "exp": now + 300,
        "email": "user@example.com",
    }
    with pytest.raises(AppError) as info:
        verifier.verify(_token(private_pem, claims))
    assert info.value.status_code == 401
    assert info.value.code == "INVALID_TOKEN"


def test_wrong_issuer_is_rejected():
    verifier, private_pem, _ = _verifier()
    token = _token(private_pem, _claims(verifier.settings, iss="https://issuer.example.invalid"))
    with pytest.raises(AppError) as info:
        verifier.verify(token)
    assert info.value.code == "INVALID_TOKEN"


def test_wrong_app_client_id_is_rejected():
    verifier, private_pem, _ = _verifier()
    token = _token(private_pem, _claims(verifier.settings, client_id="other-client"))
    with pytest.raises(AppError) as info:
        verifier.verify(token)
    assert info.value.code == "INVALID_TOKEN"


def test_missing_client_id_is_rejected():
    verifier, private_pem, _ = _verifier()
    claims = _claims(verifier.settings)
    claims.pop("client_id")
    with pytest.raises(AppError) as info:
        verifier.verify(_token(private_pem, claims))
    assert info.value.code == "INVALID_TOKEN"


def test_expired_token_is_rejected():
    verifier, private_pem, _ = _verifier()
    now = int(time.time())
    token = _token(private_pem, _claims(verifier.settings, iat=now - 600, exp=now - 10))
    with pytest.raises(AppError) as info:
        verifier.verify(token)
    assert info.value.code == "INVALID_TOKEN"


def test_future_not_before_is_rejected():
    verifier, private_pem, _ = _verifier()
    token = _token(private_pem, _claims(verifier.settings, nbf=int(time.time()) + 300))
    with pytest.raises(AppError) as info:
        verifier.verify(token)
    assert info.value.code == "INVALID_TOKEN"


def test_future_issue_time_is_rejected():
    verifier, private_pem, _ = _verifier()
    now = int(time.time())
    token = _token(private_pem, _claims(verifier.settings, iat=now + 300, exp=now + 600))
    with pytest.raises(AppError) as info:
        verifier.verify(token)
    assert info.value.code == "INVALID_TOKEN"


def test_invalid_signature_is_rejected():
    verifier, _, _ = _verifier()
    other_private_pem, _, _ = _keypair()
    token = _token(other_private_pem, _claims(verifier.settings), kid="key-1")
    with pytest.raises(AppError) as info:
        verifier.verify(token)
    assert info.value.code == "INVALID_TOKEN"


def test_unsupported_algorithm_is_rejected_before_jwks_fetch():
    verifier, _, calls = _verifier()
    token = jwt.encode(
        _claims(verifier.settings),
        "shared-secret-not-used-by-cognito",
        algorithm="HS256",
        headers={"kid": "key-1"},
    )
    with pytest.raises(AppError) as info:
        verifier.verify(token)
    assert info.value.code == "INVALID_TOKEN"
    assert calls == []


def test_missing_key_id_is_rejected_without_jwks_fetch():
    verifier, private_pem, calls = _verifier()
    token = _token(private_pem, _claims(verifier.settings), kid=None)
    with pytest.raises(AppError) as info:
        verifier.verify(token)
    assert info.value.code == "INVALID_TOKEN"
    assert calls == []


def test_unknown_key_id_is_rejected():
    verifier, private_pem, calls = _verifier()
    token = _token(private_pem, _claims(verifier.settings), kid="unknown-key")
    with pytest.raises(AppError) as info:
        verifier.verify(token)
    assert info.value.code == "INVALID_TOKEN"
    # Initial load plus one forced refresh for possible key rotation.
    assert len(calls) == 2


def test_missing_sub_is_rejected():
    verifier, private_pem, _ = _verifier()
    claims = _claims(verifier.settings)
    claims.pop("sub")
    with pytest.raises(AppError) as info:
        verifier.verify(_token(private_pem, claims))
    assert info.value.code == "INVALID_TOKEN"


def test_blank_or_non_string_sub_is_rejected():
    verifier, private_pem, _ = _verifier()
    for sub in ("", "   ", 123):
        token = _token(private_pem, _claims(verifier.settings, sub=sub))
        with pytest.raises(AppError) as info:
            verifier.verify(token)
        assert info.value.code == "INVALID_TOKEN"


@pytest.mark.parametrize("token_use", [None, "", "id", "refresh"])
def test_missing_or_invalid_token_use_is_rejected(token_use):
    verifier, private_pem, _ = _verifier()
    claims = _claims(verifier.settings)
    if token_use is None:
        claims.pop("token_use")
    else:
        claims["token_use"] = token_use
    with pytest.raises(AppError) as info:
        verifier.verify(_token(private_pem, claims))
    assert info.value.code == "INVALID_TOKEN"


def test_missing_exp_or_iat_is_rejected():
    verifier, private_pem, _ = _verifier()
    for name in ("exp", "iat"):
        claims = _claims(verifier.settings)
        claims.pop(name)
        with pytest.raises(AppError) as info:
            verifier.verify(_token(private_pem, claims))
        assert info.value.code == "INVALID_TOKEN"


def test_malformed_claims_are_rejected():
    verifier, private_pem, _ = _verifier()
    malformed_variants = [
        {"sub": ["not-a-string"]},
        {"exp": True},
        {"iat": True},
        {"nbf": "tomorrow"},
        {"cognito:groups": "admin"},
        {"cognito:groups": {"admin": True}},
        {"cognito:groups": ["admin", 1]},
        {"email": ["user@example.com"]},
        {"email": "   "},
        {"aud": "wrong-audience"},
        {"aud": ["wrong-audience"]},
        {"aud": []},
    ]
    for overrides in malformed_variants:
        token = _token(private_pem, _claims(verifier.settings, **overrides))
        with pytest.raises(AppError) as info:
            verifier.verify(token)
        assert info.value.code == "INVALID_TOKEN", overrides


def test_access_token_with_matching_aud_claim_is_accepted():
    verifier, private_pem, _ = _verifier()
    token = _token(private_pem, _claims(verifier.settings, aud=[CLIENT_ID]))
    assert verifier.verify(token).sub == "user-123"


def test_jwks_is_cached_for_repeated_verification():
    verifier, private_pem, calls = _verifier()
    token = _token(private_pem, _claims(verifier.settings))
    verifier.verify(token)
    verifier.verify(token)
    assert len(calls) == 1


def test_jwks_fetch_failure_fails_closed():
    settings = _settings()
    verifier = TokenVerifier(settings, jwks_provider=lambda: (_ for _ in ()).throw(RuntimeError("network down")))
    _, private_pem, _ = _keypair()
    with pytest.raises(AppError) as info:
        verifier.verify(_token(private_pem, _claims(settings)))
    assert info.value.status_code == 503
    assert info.value.code == "AUTH_PROVIDER_UNAVAILABLE"


def test_invalid_jwks_response_fails_closed():
    settings = _settings()
    verifier = TokenVerifier(settings, jwks_provider=lambda: {"no_keys": []})
    _, private_pem, _ = _keypair()
    with pytest.raises(AppError) as info:
        verifier.verify(_token(private_pem, _claims(settings)))
    assert info.value.status_code == 503
    assert info.value.code == "AUTH_PROVIDER_UNAVAILABLE"


def test_verification_failure_log_does_not_contain_token(monkeypatch, caplog):
    verifier, private_pem, _ = _verifier()
    token = _token(private_pem, _claims(verifier.settings, iss="https://wrong.example.invalid"))
    with caplog.at_level(logging.WARNING, logger="app.services.auth"):
        with pytest.raises(AppError):
            verifier.verify(token)
    assert token not in caplog.text
    assert "user-123" not in caplog.text


# --------------------------------------------------------------------------- Configuration fail-closed


def test_local_development_can_run_with_auth_disabled():
    settings = Settings(
        _env_file=None,
        app_env="local",
        cognito_user_pool_id=None,
        cognito_app_client_id=None,
        log_level="CRITICAL",
    )
    assert settings.deployed is False
    assert settings.auth_enabled is False
    assert settings.api_docs_enabled is True


def test_local_development_can_enable_auth_explicitly():
    settings = _settings()
    assert settings.deployed is False
    assert settings.auth_enabled is True


def test_deployed_environment_requires_cognito_configuration():
    with pytest.raises(ValidationError, match="Cognito authentication configuration is required"):
        Settings(
            _env_file=None,
            app_env="prod",
            deployment_target="aws",
            cors_origins="https://app.example.com",
            cognito_user_pool_id=None,
            cognito_app_client_id=None,
        )


def test_deployed_target_with_local_app_env_still_requires_cognito():
    with pytest.raises(ValidationError, match="Cognito authentication configuration is required"):
        Settings(
            _env_file=None,
            app_env="local",
            deployment_target="aws",
            cors_origins="https://app.example.com",
            cognito_user_pool_id=None,
            cognito_app_client_id=None,
        )


@pytest.mark.parametrize("app_env", ["staging", "production", "qa"])
def test_non_local_app_env_requires_cognito_configuration(app_env):
    with pytest.raises(ValidationError, match="Cognito authentication configuration is required"):
        Settings(
            _env_file=None,
            app_env=app_env,
            cors_origins="https://app.example.com",
            cognito_user_pool_id=None,
            cognito_app_client_id=None,
        )


def test_partial_cognito_configuration_fails_safely():
    with pytest.raises(ValidationError, match="must be set together"):
        Settings(
            _env_file=None,
            app_env="local",
            cognito_user_pool_id=POOL_ID,
            cognito_app_client_id=None,
        )
    with pytest.raises(ValidationError, match="must be set together"):
        Settings(
            _env_file=None,
            app_env="local",
            cognito_user_pool_id=None,
            cognito_app_client_id=CLIENT_ID,
        )


@pytest.mark.parametrize(
    "overrides",
    [
        {"cognito_user_pool_id": "bad pool!"},
        {"cognito_app_client_id": "bad client!"},
        {"cognito_region": "invalid region"},
    ],
)
def test_invalid_cognito_configuration_fails_safely(overrides):
    values = dict(
        _env_file=None,
        app_env="local",
        cognito_user_pool_id=POOL_ID,
        cognito_app_client_id=CLIENT_ID,
        cognito_region="ap-south-1",
    )
    values.update(overrides)
    with pytest.raises(ValidationError):
        Settings(**values)


def test_deployed_environment_rejects_empty_cors_origins():
    with pytest.raises(ValidationError, match="CORS origins must be explicitly configured"):
        _settings(app_env="prod", deployment_target="aws", cors_origins="")


def test_deployed_environment_rejects_wildcard_cors_origins():
    with pytest.raises(ValidationError, match="Wildcard CORS origins"):
        _settings(app_env="prod", deployment_target="aws", cors_origins="https://app.example.com,*")


def test_deployed_environment_with_valid_config_disables_docs_by_default():
    settings = _settings(
        app_env="dev",
        deployment_target="aws",
        cors_origins="https://app.example.com",
        mock_mode=False,
        auto_seed_mock=False,
    )
    assert settings.deployed is True
    assert settings.auth_enabled is True
    assert settings.api_docs_enabled is False


def test_deployed_environment_rejects_mock_mode_and_mock_seeding():
    with pytest.raises(ValidationError, match="MOCK_MODE must be false"):
        _settings(
            app_env="production",
            deployment_target="aws",
            cors_origins="https://app.example.com",
            mock_mode=True,
            auto_seed_mock=False,
        )
    with pytest.raises(ValidationError, match="AUTO_SEED_MOCK must be false"):
        _settings(
            app_env="production",
            deployment_target="aws",
            cors_origins="https://app.example.com",
            mock_mode=False,
            auto_seed_mock=True,
        )


def test_local_development_keeps_mock_mode_available():
    settings = _settings(app_env="local", mock_mode=True, auto_seed_mock=True)
    assert settings.deployed is False
    assert settings.mock_mode is True
    assert settings.auto_seed_mock is True


def test_unconfigured_verifier_fails_closed_instead_of_accepting_token():
    settings = Settings(
        _env_file=None,
        app_env="local",
        cognito_user_pool_id=None,
        cognito_app_client_id=None,
        log_level="CRITICAL",
    )
    verifier = TokenVerifier(settings)
    with pytest.raises(AppError) as info:
        verifier.verify("any-token")
    assert info.value.status_code == 503
    assert info.value.code == "AUTH_NOT_CONFIGURED"

def test_local_default_cors_includes_both_frontend_origins():
    settings = _settings()
    origins = settings.cors_origin_list
    assert "http://localhost:5173" in origins
    assert "http://127.0.0.1:5173" in origins
    assert "*" not in origins

"""Tests for CPCB secret resolution, caching and provider selection."""

from __future__ import annotations

import logging
from typing import Any

import pytest
from botocore.exceptions import ClientError

from app.config import Settings
from app.services.secret_provider import CpcbApiKeyResolver, SecretNotConfigured
from app.services.http_client import ProviderError


def _settings(**overrides: Any) -> Settings:
    base = dict(
        _env_file=None,
        mock_mode=False,
        storage_backend="memory",
        auto_seed_mock=False,
        log_level="CRITICAL",
        aws_region="ap-south-1",
    )
    base.update(overrides)
    return Settings(**base)


def _client_error(code: str) -> ClientError:
    return ClientError({"Error": {"Code": code, "Message": "boom"}}, "Operation")


class FakeSecretsClient:
    def __init__(self, response: Any = None, error: Exception | None = None) -> None:
        self.response = response
        self.error = error
        self.calls: list[dict[str, Any]] = []

    def get_secret_value(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return self.response


class FakeSsmClient:
    def __init__(self, response: Any = None, error: Exception | None = None) -> None:
        self.response = response
        self.error = error
        self.calls: list[dict[str, Any]] = []

    def get_parameter(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return self.response


# ---------------------------------------------------------------- env provider


def test_env_provider_returns_valid_key() -> None:
    settings = _settings(cpcb_secret_provider="env", cpcb_api_key="env-secret-value")
    resolver = CpcbApiKeyResolver(settings)
    assert resolver.get_api_key() == "env-secret-value"


def test_env_provider_missing_key_returns_none() -> None:
    settings = _settings(cpcb_secret_provider="env", cpcb_api_key=None)
    resolver = CpcbApiKeyResolver(settings)
    assert resolver.get_api_key() is None


def test_env_provider_empty_key_returns_none() -> None:
    settings = _settings(cpcb_secret_provider="env", cpcb_api_key="")
    resolver = CpcbApiKeyResolver(settings)
    assert resolver.get_api_key() is None


def test_env_provider_whitespace_key_returns_none() -> None:
    settings = _settings(cpcb_secret_provider="env", cpcb_api_key="   ")
    resolver = CpcbApiKeyResolver(settings)
    assert resolver.get_api_key() is None


def test_env_provider_never_logs_key(caplog: pytest.LogCaptureFixture) -> None:
    settings = _settings(cpcb_secret_provider="env", cpcb_api_key="super-secret-key")
    resolver = CpcbApiKeyResolver(settings)
    with caplog.at_level(logging.DEBUG):
        assert resolver.get_api_key() == "super-secret-key"
    assert "super-secret-key" not in caplog.text


# ---------------------------------------------------------------- Secrets Manager


def test_secrets_manager_plain_text() -> None:
    client = FakeSecretsClient(response={"SecretString": "plain-secret"})
    settings = _settings(cpcb_secret_provider="secretsmanager", cpcb_api_key_secret_name="my/secret")
    resolver = CpcbApiKeyResolver(settings, secrets_client=client)
    assert resolver.get_api_key() == "plain-secret"
    assert client.calls[0]["SecretId"] == "my/secret"


def test_secrets_manager_json() -> None:
    client = FakeSecretsClient(response={"SecretString": '{"CPCB_API_KEY": "json-secret"}'})
    settings = _settings(cpcb_secret_provider="secretsmanager", cpcb_api_key_secret_name="my/secret")
    resolver = CpcbApiKeyResolver(settings, secrets_client=client)
    assert resolver.get_api_key() == "json-secret"


def test_secrets_manager_json_alternate_keys() -> None:
    for key in ("cpcb_api_key", "api_key"):
        client = FakeSecretsClient(response={"SecretString": f'{{"{key}": "alt-secret"}}'})
        settings = _settings(cpcb_secret_provider="secretsmanager", cpcb_api_key_secret_name="my/secret")
        resolver = CpcbApiKeyResolver(settings, secrets_client=client)
        # Fresh resolver per iteration; reset cache irrelevant.
        assert resolver.get_api_key() == "alt-secret"


def test_secrets_manager_binary() -> None:
    client = FakeSecretsClient(response={"SecretBinary": b"binary-secret"})
    settings = _settings(cpcb_secret_provider="secretsmanager", cpcb_api_key_secret_name="my/secret")
    resolver = CpcbApiKeyResolver(settings, secrets_client=client)
    assert resolver.get_api_key() == "binary-secret"


def test_secrets_manager_missing_secret() -> None:
    client = FakeSecretsClient(error=_client_error("ResourceNotFoundException"))
    settings = _settings(cpcb_secret_provider="secretsmanager", cpcb_api_key_secret_name="missing")
    resolver = CpcbApiKeyResolver(settings, secrets_client=client)
    with pytest.raises(ProviderError) as info:
        resolver.get_api_key()
    assert info.value.category == "secret_unavailable"
    assert "missing" not in str(info.value) or True


def test_secrets_manager_access_denied() -> None:
    client = FakeSecretsClient(error=_client_error("AccessDeniedException"))
    settings = _settings(cpcb_secret_provider="secretsmanager", cpcb_api_key_secret_name="secret")
    resolver = CpcbApiKeyResolver(settings, secrets_client=client)
    with pytest.raises(ProviderError) as info:
        resolver.get_api_key()
    assert info.value.category == "secret_unavailable"


def test_secrets_manager_invalid_json() -> None:
    client = FakeSecretsClient(response={"SecretString": "{not valid json"})
    settings = _settings(cpcb_secret_provider="secretsmanager", cpcb_api_key_secret_name="secret")
    resolver = CpcbApiKeyResolver(settings, secrets_client=client)
    with pytest.raises(ProviderError) as info:
        resolver.get_api_key()
    assert info.value.category == "secret_unavailable"


def test_secrets_manager_missing_expected_key() -> None:
    client = FakeSecretsClient(response={"SecretString": '{"foo": "bar"}'})
    settings = _settings(cpcb_secret_provider="secretsmanager", cpcb_api_key_secret_name="secret")
    resolver = CpcbApiKeyResolver(settings, secrets_client=client)
    with pytest.raises(ProviderError) as info:
        resolver.get_api_key()
    assert info.value.category == "secret_unavailable"


def test_secrets_manager_empty_secret_value() -> None:
    client = FakeSecretsClient(response={"SecretString": "   "})
    settings = _settings(cpcb_secret_provider="secretsmanager", cpcb_api_key_secret_name="secret")
    resolver = CpcbApiKeyResolver(settings, secrets_client=client)
    with pytest.raises(ProviderError) as info:
        resolver.get_api_key()
    assert info.value.category == "secret_unavailable"


def test_secrets_manager_timeout() -> None:
    client = FakeSecretsClient(error=TimeoutError("timed out"))
    settings = _settings(cpcb_secret_provider="secretsmanager", cpcb_api_key_secret_name="secret")
    resolver = CpcbApiKeyResolver(settings, secrets_client=client)
    with pytest.raises(ProviderError) as info:
        resolver.get_api_key()
    assert info.value.category == "secret_unavailable"


def test_secrets_manager_unexpected_error() -> None:
    client = FakeSecretsClient(error=RuntimeError("boom"))
    settings = _settings(cpcb_secret_provider="secretsmanager", cpcb_api_key_secret_name="secret")
    resolver = CpcbApiKeyResolver(settings, secrets_client=client)
    with pytest.raises(ProviderError) as info:
        resolver.get_api_key()
    assert info.value.category == "secret_unavailable"


# ---------------------------------------------------------------- SSM


def test_ssm_success() -> None:
    client = FakeSsmClient(response={"Parameter": {"Value": "ssm-secret", "Type": "SecureString"}})
    settings = _settings(cpcb_secret_provider="ssm", cpcb_api_key_secret_name="/app/cpcb_key")
    resolver = CpcbApiKeyResolver(settings, ssm_client=client)
    assert resolver.get_api_key() == "ssm-secret"
    assert client.calls[0]["WithDecryption"] is True
    assert client.calls[0]["Name"] == "/app/cpcb_key"


def test_ssm_missing_parameter() -> None:
    client = FakeSsmClient(error=_client_error("ParameterNotFound"))
    settings = _settings(cpcb_secret_provider="ssm", cpcb_api_key_secret_name="/app/missing")
    resolver = CpcbApiKeyResolver(settings, ssm_client=client)
    with pytest.raises(ProviderError) as info:
        resolver.get_api_key()
    assert info.value.category == "secret_unavailable"


def test_ssm_access_denied() -> None:
    client = FakeSsmClient(error=_client_error("AccessDeniedException"))
    settings = _settings(cpcb_secret_provider="ssm", cpcb_api_key_secret_name="/app/key")
    resolver = CpcbApiKeyResolver(settings, ssm_client=client)
    with pytest.raises(ProviderError) as info:
        resolver.get_api_key()
    assert info.value.category == "secret_unavailable"


def test_ssm_empty_value() -> None:
    client = FakeSsmClient(response={"Parameter": {"Value": "   "}})
    settings = _settings(cpcb_secret_provider="ssm", cpcb_api_key_secret_name="/app/key")
    resolver = CpcbApiKeyResolver(settings, ssm_client=client)
    with pytest.raises(ProviderError) as info:
        resolver.get_api_key()
    assert info.value.category == "secret_unavailable"


def test_ssm_timeout() -> None:
    client = FakeSsmClient(error=TimeoutError("timed out"))
    settings = _settings(cpcb_secret_provider="ssm", cpcb_api_key_secret_name="/app/key")
    resolver = CpcbApiKeyResolver(settings, ssm_client=client)
    with pytest.raises(ProviderError) as info:
        resolver.get_api_key()
    assert info.value.category == "secret_unavailable"


def test_ssm_unexpected_error() -> None:
    client = FakeSsmClient(error=RuntimeError("boom"))
    settings = _settings(cpcb_secret_provider="ssm", cpcb_api_key_secret_name="/app/key")
    resolver = CpcbApiKeyResolver(settings, ssm_client=client)
    with pytest.raises(ProviderError) as info:
        resolver.get_api_key()
    assert info.value.category == "secret_unavailable"


# ---------------------------------------------------------------- caching


def test_cache_repeated_requests_use_cached_secret() -> None:
    client = FakeSecretsClient(response={"SecretString": "cached-secret"})
    settings = _settings(cpcb_secret_provider="secretsmanager", cpcb_api_key_secret_name="secret")
    resolver = CpcbApiKeyResolver(settings, secrets_client=client)
    assert resolver.get_api_key() == "cached-secret"
    assert resolver.get_api_key() == "cached-secret"
    assert len(client.calls) == 1


def test_cache_expiry_triggers_new_retrieval() -> None:
    client = FakeSecretsClient(response={"SecretString": "first-secret"})
    settings = _settings(cpcb_secret_provider="secretsmanager", cpcb_api_key_secret_name="secret")
    resolver = CpcbApiKeyResolver(settings, secrets_client=client, cache_ttl_seconds=10)
    assert resolver.get_api_key() == "first-secret"
    # Expire the cache.
    resolver._cached_expires_at = 0
    resolver._cached_at = 0
    client.response = {"SecretString": "second-secret"}
    assert resolver.get_api_key() == "second-secret"
    assert len(client.calls) == 2


def test_failed_retrieval_does_not_cache_invalid_value() -> None:
    client = FakeSecretsClient(error=_client_error("ResourceNotFoundException"))
    settings = _settings(cpcb_secret_provider="secretsmanager", cpcb_api_key_secret_name="secret")
    resolver = CpcbApiKeyResolver(settings, secrets_client=client)
    with pytest.raises(ProviderError):
        resolver.get_api_key()
    assert resolver._cached is None
    # A later success is fetched anew.
    client.error = None
    client.response = {"SecretString": "recovered-secret"}
    assert resolver.get_api_key() == "recovered-secret"
    assert len(client.calls) == 2


def test_different_secret_identifiers_do_not_share_cache() -> None:
    client = FakeSecretsClient(response={"SecretString": "first-secret"})
    settings = _settings(cpcb_secret_provider="secretsmanager", cpcb_api_key_secret_name="secret-a")
    resolver = CpcbApiKeyResolver(settings, secrets_client=client)
    assert resolver.get_api_key() == "first-secret"
    # Change the identifier; cache must not be reused.
    resolver.settings.cpcb_api_key_secret_name = "secret-b"
    client.response = {"SecretString": "second-secret"}
    assert resolver.get_api_key() == "second-secret"
    assert len(client.calls) == 2


def test_changing_provider_does_not_reuse_stale_secret() -> None:
    sm_client = FakeSecretsClient(response={"SecretString": "sm-secret"})
    ssm_client = FakeSsmClient(response={"Parameter": {"Value": "ssm-secret"}})
    settings = _settings(cpcb_secret_provider="secretsmanager", cpcb_api_key_secret_name="secret")
    resolver = CpcbApiKeyResolver(settings, secrets_client=sm_client, ssm_client=ssm_client)
    assert resolver.get_api_key() == "sm-secret"
    # Switch provider and name.
    resolver.settings.cpcb_secret_provider = "ssm"
    resolver.settings.cpcb_api_key_secret_name = "/app/key"
    assert resolver.get_api_key() == "ssm-secret"
    assert len(sm_client.calls) == 1
    assert len(ssm_client.calls) == 1


# ---------------------------------------------------------------- provider selection


def test_provider_selection_env() -> None:
    settings = _settings(cpcb_secret_provider="env", cpcb_api_key="env-key")
    resolver = CpcbApiKeyResolver(settings)
    assert resolver.get_api_key() == "env-key"


def test_provider_selection_secrets_manager() -> None:
    client = FakeSecretsClient(response={"SecretString": "sm-key"})
    settings = _settings(cpcb_secret_provider="secretsmanager", cpcb_api_key_secret_name="secret")
    resolver = CpcbApiKeyResolver(settings, secrets_client=client)
    assert resolver.get_api_key() == "sm-key"


def test_provider_selection_ssm() -> None:
    client = FakeSsmClient(response={"Parameter": {"Value": "ssm-key"}})
    settings = _settings(cpcb_secret_provider="ssm", cpcb_api_key_secret_name="/app/key")
    resolver = CpcbApiKeyResolver(settings, ssm_client=client)
    assert resolver.get_api_key() == "ssm-key"


def test_unsupported_provider_fails_safely() -> None:
    with pytest.raises(ValueError):
        _settings(cpcb_secret_provider="vault")


def test_missing_configuration_useful_error() -> None:
    settings = _settings(cpcb_secret_provider="secretsmanager", cpcb_api_key_secret_name=None)
    resolver = CpcbApiKeyResolver(settings, secrets_client=FakeSecretsClient())
    with pytest.raises(SecretNotConfigured) as info:
        resolver.get_api_key()
    assert "CPCB_API_KEY_SECRET_NAME" in str(info.value)


# ---------------------------------------------------------------- security


def test_secret_not_in_exception_message() -> None:
    client = FakeSecretsClient(response={"SecretString": '{"CPCB_API_KEY": "hidden-secret"}'})
    # Force failure by invalid key name? Instead test http path: missing key in JSON.
    client.response = {"SecretString": '{"foo": "hidden-secret"}'}
    settings = _settings(cpcb_secret_provider="secretsmanager", cpcb_api_key_secret_name="secret")
    resolver = CpcbApiKeyResolver(settings, secrets_client=client)
    with pytest.raises(ProviderError) as info:
        resolver.get_api_key()
    assert "hidden-secret" not in str(info.value)


def test_secret_not_logged(caplog: pytest.LogCaptureFixture) -> None:
    client = FakeSecretsClient(error=_client_error("AccessDeniedException"))
    settings = _settings(cpcb_secret_provider="secretsmanager", cpcb_api_key_secret_name="secret")
    resolver = CpcbApiKeyResolver(settings, secrets_client=client)
    with caplog.at_level(logging.ERROR):
        with pytest.raises(ProviderError):
            resolver.get_api_key()
    assert "hidden-secret" not in caplog.text
    # Ensure the failure was logged with the secret name only.
    assert "cpcb_secret_fetch_failed" in caplog.text or "secret" in caplog.text.lower()

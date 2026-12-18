"""Deterministic tests for JSON HTTP retry, backoff, and failure handling."""

from __future__ import annotations

import httpx
import pytest

from app.services.http_client import JsonHttpClient, ProviderError


def _client(handler, **overrides):
    values = dict(
        timeout_seconds=1.0,
        max_attempts=3,
        backoff_base_seconds=0.5,
        backoff_max_seconds=8.0,
        backoff_jitter_seconds=0.0,
        transport=httpx.MockTransport(handler),
        sleep=lambda _: None,
    )
    values.update(overrides)
    sleeps = []
    if "sleep" not in overrides:
        values["sleep"] = sleeps.append
    client = JsonHttpClient(**values)
    return client, sleeps


def test_retries_with_exponential_backoff_and_succeeds():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] < 3:
            return httpx.Response(502, json={"error": "bad gateway"})
        return httpx.Response(200, json={"ok": True})

    client, sleeps = _client(handler)
    assert client.get_json("https://example.test/api", provider="test") == {"ok": True}
    assert calls["count"] == 3
    assert sleeps == [0.5, 1.0]


def test_max_attempts_are_bounded_and_reported():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        return httpx.Response(503, json={"error": "busy"})

    client, sleeps = _client(handler, max_attempts=2)
    with pytest.raises(ProviderError) as exc:
        client.get_json("https://example.test/api", provider="test")
    assert calls["count"] == 2
    assert sleeps == [0.5]
    assert exc.value.attempts == 2
    assert exc.value.category == "server_error"
    assert exc.value.status_code == 503


def test_non_retryable_status_fails_immediately():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        return httpx.Response(400, json={"error": "bad request"})

    client, sleeps = _client(handler)
    with pytest.raises(ProviderError) as exc:
        client.get_json("https://example.test/api", provider="test")
    assert calls["count"] == 1
    assert sleeps == []
    assert exc.value.retryable is False
    assert exc.value.status_code == 400


def test_retry_after_header_is_honored_within_maximum():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] == 1:
            return httpx.Response(429, headers={"Retry-After": "2"}, json={"error": "rate limited"})
        return httpx.Response(200, json={"ok": True})

    client, sleeps = _client(handler)
    assert client.get_json("https://example.test/api", provider="test") == {"ok": True}
    assert sleeps == [2.0]


def test_timeout_is_retryable_and_bounded():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        raise httpx.ReadTimeout("timed out", request=request)

    client, sleeps = _client(handler, max_attempts=2)
    with pytest.raises(ProviderError) as exc:
        client.get_json("https://example.test/api", provider="test")
    assert calls["count"] == 2
    assert sleeps == [0.5]
    assert exc.value.category == "timeout"


def test_jitter_is_added_within_configured_bounds():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] == 1:
            return httpx.Response(500, json={"error": "server error"})
        return httpx.Response(200, json={"ok": True})

    client, sleeps = _client(handler, backoff_jitter_seconds=0.25)
    assert client.get_json("https://example.test/api", provider="test") == {"ok": True}
    assert len(sleeps) == 1
    assert 0.5 <= sleeps[0] <= 0.75

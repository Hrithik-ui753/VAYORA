"""Tests for the Open-Meteo client and HTTP retry behavior."""

from __future__ import annotations

import json

import httpx
import pytest

from app.services.http_client import JsonHttpClient, ProviderError
from app.services.open_meteo import OpenMeteoProvider
from tests.conftest import FIXED_NOW, make_ground


def _api_payload(slots: int = 3) -> dict:
    times = ["2026-12-16T11:30", "2026-12-16T12:30", "2026-12-16T13:30"][:slots]
    return {
        "latitude": 13.0,
        "longitude": 77.6,
        "generationtime_ms": 0.3,
        "utc_offset_seconds": 19800,
        "timezone": "Asia/Kolkata",
        "timezone_abbreviation": "GMT+5:30",
        "elevation": 910.0,
        "hourly_units": {
            "time": "iso8601",
            "pm2_5": "μg/m³",
            "pm10": "μg/m³",
            "ozone": "μg/m³",
            "nitrogen_dioxide": "μg/m³",
        },
        "hourly": {
            "time": times,
            "pm2_5": [20.9, 19.5, 18.0][:slots],
            "pm10": [24.8, 23.1, 21.4][:slots],
            "ozone": [144.0, 141.0, 128.0][:slots],
            "nitrogen_dioxide": [2.3, 3.9, 9.1][:slots],
        },
    }


def _provider(handler, settings, *, sleeps=None, max_attempts=3):
    transport = httpx.MockTransport(handler)
    http_client = JsonHttpClient(
        timeout_seconds=1.0,
        max_attempts=max_attempts,
        backoff_base_seconds=0.1,
        backoff_max_seconds=1.0,
        transport=transport,
        sleep=(sleeps.append if sleeps is not None else (lambda _: None)),
    )
    return OpenMeteoProvider(settings, http_client=http_client, now_fn=lambda: FIXED_NOW)


def test_successful_fetch_sends_expected_params_and_marks_modelled_forecast(settings):
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["params"] = dict(request.url.params)
        seen["url"] = str(request.url).split("?")[0]
        return httpx.Response(200, json=_api_payload(3))

    provider = _provider(handler, settings)
    series = provider.fetch_forecast(make_ground())

    assert seen["url"] == "https://air-quality-api.open-meteo.com/v1/air-quality"
    assert seen["params"]["hourly"] == "pm2_5,pm10,ozone,nitrogen_dioxide"
    assert seen["params"]["timezone"] == "Asia/Kolkata"
    assert seen["params"]["forecast_hours"] == "48"
    assert seen["params"]["latitude"] == "12.9716"

    assert series.source == "open_meteo_air_quality_api"
    assert series.source_type == "modelled_forecast"
    assert series.is_mock is False
    assert series.fetched_at == FIXED_NOW
    assert len(series.slots) == 3
    assert series.slots[0].forecast_at.isoformat() == "2026-12-16T06:00:00+00:00"
    assert series.slots[0].pm2_5 == 20.9
    assert series.hourly_units["pm2_5"] == "μg/m³"
    assert series.model_metadata["model_metadata_available"] is False
    # Short payload is flagged (3 of 48 requested hours), not silently accepted as complete.
    assert series.validation_status.value == "partially_valid"
    assert any("3 of 48 requested hours" in warning for warning in series.warnings)


def test_rate_limit_is_retried_using_retry_after(settings):
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] == 1:
            return httpx.Response(429, headers={"Retry-After": "0.25"}, json={"error": "rate limit"})
        return httpx.Response(200, json=_api_payload(1))

    sleeps: list[float] = []
    provider = _provider(handler, settings, sleeps=sleeps, max_attempts=3)
    series = provider.fetch_forecast(make_ground())
    assert calls["count"] == 2
    assert sleeps == [0.25]
    assert len(series.slots) == 1


def test_server_error_is_retried_with_exponential_backoff_then_succeeds(settings):
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] <= 2:
            return httpx.Response(503, json={"error": "busy"})
        return httpx.Response(200, json=_api_payload(1))

    sleeps: list[float] = []
    provider = _provider(handler, settings, sleeps=sleeps, max_attempts=3)
    series = provider.fetch_forecast(make_ground())
    assert calls["count"] == 3
    assert sleeps == [0.1, 0.2]
    assert len(series.slots) == 1


def test_persistent_rate_limit_raises_rate_limited_error(settings):
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        return httpx.Response(429, headers={"Retry-After": "0.05"}, json={})

    sleeps: list[float] = []
    provider = _provider(handler, settings, sleeps=sleeps, max_attempts=3)
    with pytest.raises(ProviderError) as info:
        provider.fetch_forecast(make_ground())
    error = info.value
    assert error.category == "rate_limited"
    assert error.retryable is True
    assert error.status_code == 429
    assert error.attempts == 3
    assert calls["count"] == 3
    assert len(sleeps) == 2


def test_timeout_is_retried_and_reported_as_timeout(settings):
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        raise httpx.ReadTimeout("timed out", request=request)

    sleeps: list[float] = []
    provider = _provider(handler, settings, sleeps=sleeps, max_attempts=3)
    with pytest.raises(ProviderError) as info:
        provider.fetch_forecast(make_ground())
    assert info.value.category == "timeout"
    assert info.value.attempts == 3
    assert calls["count"] == 3
    assert len(sleeps) == 2


def test_non_retryable_client_error_is_not_retried(settings):
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        return httpx.Response(400, json={"error": "bad request"})

    provider = _provider(handler, settings)
    with pytest.raises(ProviderError) as info:
        provider.fetch_forecast(make_ground())
    assert info.value.category == "http_error"
    assert info.value.retryable is False
    assert calls["count"] == 1


def test_non_json_response_is_invalid_response(settings):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"<html>oops</html>")

    provider = _provider(handler, settings)
    with pytest.raises(ProviderError) as info:
        provider.fetch_forecast(make_ground())
    assert info.value.category == "invalid_response"


def test_invalid_json_structure_raises_invalid_response(settings):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"error": True, "reason": "bad coordinates"})

    provider = _provider(handler, settings)
    with pytest.raises(ProviderError) as info:
        provider.fetch_forecast(make_ground())
    assert info.value.category == "invalid_response"


def test_response_with_no_usable_slots_raises_invalid_response(settings):
    payload = _api_payload(1)
    payload["hourly"]["pm2_5"] = [None]
    payload["hourly"]["pm10"] = [None]
    payload["hourly"]["ozone"] = [None]
    payload["hourly"]["nitrogen_dioxide"] = [None]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    provider = _provider(handler, settings)
    with pytest.raises(ProviderError) as info:
        provider.fetch_forecast(make_ground())
    assert info.value.category == "invalid_response"


def test_partial_pollutants_are_returned_with_warnings(settings):
    payload = _api_payload(2)
    payload["hourly"]["pm2_5"] = [20.0, -3.0]
    payload["hourly"]["ozone"] = [None, 140.0]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    provider = _provider(handler, settings)
    series = provider.fetch_forecast(make_ground())
    assert len(series.slots) == 2
    assert series.slots[0].pm2_5 == 20.0
    assert series.slots[1].pm2_5 is None
    assert series.slots[0].ozone is None
    assert series.slots[1].ozone == 140.0
    assert series.slots[1].validation_status.value == "partially_valid"
    assert any("negative" in warning for warning in series.warnings)


def test_provider_error_message_does_not_expose_url_params(settings):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "unauthorised"})

    provider = _provider(handler, settings)
    with pytest.raises(ProviderError) as info:
        provider.fetch_forecast(make_ground())
    assert "api-key" not in str(info.value).lower()
    assert "http" not in str(info.value).lower() or "401" in str(info.value)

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


def _weather_payload(slots: int = 3) -> dict:
    times = ["2026-12-16T11:30", "2026-12-16T12:30", "2026-12-16T13:30"][:slots]
    return {
        "latitude": 13.0,
        "longitude": 77.6,
        "generationtime_ms": 0.2,
        "utc_offset_seconds": 19800,
        "timezone": "Asia/Kolkata",
        "timezone_abbreviation": "GMT+5:30",
        "elevation": 910.0,
        "model": "mock-weather-model",
        "hourly_units": {
            "time": "iso8601",
            "temperature_2m": "°C",
            "relative_humidity_2m": "%",
            "dew_point_2m": "°C",
            "wind_speed_10m": "km/h",
            "cloud_cover": "%",
        },
        "hourly": {
            "time": times,
            "temperature_2m": [21.5, 22.0, 23.0][:slots],
            "relative_humidity_2m": [68.0, 65.0, 61.0][:slots],
            "dew_point_2m": [15.2, 15.4, 15.0][:slots],
            "wind_speed_10m": [6.2, 7.0, 8.1][:slots],
            "cloud_cover": [20.0, 25.0, 30.0][:slots],
        },
    }


def _is_weather_request(request: httpx.Request) -> bool:
    return request.url.host == "api.open-meteo.com"


def _weather_or_none(request: httpx.Request, slots: int) -> httpx.Response | None:
    if _is_weather_request(request):
        return httpx.Response(200, json=_weather_payload(slots))
    return None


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
        key = "weather" if _is_weather_request(request) else "air_quality"
        seen[key] = {
            "params": dict(request.url.params),
            "url": str(request.url).split("?")[0],
        }
        if key == "weather":
            return httpx.Response(200, json=_weather_payload(3))
        return httpx.Response(200, json=_api_payload(3))

    provider = _provider(handler, settings)
    series = provider.fetch_forecast(make_ground())

    assert seen["air_quality"]["url"] == "https://air-quality-api.open-meteo.com/v1/air-quality"
    assert seen["air_quality"]["params"]["hourly"] == "pm2_5,pm10,ozone,nitrogen_dioxide"
    assert seen["air_quality"]["params"]["timezone"] == "Asia/Kolkata"
    assert seen["air_quality"]["params"]["forecast_hours"] == "48"
    assert seen["air_quality"]["params"]["latitude"] == "12.9716"
    assert "temperature_2m" not in seen["air_quality"]["params"]["hourly"]

    assert seen["weather"]["url"] == "https://api.open-meteo.com/v1/forecast"
    assert seen["weather"]["params"]["hourly"] == (
        "temperature_2m,relative_humidity_2m,dew_point_2m,wind_speed_10m,cloud_cover,"
        "precipitation,wind_direction_10m"
    )
    assert seen["weather"]["params"]["timezone"] == "Asia/Kolkata"
    assert seen["weather"]["params"]["forecast_hours"] == "48"
    assert seen["weather"]["params"]["latitude"] == "12.9716"

    assert series.source == "open_meteo_air_quality_api"
    assert series.source_type == "modelled_forecast"
    assert series.is_mock is False
    assert series.fetched_at == FIXED_NOW
    assert series.latitude == 12.9716
    assert series.longitude == 77.5946
    assert len(series.slots) == 3
    assert series.slots[0].forecast_at.isoformat() == "2026-12-16T06:00:00+00:00"
    assert series.slots[0].pm2_5 == 20.9
    assert series.slots[0].temperature_2m == 21.5
    assert series.slots[0].relative_humidity_2m == 68.0
    assert series.slots[0].dew_point_2m == 15.2
    assert series.slots[0].wind_speed_10m == 6.2
    assert series.slots[0].cloud_cover == 20.0
    assert series.hourly_units["pm2_5"] == "μg/m³"
    assert series.model_metadata["model_metadata_available"] is False
    assert series.weather_provenance["source"] == "open_meteo_weather_api"
    assert series.weather_provenance["status"] == "available"
    assert series.weather_provenance["matched_slots"] == 3
    assert series.weather_provenance["provider_grid"]["provider_latitude"] == 13.0
    assert series.weather_provenance["provider_grid"]["provider_longitude"] == 77.6
    assert series.weather_provenance["provider_grid"]["requested_ground_latitude"] == 12.9716
    # Short payload is flagged (3 of 48 requested hours), not silently accepted as complete.
    assert series.validation_status.value == "partially_valid"
    assert any("3 of 48 requested hours" in warning for warning in series.warnings)


def test_weather_failure_does_not_discard_pollutant_forecast(settings):
    def handler(request: httpx.Request) -> httpx.Response:
        if _is_weather_request(request):
            return httpx.Response(503, json={"error": "weather unavailable"})
        return httpx.Response(200, json=_api_payload(3))

    provider = _provider(handler, settings)
    series = provider.fetch_forecast(make_ground())

    assert len(series.slots) == 3
    assert series.slots[0].pm2_5 == 20.9
    assert series.slots[0].temperature_2m is None
    assert series.weather_provenance["status"] == "unavailable"
    assert series.weather_provenance["reason"] == "weather_request_failed"
    assert series.weather_provenance["source"] == "open_meteo_weather_api"


def test_negative_temperature_is_preserved_in_weather_merge(settings):
    weather = _weather_payload(2)
    weather["hourly"]["temperature_2m"] = [-2.5, 1.0]
    weather["hourly"]["dew_point_2m"] = [-8.0, -4.0]

    def handler(request: httpx.Request) -> httpx.Response:
        if _is_weather_request(request):
            return httpx.Response(200, json=weather)
        return httpx.Response(200, json=_api_payload(2))

    provider = _provider(handler, settings)
    series = provider.fetch_forecast(make_ground())

    assert series.slots[0].temperature_2m == -2.5
    assert series.slots[0].dew_point_2m == -8.0
    assert series.slots[1].temperature_2m == 1.0
    assert series.weather_provenance["status"] == "available"


def test_rate_limit_is_retried_using_retry_after(settings):
    aq_calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        weather_response = _weather_or_none(request, 1)
        if weather_response is not None:
            return weather_response
        aq_calls["count"] += 1
        if aq_calls["count"] == 1:
            return httpx.Response(429, headers={"Retry-After": "0.25"}, json={"error": "rate limit"})
        return httpx.Response(200, json=_api_payload(1))

    sleeps: list[float] = []
    provider = _provider(handler, settings, sleeps=sleeps, max_attempts=3)
    series = provider.fetch_forecast(make_ground())
    assert aq_calls["count"] == 2
    assert sleeps[0] == 0.25
    assert len(series.slots) == 1


def test_server_error_is_retried_with_exponential_backoff_then_succeeds(settings):
    aq_calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        weather_response = _weather_or_none(request, 1)
        if weather_response is not None:
            return weather_response
        aq_calls["count"] += 1
        if aq_calls["count"] <= 2:
            return httpx.Response(503, json={"error": "busy"})
        return httpx.Response(200, json=_api_payload(1))

    sleeps: list[float] = []
    provider = _provider(handler, settings, sleeps=sleeps, max_attempts=3)
    series = provider.fetch_forecast(make_ground())
    assert aq_calls["count"] == 3
    assert sleeps[:2] == [0.1, 0.2]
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

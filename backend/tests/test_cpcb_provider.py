"""Tests for the CPCB/OGD observed AQI adapter."""

from __future__ import annotations

import httpx
import pytest

from app.config import Settings
from app.models.air_quality import ValidationStatus
from app.services.cpcb_provider import CPCBOGDProvider, ProviderNotConfigured
from app.services.http_client import JsonHttpClient, ProviderError
from tests.conftest import FIXED_NOW, make_ground


def _settings(**overrides) -> Settings:
    base = dict(
        _env_file=None,
        mock_mode=False,
        storage_backend="memory",
        auto_seed_mock=False,
        log_level="CRITICAL",
        cpcb_enabled=True,
        cpcb_api_key="test-key-not-real",
        cpcb_limit=2,
        cpcb_max_pages=3,
    )
    base.update(overrides)
    return Settings(**base)


def _row(station="Test Station, Bengaluru - CPCB", last_update="16-12-2026 11:30:00", pollutant="PM2.5", avg="62", **extra):
    row = {
        "country": "India",
        "state": "Karnataka",
        "city": "Bengaluru",
        "station": station,
        "last_update": last_update,
        "latitude": "12.9816",
        "longitude": "77.6046",
        "pollutant_id": pollutant,
        "min_value": "50",
        "max_value": "70",
        "avg_value": avg,
    }
    row.update(extra)
    return row


def _payload(records, total=None, status="ok"):
    return {
        "status": status,
        "total": len(records) if total is None else total,
        "count": len(records),
        "limit": "2",
        "offset": "0",
        "records": records,
    }


def _provider(handler, settings):
    client = JsonHttpClient(
        timeout_seconds=1.0,
        max_attempts=2,
        backoff_base_seconds=0.0,
        transport=httpx.MockTransport(handler),
        sleep=lambda _: None,
    )
    return CPCBOGDProvider(settings, http_client=client, now_fn=lambda: FIXED_NOW)


def test_disabled_provider_is_not_configured():
    provider = CPCBOGDProvider(_settings(cpcb_enabled=False), now_fn=lambda: FIXED_NOW)
    with pytest.raises(ProviderNotConfigured) as info:
        provider.fetch_observed(make_ground())
    assert info.value.category == "not_configured"


def test_missing_api_key_is_not_configured():
    provider = CPCBOGDProvider(_settings(cpcb_api_key=""), now_fn=lambda: FIXED_NOW)
    with pytest.raises(ProviderNotConfigured) as info:
        provider.fetch_observed(make_ground())
    assert "CPCB_API_KEY" in info.value.message


def test_city_filter_query_and_record_parsing(settings):
    # Use the real settings with the key set, but override limit for one page of two rows.
    cfg = _settings(cpcb_limit=10)
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url).split("?")[0]
        seen["params"] = dict(request.url.params)
        rows = [
            _row(pollutant="PM2.5", avg="62"),
            _row(pollutant="PM10", avg="110"),
            _row(pollutant="NO2", avg="40"),
            _row(pollutant="O3", avg="not-a-number"),
            _row(pollutant="SO2", avg="-4"),
            _row(pollutant="PM10", avg="95"),  # duplicate pollutant row, ignored
            _row(pollutant="CO", avg="999"),  # outside the CPCB AQI scale, ignored
            # Older timestamp for the same station; must not win.
            _row(last_update="16-12-2026 10:30:00", pollutant="PM2.5", avg="25"),
        ]
        return httpx.Response(200, json=_payload(rows))

    provider = _provider(handler, cfg)
    ground = make_ground(nearest_monitoring_station_id=None)
    records = provider.fetch_observed(ground)

    assert seen["url"] == "https://api.data.gov.in/resource/3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69"
    assert seen["params"]["api-key"] == "test-key-not-real"
    assert seen["params"]["format"] == "json"
    assert seen["params"]["filters[city]"] == "Bengaluru"
    assert "filters[station]" not in seen["params"]
    assert "limit" in seen["params"] and "offset" in seen["params"]

    assert len(records) == 1
    record = records[0]
    assert record.source_type == "observed"
    assert record.is_mock is False
    assert record.source == "cpcb_ogd_realtime_aqi"
    assert record.station_name == "Test Station, Bengaluru - CPCB"
    assert record.observed_at.isoformat() == "2026-12-16T06:00:00+00:00"  # 11:30 IST
    assert record.observed_at == FIXED_NOW
    assert record.pollutant_subindices == {"NO2": 40.0, "PM10": 110.0, "PM2.5": 62.0}
    assert record.cpcb_aqi == 110.0  # max published sub-index, CPCB scale
    assert record.station_distance_km is not None and record.station_distance_km >= 0
    assert record.validation_status == ValidationStatus.PARTIALLY_VALID
    assert any("O3" in warning and "type" in warning for warning in record.warnings)
    assert any("SO2" in warning and "negative" in warning for warning in record.warnings)
    assert any("PM10" in warning and "duplicate" in warning for warning in record.warnings)
    assert any("CO" in warning and "CPCB AQI scale" in warning for warning in record.warnings)


def test_station_filter_is_used_when_ground_has_station_id():
    seen = {}
    cfg = _settings(cpcb_limit=100)

    def handler(request: httpx.Request) -> httpx.Response:
        seen["params"] = dict(request.url.params)
        return httpx.Response(200, json=_payload([_row(avg="51")]))

    provider = _provider(handler, cfg)
    ground = make_ground(nearest_monitoring_station_id="Test Station, Bengaluru - CPCB")
    records = provider.fetch_observed(ground)
    assert seen["params"]["filters[station]"] == "Test Station, Bengaluru - CPCB"
    assert "filters[city]" not in seen["params"]
    assert records[0].station_id == "Test Station, Bengaluru - CPCB"


def test_newest_timestamp_is_kept_when_same_station_has_multiple_updates():
    cfg = _settings(cpcb_limit=100)
    rows = [
        _row(last_update="16-12-2026 10:30:00", pollutant="PM2.5", avg="80"),
        _row(last_update="16-12-2026 11:30:00", pollutant="PM2.5", avg="42"),
        _row(last_update="16-12-2026 11:30:00", pollutant="PM10", avg="90"),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_payload(rows))

    provider = _provider(handler, cfg)
    records = provider.fetch_observed(make_ground(nearest_monitoring_station_id=None))
    assert len(records) == 1
    assert records[0].pollutant_subindices == {"PM10": 90.0, "PM2.5": 42.0}
    assert records[0].cpcb_aqi == 90.0


def test_alternative_field_names_pollutant_avg_are_accepted():
    cfg = _settings(cpcb_limit=100)
    row = _row(pollutant="PM2.5", avg=None)
    row.pop("avg_value")
    row["pollutant_avg"] = "77"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_payload([row]))

    records = _provider(handler, cfg).fetch_observed(make_ground(nearest_monitoring_station_id=None))
    assert records[0].cpcb_aqi == 77.0


def test_empty_records_returns_empty_list_not_invented_data():
    cfg = _settings(cpcb_limit=100)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_payload([]))

    records = _provider(handler, cfg).fetch_observed(make_ground(nearest_monitoring_station_id=None))
    assert records == []


def test_invalid_api_status_raises_provider_error():
    cfg = _settings(cpcb_limit=100)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"status": "error", "records": []})

    provider = _provider(handler, cfg)
    with pytest.raises(ProviderError) as info:
        provider.fetch_observed(make_ground(nearest_monitoring_station_id=None))
    assert info.value.category == "invalid_response"


def test_rows_with_invalid_fields_are_skipped():
    cfg = _settings(cpcb_limit=100)
    rows = [
        _row(latitude="bad", avg="50"),
        _row(last_update="not-a-date", avg="50"),
        _row(pollutant="", avg="50"),
        _row(last_update="16-12-2026 11:30:00", pollutant="PM2.5", avg="55"),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_payload(rows))

    records = _provider(handler, cfg).fetch_observed(make_ground(nearest_monitoring_station_id=None))
    assert len(records) == 1
    assert records[0].cpcb_aqi == 55.0
    assert any("skipped" in warning for warning in records[0].warnings)


def test_pagination_continues_until_total_is_reached(settings):
    cfg = _settings(cpcb_limit=1, cpcb_max_pages=3)
    calls = {"count": 0}
    pages = [
        _payload([_row(pollutant="PM2.5", avg="60")], total=2),
        _payload([_row(pollutant="PM10", avg="95")], total=2),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        index = calls["count"]
        calls["count"] += 1
        return httpx.Response(200, json=pages[min(index, 1)])

    records = _provider(handler, cfg).fetch_observed(make_ground(nearest_monitoring_station_id=None))
    assert calls["count"] == 2
    assert records[0].pollutant_subindices == {"PM10": 95.0, "PM2.5": 60.0}
    assert records[0].cpcb_aqi == 95.0


def test_api_key_is_never_placed_in_error_message(settings):
    cfg = _settings(cpcb_limit=100)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"error": "invalid key"})

    provider = _provider(handler, cfg)
    with pytest.raises(ProviderError) as info:
        provider.fetch_observed(make_ground(nearest_monitoring_station_id=None))
    assert "test-key-not-real" not in str(info.value)
    assert "api-key" not in str(info.value).lower()

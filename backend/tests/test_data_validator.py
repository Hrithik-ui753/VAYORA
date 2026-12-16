"""Tests for the data validation engine."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.models.air_quality import ValidationStatus
from app.services.data_validator import (
    DataValidator,
    PayloadValidationError,
    apply_staleness,
    is_number,
    validate_coordinates,
)
from tests.conftest import FIXED_NOW

UTC = timezone.utc


def _payload(**hourly_overrides):
    hourly = {
        "time": ["2026-12-16T11:30", "2026-12-16T12:30"],
        "pm2_5": [20.0, 25.0],
        "pm10": [40.0, 45.0],
        "ozone": [50.0, 55.0],
        "nitrogen_dioxide": [10.0, 12.0],
    }
    hourly.update(hourly_overrides)
    return {
        "latitude": 12.97,
        "longitude": 77.59,
        "timezone": "Asia/Kolkata",
        "hourly_units": {"pm2_5": "µg/m³"},
        "hourly": hourly,
    }


def _validate(payload, **kwargs):
    return DataValidator().validate_forecast_payload(
        payload,
        ground_id="g1",
        latitude=12.97,
        longitude=77.59,
        fetched_at=FIXED_NOW,
        source="test_source",
        requested_hours=kwargs.pop("requested_hours", 2),
        **kwargs,
    )


def test_valid_payload_normalizes_timestamps_to_utc():
    series = _validate(_payload())
    assert series.validation_status == ValidationStatus.VALID
    assert series.warnings == []
    assert len(series.slots) == 2
    # 11:30 IST == 06:00 UTC
    assert series.slots[0].forecast_at == FIXED_NOW
    assert series.slots[0].pm2_5 == 20.0
    assert series.source_type == "modelled_forecast"
    assert series.is_mock is False


def test_missing_value_stays_none_and_is_never_zero():
    series = _validate(_payload(pm2_5=[None, 25.0]))
    first = series.slots[0]
    assert first.pm2_5 is None
    assert first.pm2_5 != 0.0
    assert first.validation_status == ValidationStatus.PARTIALLY_VALID
    assert series.validation_status == ValidationStatus.PARTIALLY_VALID
    assert any("missing" in warning and "zero was not substituted" in warning for warning in series.warnings)
    assert any("pm2_5: missing value" in warning for warning in first.warnings)


def test_negative_values_are_rejected_and_reported():
    series = _validate(_payload(pm10=[-5.0, 45.0], nitrogen_dioxide=[-1.0, 12.0]))
    first, second = series.slots
    assert first.pm10 is None
    assert first.nitrogen_dioxide is None
    assert first.pm2_5 == 20.0
    assert first.validation_status == ValidationStatus.PARTIALLY_VALID
    assert second.pm10 == 45.0
    assert any("negative" in warning and "pm10" in warning for warning in series.warnings)
    assert any("negative" in warning for warning in first.warnings)
    assert any("negative" in warning for warning in series.warnings if "nitrogen_dioxide" in warning)


def test_missing_pollutant_field_marks_partial_but_keeps_slot():
    payload = _payload()
    del payload["hourly"]["ozone"]
    series = _validate(payload)
    assert len(series.slots) == 2
    assert all(slot.ozone is None for slot in series.slots)
    assert all(slot.pm2_5 is not None for slot in series.slots)
    assert series.validation_status == ValidationStatus.PARTIALLY_VALID
    assert any("ozone" in warning and "missing" in warning for warning in series.warnings)


def test_field_list_shorter_than_time_list_is_missing_not_zero():
    payload = _payload(pm10=[40.0], ozone=[50.0, 55.0], nitrogen_dioxide=[10.0, 12.0])
    series = _validate(payload)
    assert series.slots[1].pm10 is None
    assert series.slots[0].pm10 == 40.0
    assert series.validation_status == ValidationStatus.PARTIALLY_VALID


def test_unexpected_types_are_ignored():
    series = _validate(_payload(pm2_5=["20", True], ozone=[float("nan"), 55.0]))
    first, second = series.slots
    assert first.pm2_5 is None
    assert second.pm2_5 is None
    assert first.ozone is None
    assert second.ozone == 55.0
    assert any("unexpected type" in warning for warning in series.warnings)
    assert first.validation_status == ValidationStatus.PARTIALLY_VALID


def test_duplicate_timestamps_keep_first_occurrence():
    payload = _payload()
    payload["hourly"]["time"].append("2026-12-16T11:30")
    payload["hourly"]["pm2_5"].append(999.0)
    payload["hourly"]["pm10"].append(45.0)
    payload["hourly"]["ozone"].append(55.0)
    payload["hourly"]["nitrogen_dioxide"].append(12.0)
    series = _validate(payload, requested_hours=3)
    assert len(series.slots) == 2
    assert series.slots[0].pm2_5 == 20.0
    assert any("Duplicate forecast timestamp" in warning for warning in series.warnings)
    assert series.validation_status == ValidationStatus.PARTIALLY_VALID


def test_invalid_or_missing_timestamp_is_skipped():
    payload = _payload(time=["not-a-time", "2026-12-16T12:30"])
    series = _validate(payload, requested_hours=2)
    assert len(series.slots) == 1
    assert any("timestamp" in warning.lower() for warning in series.warnings)
    assert series.validation_status == ValidationStatus.PARTIALLY_VALID


def test_slots_with_all_values_missing_are_omitted_and_invalid_when_none_left():
    payload = _payload(time=["2026-12-16T11:30"], pm2_5=[None], pm10=[None], ozone=[None], nitrogen_dioxide=[None])
    series = _validate(payload, requested_hours=1)
    assert series.slots == []
    assert series.validation_status == ValidationStatus.INVALID
    assert any("No usable forecast slots" in warning for warning in series.warnings)


def test_short_coverage_is_flagged_partial():
    series = _validate(_payload(), requested_hours=48)
    assert len(series.slots) == 2
    assert series.validation_status == ValidationStatus.PARTIALLY_VALID
    assert any("2 of 48 requested hours" in warning for warning in series.warnings)


@pytest.mark.parametrize("bad_payload", [None, [], "text", {}, {"hourly": {}}, {"hourly": {"time": []}}, {"hourly": {"time": "x"}}])
def test_structurally_invalid_payloads_raise(bad_payload):
    with pytest.raises(PayloadValidationError):
        _validate(bad_payload)


def test_invalid_response_coordinates_produce_warning():
    payload = _payload()
    payload["latitude"] = "not-a-number"
    series = _validate(payload)
    assert series.validation_status == ValidationStatus.PARTIALLY_VALID
    assert any("coordinates" in warning for warning in series.warnings)


def test_metadata_is_kept_when_present_and_not_invented():
    payload = _payload()
    payload["model"] = "cams_test_model"
    payload["generationtime_ms"] = 1.2
    series = _validate(payload)
    assert series.model_metadata["model"] == "cams_test_model"
    assert series.model_metadata["model_metadata_available"] is True

    series_without_model = _validate(_payload())
    assert series_without_model.model_metadata["model_metadata_available"] is False
    assert "model" not in series_without_model.model_metadata
    assert "models" not in series_without_model.model_metadata


def test_is_number_rejects_bool_nan_and_strings():
    assert is_number(1) is True
    assert is_number(1.5) is True
    assert is_number(True) is False
    assert is_number(False) is False
    assert is_number(float("nan")) is False
    assert is_number(float("inf")) is False
    assert is_number("12") is False
    assert is_number(None) is False


def test_validate_coordinates():
    assert validate_coordinates(12.9, 77.6) == []
    assert validate_coordinates(91.0, 77.6)
    assert validate_coordinates(-91.0, 77.6)
    assert validate_coordinates(12.9, 181.0)
    assert validate_coordinates(12.9, -181.0)
    assert validate_coordinates("bad", 77.6)


@pytest.mark.parametrize(
    ("value", "expected", "reason"),
    [
        ("45", 45.0, None),
        (" 45.5 ", 45.5, None),
        (45, 45.0, None),
        (0, 0.0, None),
        (500, 500.0, None),
        (None, None, "missing"),
        ("", None, "missing"),
        ("-1", None, "negative"),
        (-5, None, "negative"),
        ("abc", None, "unexpected_type"),
        (True, None, "unexpected_type"),
        ("501", None, "out_of_range"),
        (float("nan"), None, "unexpected_type"),
    ],
)
def test_validate_observed_value(value, expected, reason):
    result, actual_reason = DataValidator.validate_observed_value(value)
    assert result == expected
    assert actual_reason == reason


def test_apply_staleness_marks_old_valid_or_partial_data_stale():
    old = FIXED_NOW - timedelta(minutes=400)
    status, warnings = apply_staleness(
        ValidationStatus.VALID, old, FIXED_NOW, 360, label="Forecast fetch"
    )
    assert status == ValidationStatus.STALE
    assert warnings and "stale" in warnings[0]

    status, warnings = apply_staleness(
        ValidationStatus.PARTIALLY_VALID, old, FIXED_NOW, 360, label="Forecast fetch"
    )
    assert status == ValidationStatus.STALE
    assert warnings


def test_apply_staleness_keeps_invalid_and_fresh_status():
    old = FIXED_NOW - timedelta(minutes=400)
    status, warnings = apply_staleness(ValidationStatus.INVALID, old, FIXED_NOW, 360, label="Forecast fetch")
    assert status == ValidationStatus.INVALID
    assert warnings == []

    status, warnings = apply_staleness(
        ValidationStatus.VALID, FIXED_NOW - timedelta(minutes=10), FIXED_NOW, 360, label="Forecast fetch"
    )
    assert status == ValidationStatus.VALID
    assert warnings == []


def test_datetime_helpers_require_aware_values():
    from app.utils.datetime_utils import ensure_utc, parse_cpcb_timestamp, parse_open_meteo_local

    with pytest.raises(ValueError):
        ensure_utc(datetime(2026, 12, 16, 6, 0))
    assert parse_open_meteo_local("2026-12-16T11:30") == datetime(2026, 12, 16, 6, 0, tzinfo=UTC)
    assert parse_cpcb_timestamp("16-12-2026 11:30:00") == datetime(2026, 12, 16, 6, 0, tzinfo=UTC)

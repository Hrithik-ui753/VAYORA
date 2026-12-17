"""Shared helpers for historical observation and forecast-snapshot queries.

DynamoDB stores forecast snapshots in the existing forecasts table under a
separate partition key (``snapshot#<ground_id>``) and a composite sort key
(``<forecast_at>#<forecast_run_at>``). The in-memory repository uses the same
sort-key format so both backends order and paginate history identically.
"""

from __future__ import annotations

import base64
import binascii
import json
from datetime import datetime

from app.utils.datetime_utils import ensure_utc, parse_iso, to_iso

DEFAULT_SNAPSHOT_RETENTION_DAYS = 30
SNAPSHOT_PARTITION_PREFIX = "snapshot#"


def snapshot_partition(ground_id: str) -> str:
    return f"{SNAPSHOT_PARTITION_PREFIX}{ground_id}"


def snapshot_sort_key(forecast_at: datetime, forecast_run_at: datetime) -> str:
    return f"{to_iso(forecast_at)}#{to_iso(forecast_run_at)}"


def parse_snapshot_sort_key(value: str) -> tuple[datetime, datetime]:
    if not isinstance(value, str):
        raise ValueError("Invalid snapshot cursor.")
    parts = value.split("#")
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise ValueError("Invalid snapshot cursor.")
    try:
        return parse_iso(parts[0]), parse_iso(parts[1])
    except (TypeError, ValueError) as exc:
        raise ValueError("Invalid snapshot cursor.") from exc


def encode_cursor(payload: dict) -> str:
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode_cursor(token: str) -> dict:
    if not isinstance(token, str) or not token.strip():
        raise ValueError("Invalid cursor.")
    text = token.strip()
    padding = "=" * (-len(text) % 4)
    try:
        raw = base64.urlsafe_b64decode((text + padding).encode("ascii"))
        payload = json.loads(raw.decode("utf-8"))
    except (binascii.Error, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise ValueError("Invalid cursor.") from exc
    if not isinstance(payload, dict):
        raise ValueError("Invalid cursor.")
    return payload


def encode_time_cursor(after: datetime) -> str:
    return encode_cursor({"after": to_iso(after)})


def decode_time_cursor(token: str) -> datetime:
    payload = decode_cursor(token)
    after = payload.get("after")
    if not isinstance(after, str) or not after:
        raise ValueError("Invalid cursor.")
    try:
        return parse_iso(after)
    except (TypeError, ValueError) as exc:
        raise ValueError("Invalid cursor.") from exc


def encode_snapshot_cursor(after_sort_key: str) -> str:
    return encode_cursor({"after": after_sort_key})


def decode_snapshot_cursor(token: str) -> str:
    payload = decode_cursor(token)
    after = payload.get("after")
    if not isinstance(after, str) or not after:
        raise ValueError("Invalid snapshot cursor.")
    parse_snapshot_sort_key(after)
    return after


def normalize_time_range(
    start: datetime | None, end: datetime | None
) -> tuple[datetime | None, datetime | None]:
    """Return UTC-aware bounds and reject invalid ranges. ``end`` is exclusive."""
    start_utc = ensure_utc(start) if start is not None else None
    end_utc = ensure_utc(end) if end is not None else None
    if start_utc is not None and end_utc is not None and start_utc >= end_utc:
        raise ValueError("start must be before end.")
    return start_utc, end_utc

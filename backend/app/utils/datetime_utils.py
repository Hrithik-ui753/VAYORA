"""Timezone-safe datetime helpers."""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

UTC = timezone.utc
INDIA_TZ = ZoneInfo("Asia/Kolkata")


def utc_now() -> datetime:
    return datetime.now(UTC)


def ensure_utc(value: datetime) -> datetime:
    """Return an aware UTC datetime. Reject naive values instead of guessing."""
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Naive datetimes are not allowed. Provide a timezone offset.")
    return value.astimezone(UTC)


def parse_iso(value: str | datetime) -> datetime:
    if isinstance(value, datetime):
        return ensure_utc(value)
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    return ensure_utc(parsed)


def parse_open_meteo_local(value: str, tz: ZoneInfo = INDIA_TZ) -> datetime:
    """Parse an Open-Meteo local timestamp (normally without offset) and return UTC."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Timestamp must be a non-empty string.")
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        parsed = parsed.replace(tzinfo=tz)
    return parsed.astimezone(UTC)


def parse_cpcb_timestamp(value: object, tz: ZoneInfo = INDIA_TZ) -> datetime:
    """Parse the timestamp published by OGD for the CPCB real-time AQI resource."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("CPCB last_update must be a non-empty string.")
    text = value.strip()
    formats = ("%d-%m-%Y %H:%M:%S", "%d-%m-%Y %H:%M", "%Y-%m-%d %H:%M:%S")
    for fmt in formats:
        try:
            parsed = datetime.strptime(text, fmt)
            return parsed.replace(tzinfo=tz).astimezone(UTC)
        except ValueError:
            continue
    # Last attempt: ISO-8601 with an explicit offset.
    iso_text = text[:-1] + "+00:00" if text.endswith("Z") else text
    parsed = datetime.fromisoformat(iso_text)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        parsed = parsed.replace(tzinfo=tz)
    return parsed.astimezone(UTC)


def to_iso(value: datetime) -> str:
    return ensure_utc(value).isoformat().replace("+00:00", "Z")


def floor_hour(value: datetime) -> datetime:
    utc_value = ensure_utc(value)
    return utc_value.replace(minute=0, second=0, microsecond=0)


def epoch_seconds(value: datetime) -> int:
    return int(ensure_utc(value).timestamp())


def age_minutes(now: datetime, reference: datetime) -> float:
    return (ensure_utc(now) - ensure_utc(reference)).total_seconds() / 60.0


def format_local(value: datetime, tz: ZoneInfo = INDIA_TZ, fmt: str = "%d %b %Y, %H:%M %Z") -> str:
    return ensure_utc(value).astimezone(tz).strftime(fmt)


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in kilometres."""
    radius_km = 6371.0088
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    return radius_km * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def hours_between(start: datetime, end: datetime) -> float:
    return (ensure_utc(end) - ensure_utc(start)).total_seconds() / 3600.0


def add_hours(value: datetime, hours: int | float) -> datetime:
    return ensure_utc(value) + timedelta(hours=hours)

"""Indian CPCB / OGD observed AQI adapter.

Verified official resource (OGD platform, Government of India):
  Base URL:   https://api.data.gov.in/resource
  Resource:   3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69
  Title:      Real time Air Quality Index from various locations
  Publisher:  Ministry of Environment, Forest and Climate Change / CPCB
  Auth:       `api-key` query parameter. Get a free key from data.gov.in.
  Response:   JSON object with `records`; each record is one pollutant row with
              country, state, city, station, last_update, latitude, longitude,
              pollutant_id, min_value, max_value, avg_value.
  Note:       Some responses name the value fields pollutant_min/pollutant_max/
              pollutant_avg. Both names are accepted.
  Values are the published CPCB pollutant AQI sub-indices, not concentrations in
  µg/m³. The station AQI is derived as the maximum valid published sub-index.

If CPCB_ENABLED is false or CPCB_API_KEY is missing, this provider raises
ProviderNotConfigured. The rest of the backend keeps working in forecast-only mode.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Protocol

from app.config import Settings
from app.models.air_quality import ObservedAQIRecord, ValidationStatus
from app.models.ground import Ground
from app.services.data_validator import DataValidator
from app.services.http_client import JsonHttpClient, ProviderError
from app.services.secret_provider import CpcbApiKeyResolver
from app.utils.datetime_utils import haversine_km, parse_cpcb_timestamp, utc_now
from app.utils.logging import get_logger

logger = get_logger(__name__)

CPCB_SOURCE = "cpcb_ogd_realtime_aqi"
CPCB_RESOURCE_TITLE = "Real time Air Quality Index from various locations"
CPCB_SCALE_NOTE = "Indian CPCB AQI scale (0-500); not US AQI and not mixed with forecast concentrations."


class ObservedProvider(Protocol):
    def fetch_observed(self, ground: Ground) -> list[ObservedAQIRecord]: ...


class ProviderNotConfigured(ProviderError):
    def __init__(self, message: str, *, provider: str = "cpcb_ogd") -> None:
        super().__init__(message, provider=provider, category="not_configured", retryable=False)


def _canonical_pollutant(pollutant_id: str) -> str:
    cleaned = pollutant_id.strip().upper().replace("_", ".").replace(" ", "")
    aliases = {"PM25": "PM2.5", "PM2.5": "PM2.5", "PM10": "PM10"}
    return aliases.get(cleaned, cleaned)


@dataclass
class _StationGroup:
    station_name: str
    city: str | None
    latitude: float
    longitude: float
    observed_at: datetime
    subindices: dict[str, float] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    @property
    def cpcb_aqi(self) -> float:
        return max(self.subindices.values())


class CPCBOGDProvider:
    def __init__(
        self,
        settings: Settings,
        *,
        http_client: JsonHttpClient | None = None,
        validator: DataValidator | None = None,
        secret_resolver: CpcbApiKeyResolver | None = None,
        now_fn: Callable[[], datetime] = utc_now,
    ) -> None:
        self.settings = settings
        self.secret_resolver = secret_resolver or CpcbApiKeyResolver(settings)
        self.validator = validator or DataValidator(settings.default_timezone)
        self.http_client = http_client or JsonHttpClient(
            timeout_seconds=settings.cpcb_timeout_seconds,
            max_attempts=settings.http_max_attempts,
            backoff_base_seconds=settings.http_backoff_base_seconds,
            backoff_max_seconds=settings.http_backoff_max_seconds,
        )
        self.now_fn = now_fn

    @property
    def resource_url(self) -> str:
        return f"{self.settings.cpcb_base_url.rstrip('/')}/{self.settings.cpcb_resource_id}"

    def _fetch_rows(self, filter_key: str, filter_value: str) -> tuple[list[dict[str, Any]], bool]:
        if not self.settings.cpcb_enabled:
            raise ProviderNotConfigured("CPCB/OGD observed data is disabled (set CPCB_ENABLED=true).")
        api_key = self.secret_resolver.get_api_key()
        if not api_key:
            raise ProviderNotConfigured(
                "CPCB/OGD observed data needs a data.gov.in API key (set CPCB_API_KEY, or set "
                "CPCB_SECRET_PROVIDER with CPCB_API_KEY_SECRET_NAME)."
            )

        rows: list[dict[str, Any]] = []
        offset = 0
        truncated = False
        for page in range(self.settings.cpcb_max_pages):
            params: dict[str, Any] = {
                "api-key": api_key,
                "format": "json",
                "limit": self.settings.cpcb_limit,
                "offset": offset,
                filter_key: filter_value,
            }
            payload = self.http_client.get_json(self.resource_url, params=params, provider="cpcb_ogd")
            status = str(payload.get("status", "")).lower()
            records = payload.get("records")
            if status != "ok" or not isinstance(records, list):
                raise ProviderError(
                    "CPCB/OGD response is missing a valid records list.",
                    provider="cpcb_ogd",
                    category="invalid_response",
                    retryable=False,
                )
            page_rows = [row for row in records if isinstance(row, dict)]
            rows.extend(page_rows)
            try:
                total = int(payload.get("total", len(rows)))
            except (TypeError, ValueError):
                total = len(rows)
            offset += self.settings.cpcb_limit
            if not page_rows or len(rows) >= total or len(page_rows) < self.settings.cpcb_limit:
                break
            if page == self.settings.cpcb_max_pages - 1:
                truncated = True
        return rows, truncated

    def fetch_observed(self, ground: Ground) -> list[ObservedAQIRecord]:
        station_filter = (ground.nearest_monitoring_station_id or "").strip()
        if station_filter:
            filter_key, filter_value = "filters[station]", station_filter
        else:
            filter_key, filter_value = "filters[city]", ground.city
        rows, truncated = self._fetch_rows(filter_key, filter_value)
        if not rows:
            logger.info(
                "cpcb_no_rows",
                extra={
                    "event": "cpcb_no_rows",
                    "ground_id": ground.ground_id,
                    "filter_kind": filter_key,
                },
            )
            return []
        records = self.parse_rows(
            rows,
            ground=ground,
            configured_station_id=station_filter or None,
            truncated=truncated,
        )
        records.sort(key=lambda item: (item.station_distance_km if item.station_distance_km is not None else 1e9))
        logger.info(
            "cpcb_observed_parsed",
            extra={
                "event": "cpcb_observed_parsed",
                "ground_id": ground.ground_id,
                "record_count": len(records),
                "row_count": len(rows),
            },
        )
        return records

    def parse_rows(
        self,
        rows: list[dict[str, Any]],
        *,
        ground: Ground,
        configured_station_id: str | None = None,
        truncated: bool = False,
    ) -> list[ObservedAQIRecord]:
        """Group pollutant rows by station and keep the latest timestamp per station."""
        groups: dict[tuple[str, str], _StationGroup] = {}
        skipped_rows = 0
        fetched_at = self.now_fn()

        for row in rows:
            station_name = str(row.get("station") or "").strip()
            pollutant_raw = str(row.get("pollutant_id") or "").strip()
            if not station_name or not pollutant_raw:
                skipped_rows += 1
                continue

            try:
                observed_at = parse_cpcb_timestamp(row.get("last_update"), self.validator.tz)
                latitude = float(row.get("latitude"))
                longitude = float(row.get("longitude"))
            except (TypeError, ValueError):
                skipped_rows += 1
                continue
            if not (-90.0 <= latitude <= 90.0 and -180.0 <= longitude <= 180.0):
                skipped_rows += 1
                continue

            raw_value = row.get("avg_value", row.get("pollutant_avg"))
            value, reason = self.validator.validate_observed_value(raw_value)
            group_key = (station_name, ground.ground_id)
            group = groups.get(group_key)
            if group is None:
                group = _StationGroup(
                    station_name=station_name,
                    city=str(row.get("city")).strip() if row.get("city") else None,
                    latitude=latitude,
                    longitude=longitude,
                    observed_at=observed_at,
                )
                groups[group_key] = group
            elif observed_at > group.observed_at:
                # Keep only the newest timestamp for the station.
                group.observed_at = observed_at
                group.latitude = latitude
                group.longitude = longitude
                group.subindices.clear()
                group.warnings.clear()

            if observed_at < group.observed_at:
                continue

            pollutant = _canonical_pollutant(pollutant_raw)
            if value is None:
                if reason == "missing":
                    continue
                if reason == "negative":
                    group.warnings.append(f"{pollutant}: negative value ignored; zero was not substituted.")
                elif reason == "out_of_range":
                    group.warnings.append(f"{pollutant}: value above the CPCB AQI scale maximum (500) ignored.")
                else:
                    group.warnings.append(f"{pollutant}: unexpected value type ignored.")
                continue
            if pollutant in group.subindices:
                group.warnings.append(f"{pollutant}: duplicate pollutant row ignored.")
                continue
            group.subindices[pollutant] = value

        records: list[ObservedAQIRecord] = []
        for group in groups.values():
            if not group.subindices:
                continue
            warnings = list(dict.fromkeys(group.warnings))
            if skipped_rows:
                warnings.append(f"{skipped_rows} CPCB row(s) had missing or invalid fields and were skipped.")
            if truncated:
                warnings.append("CPCB/OGD result was truncated at CPCB_MAX_PAGES; more rows may exist.")
            records.append(
                ObservedAQIRecord(
                    ground_id=ground.ground_id,
                    observed_at=group.observed_at,
                    fetched_at=fetched_at,
                    station_id=configured_station_id,
                    station_name=group.station_name,
                    city=group.city or ground.city,
                    latitude=group.latitude,
                    longitude=group.longitude,
                    station_distance_km=round(
                        haversine_km(ground.latitude, ground.longitude, group.latitude, group.longitude), 3
                    ),
                    cpcb_aqi=group.cpcb_aqi,
                    pollutant_subindices=dict(sorted(group.subindices.items())),
                    source=CPCB_SOURCE,
                    source_type="observed",
                    is_mock=False,
                    validation_status=ValidationStatus.PARTIALLY_VALID if warnings else ValidationStatus.VALID,
                    warnings=warnings,
                )
            )
        return records

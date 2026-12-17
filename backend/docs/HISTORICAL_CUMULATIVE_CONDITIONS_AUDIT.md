# Historical Weather, Cumulative Air Quality, Dew & Heat Intelligence — Audit

**Project:** VAYORA (Clear Air Window)  
**Date:** 2026-12-17  
**Scope:** Pre-implementation audit of existing VAYORA backend services, storage, and documentation for historical weather, cumulative air quality, dew and heat intelligence.  
**Constraints:** Local workspace only. No deployment, AWS infrastructure changes, authentication changes, new dependencies, staging, commits, or Phase 6.4 work.

---

## 1. Existing infrastructure found

| Area | Existing component | What it already provides | Gap for this phase |
|---|---|---|---|
| Observed air quality | `ObservedAQIRecord`, repository `list_observations`, CPCB/OGD provider | Observed CPCB AQI, pollutant sub-indices, station metadata, timestamps, freshness and validation status | No observed weather variables (temperature, humidity, rainfall, wind) are stored |
| Historical forecasts | `ForecastSlotRecord`, `ForecastSnapshotRecord`, repository `list_forecast_snapshots` | Dated forecast target values keyed by forecast target time and forecast run time | No cumulative analysis, deduplication, coverage summaries or weather-history windows |
| Current forecast | `ForecastSeries`, repository `get_forecast_series` | Current modelled regional forecast slots and metadata | No historical context or practice-period persistence summary |
| Weather fields | `models/air_quality.py`, `DataValidator` | Five core weather fields: temperature, relative humidity, dew point, wind speed, cloud cover | Missing precipitation (mm) and wind direction (°) needed for cumulative rainfall and transport context |
| Providers | `OpenMeteoProvider`, `MockForecastProvider` | Modelled forecast generation and deterministic synthetic mock data | Core weather only; no extended fields |
| Dew intelligence | `MicroclimateService` (existing Dew & Ground Moisture Intelligence implementation) | Separate regional dew potential, ground-specific dew susceptibility and actual ground moisture status | No historical dew context (previous night, recent rainfall, wind/cloud history) |
| Historical API | `/air-quality/{ground_id}/history` | Paginated observed AQI and forecast snapshot history | Not a combined cumulative environmental assessment |
| API and wiring | `api/routes.py`, `container.py` | Service wiring, response envelope, validation and error handling | No historical conditions endpoint or service |

### 1.1 Repository and model capabilities reused

- `Repository.list_observations(ground_id, start, end, limit, cursor)` returns observed CPCB records.
- `Repository.list_forecast_snapshots(ground_id, start, end, limit, cursor)` returns dated modelled forecast snapshots.
- `Repository.get_forecast_series(ground_id)` returns the current forecast series.
- `put_forecast_series` already persists forecast snapshots alongside the current series.
- `MicroclimateService.assess_ground` already keeps three dew/moisture outputs separate.
- `DataValidator` already validates timestamps, missing values, stale flags, mock flags and provenance.
- Existing `air_quality.py` models and repository serialization determine what can be stored without new AWS resources.

### 1.2 Known pre-existing issue

`backend/tests/test_dynamodb_history_filter_pagination.py` already fails collection with an `IndentationError`. It is unrelated to this phase and was not modified.

---

## 2. Gaps against the requested capabilities

| Requirement | Audit finding |
|---|---|
| 24h, 3d, 7d, 14d, 30d historical analysis | No endpoint combined observations and forecast snapshots across these five windows. |
| Distinguish observations from historical forecasts | Data exists separately, but no shared response showed coverage, missing intervals, source, timestamps and freshness side by side. |
| Historical forecast deduplication | Multiple forecast runs can target the same hour. No shared logic prevented double-counting. |
| Time alignment | Stored slots can use `:30` UTC (IST-local provider stamps) or `:00`. No shared coverage grid handled both. |
| Cumulative rainfall | Precipitation was not stored or requested. |
| Wind direction and transport context | Wind direction was not stored or requested. |
| Air quality trends, persistence and sudden changes | No 24h/7d trend, persistent-run or sudden-change analysis. |
| Dew historical context | Current screening existed, but previous-night conditions, recent rainfall and wind/cloud history were not combined. |
| Heat persistence | No previous-24h extremes, 3d/7d trends, consecutive hot days/nights or practice-period summary. |
| Cricket practice impact | No separate batting, bowling, fielding and general-practice assessments. |
| Data quality protections | Needed explicit rules for null preservation, partial rainfall, AQI scale separation, experimental labels, confidence, coverage and no artificial ground differences. |

---

## 3. Data availability and provenance findings

1. **Observed weather history is not stored.** Historical weather context can only come from historical forecast snapshots (modelled) and the current forecast. These must be labelled as modelled regional data, not observed weather.
2. **Observed CPCB AQI is a different scale from modelled pollutant concentrations.** Observed AQI uses the Indian CPCB 0–500 scale. Modelled forecast PM2.5 and PM10 are µg/m³ values. They must never be merged or converted to US AQI.
3. **Forecast snapshots are historical forecasts, not outcomes.** They show what was forecast for a past target hour. They must not be presented as observed readings.
4. **No actual ground moisture measurements are stored.** Only reported ground metadata (including irrigation status and time) exists. Actual ground moisture must remain unavailable unless measured or reliably reported.
5. **Regional weather is provider-grid output.** Grounds in the same provider grid cell can share identical weather. Per-ground metadata must not be used to alter regional weather values.

---

## 4. Design decisions

| Decision | Reason |
|---|---|
| Add one endpoint: `GET /historical-conditions/{ground_id}?practice_horizon_hours=24` managed by a new `HistoricalConditionsService` | One display-ready response avoids duplicating existing history, air-quality and microclimate APIs. |
| Reuse `list_observations`, `list_forecast_snapshots`, `get_forecast_series` and `MicroclimateService` | Reuses existing storage, provenance, validation and dew logic. |
| Add optional extended weather fields `precipitation` (mm) and `wind_direction_10m` (°) | Needed for cumulative rainfall and wind transport. Core weather fields remain unchanged so older payloads and snapshots stay valid. |
| Validate extended weather fields only when present in a payload | Backward compatibility with existing stored data and provider payloads. |
| Deduplicate snapshots to one value per target hour using the latest run issued at or before the target | Avoids double-counting and lookahead. |
| Use half-open windows `[now - days, now)` and an hourly grid aligned to stored slot offset | Makes coverage, missing intervals and totals deterministic across `:00` and `:30` slot grids. |
| Keep missing values `null`; partial rainfall sums marked `complete=false` | Prevents zero-fill and misleading totals. |
| Use transparent experimental heuristics with explicit thresholds | Required until heuristics are validated against ground observations. |
| Do not calculate an official heat index | Required inputs and validated calculation are not available. |
| Combine practice-impact signals by maximum severity per unique signal | Avoids double-counting dew, rain, heat, wind and air quality. |

---

## 5. Planned deliverables

- `backend/docs/HISTORICAL_CUMULATIVE_CONDITIONS_AUDIT.md` (this document)
- `backend/docs/HISTORICAL_CUMULATIVE_CONDITIONS_IMPLEMENTATION_REPORT.md`
- `backend/docs/HISTORICAL_CUMULATIVE_CONDITIONS_CODE_REVIEW.md`
- Tests covering historical coverage, missing data, stale data, time alignment, cumulative rainfall, heat persistence, dew analysis, air quality trends, practice impact, API validation and weather-field persistence.
- API documentation update in `backend/docs/API.md`.

# Historical Weather, Cumulative Air Quality, Dew & Heat Intelligence — Implementation Report

**Project:** VAYORA (Clear Air Window)  
**Date:** 2026-12-17  
**Companion documents:** `HISTORICAL_CUMULATIVE_CONDITIONS_AUDIT.md` (pre-implementation audit), `HISTORICAL_CUMULATIVE_CONDITIONS_CODE_REVIEW.md` (review and closure).

---

## 1. Result summary

- Added one endpoint: `GET /historical-conditions/{ground_id}?practice_horizon_hours=24`.
- Added `HistoricalConditionsService` and pure helper module for coverage, alignment, deduplication, trends, rainfall, wind/cloud, hot streaks and previous-night bounds.
- Extended stored weather with optional `precipitation` (mm) and `wind_direction_10m` (°) while keeping the original five core weather fields unchanged.
- Reused existing observation history, forecast snapshot storage, current forecast series and `MicroclimateService`.
- No new API duplication, AWS resources, dependencies, authentication changes, deployment, staging or commits. Phase 6.4 was not started.
- Verification: **123 targeted tests passed** (including 23 new tests in 2 new files), and `py_compile` passed for all changed modules.
- Known pre-existing uncollectable test `tests/test_dynamodb_history_filter_pagination.py` remains untouched.

---

## 2. Files changed

| File | Change |
|---|---|
| `backend/app/models/air_quality.py` | Added `EXTENDED_WEATHER_FIELDS`, `ALL_WEATHER_FIELDS`, units, and optional `precipitation` / `wind_direction_10m` fields on weather, forecast slot and snapshot records plus record builders. |
| `backend/app/services/data_validator.py` | Validates extended weather fields when present, including range checks (`precipitation >= 0`, `wind_direction_10m` 0–360), missing-value warnings and completeness. |
| `backend/app/services/open_meteo.py` | Requests and maps all weather variables (`ALL_WEATHER_FIELDS`) in the forecast payload. |
| `backend/app/services/mock_providers.py` | Generates deterministic synthetic precipitation and wind direction shared by the provider grid cell. |
| `backend/app/services/microclimate_service.py` | Includes extended weather fields in screening output and weather signature. |
| `backend/app/services/historical_conditions_helpers.py` | New pure helpers for windows, grid alignment, coverage, missing intervals, snapshot deduplication, trends, rainfall, wind direction, cloud/wind summaries, daily temperature extremes and hot streaks. |
| `backend/app/services/historical_conditions_service.py` | New service that builds historical coverage, air-quality trend, dew context, heat persistence, cricket practice impact, data quality and provenance. |
| `backend/app/container.py` | Wires `HistoricalConditionsService` into the container. |
| `backend/app/api/routes.py` | Adds `GET /historical-conditions/{ground_id}` with validated `practice_horizon_hours` (1–48, default 24). |
| `backend/tests/conftest.py`, `backend/tests/test_open_meteo.py` | Updated only for additive weather-field expectations. |
| `backend/tests/test_historical_conditions.py` | New 16-test suite for coverage, missing data, partial rainfall, staleness, time alignment, deduplication, heat, dew, air quality, practice impact and helper edge cases. |
| `backend/tests/test_historical_conditions_api.py` | New 7-test suite for endpoint envelope, errors, OpenAPI, mock-seeded data, extended weather validation and snapshot persistence. |
| `backend/docs/API.md` | Documents the new endpoint and extended weather fields. |
| `backend/docs/HISTORICAL_CUMULATIVE_CONDITIONS_*.md` | Audit, implementation report and code review deliverables. |

---

## 3. Endpoint and response sections

`GET /historical-conditions/{ground_id}?practice_horizon_hours=24`

- `ground_id`: registered ground id.
- `practice_horizon_hours`: optional integer 1–48, default 24. Controls the current-forecast dew screening and expected practice-period horizon.
- Missing ground returns `404 GROUND_NOT_FOUND`; invalid parameters return `422 VALIDATION_ERROR`.

Response `data` contains:

| Section | Contents |
|---|---|
| `ground`, `generated_at`, `windows`, `practice_horizon_hours` | Request context and `["24h", "3d", "7d", "14d", "30d"]`. |
| `historical_data` | Per-window coverage, missing intervals, sources, timestamps, freshness and separate sections for observed CPCB AQI, historical forecast snapshots and historical forecast weather. Includes time-alignment metadata. |
| `air_quality_trend` | Current observed CPCB AQI and sub-indices; 24h/7d observed AQI and sub-index trends; 24h/7d modelled forecast PM2.5/PM10 trends; recent rainfall, wind and cloud; wind transport direction; persistent pollution runs; sudden changes; direction (`improving`, `deteriorating`, `stable`, `mixed`, `insufficient_data`) and causal disclaimer. |
| `dew_and_ground_moisture` | Three separate outputs: `regional_atmospheric_dew_potential` (with current conditions, previous local night, recent rainfall and wind/cloud history), `ground_specific_dew_susceptibility` (with reported irrigation and ground characteristics) and `actual_ground_moisture` (measurement status only). |
| `heat_persistence` | Current conditions, previous-24h max/min/mean, 3d/7d temperature trends, consecutive hot days/nights, forecast conditions with hourly slots, expected practice-period summary, ground exposure/surface metadata, confidence, and `official_heat_index: null` with explanation. |
| `cricket_practice_impact` | Separate assessments for `batting`, `bowling`, `fielding`, `general_practice`, unique signals combined by maximum severity, experimental flags, confidence and non-medical/non-safety limitations. |
| `data_quality` | Explicit statements on observed-vs-forecast separation, CPCB scale, null preservation, deduplication, regional-vs-ground handling, heuristic labels, no official heat index, causation and overall confidence. |
| `provenance` | Observation sources/counts, raw and deduplicated snapshot counts, excluded after-target runs, current forecast metadata, ground metadata, ground measurement status and truncation flags. |
| `notes` | Summary limitations and mock-mode disclosure. |

---

## 4. Data-quality rules implemented

- **Historical observations vs historical forecasts:** observed CPCB records and forecast snapshots are returned in separate sections and never merged.
- **Forecast snapshots:** deduplicated to one value per target hour using the latest `forecast_run_at <= forecast_at`; runs issued after the target are excluded.
- **Time alignment:** half-open windows `[now - days, now)` on an hourly grid aligned to the stored slot minute/second offset (`:30` UTC supported for IST provider stamps).
- **Missing values:** remain `null`; missing hours are reported as intervals and never replaced with zero.
- **Partial rainfall:** sums available precipitation hours only and sets `complete=false` with a warning; unavailable when no precipitation values exist.
- **AQI separation:** observed CPCB AQI and sub-indices are kept separate from modelled forecast concentrations (µg/m³) and are never mixed with or converted to US AQI.
- **Dew separation:** regional atmospheric dew potential, ground-specific dew susceptibility and actual ground moisture remain separate. Humidity alone never implies grass wetness.
- **Regional fairness:** regional weather is provider-grid model output and is not adjusted per ground to create artificial differences.
- **Heat:** calculated temperatures are never labelled as an official heat index; `official_heat_index` is always `null`.
- **Experimental labels:** trends, heat persistence, dew screening and practice impact carry `experimental: true` and `validation_status: "experimental_heuristic"` where applicable.
- **Causation:** historical weather is context only and does not prove pollution cause.
- **Confidence:** section confidence reflects data availability, mock data, partial coverage and stale observed AQI.

### 4.1 Experimental heuristic thresholds

| Heuristic | Rule |
|---|---|
| Window trend | Compare earlier and recent halves; stable when below ±10% or below the absolute threshold. |
| Absolute stability thresholds | Temperature 1 °C; observed CPCB AQI / sub-index 5 points; modelled forecast PM2.5/PM10 2 µg/m³. |
| Hot day | Daily maximum ≥ 35 °C on a complete local day. |
| Hot night | Daily minimum ≥ 25 °C on a complete local day. |
| Complete local day | At least 18 hourly temperature values in the Asia/Kolkata calendar day; incomplete days break streaks and are never counted as hot. |
| Moderate forecast heat | Forecast maximum ≥ 30 °C. |
| High heat persistence | Forecast maximum ≥ 35 °C, or a current hot-day/hot-night streak of at least 2. |
| Persistent pollution | Consecutive observed CPCB AQI records ≥ 101 (Moderate or above). |
| Sudden change | Observed CPCB AQI: ≥ 20 points and ≥ 25%; modelled PM2.5: ≥ 10 µg/m³ and ≥ 50%. |
| Practice heat / wind / dew / rain signals | Maximum-severity combination of unique signals; wind ≥ 15 km/h moderate, ≥ 30 km/h high; 24h rainfall ≥ 2 mm moderate, ≥ 10 mm high; dew screening mapping `near_saturation → high`, `elevated → moderate`, `low → low`. |
| Practice impact levels | `low`, `moderate`, `elevated`, `indeterminate`; never a medical or safety guarantee. |

All thresholds are experimental screening rules, not official health or heat categories.

---

## 5. Tests and verification

Commands run from `backend/`:

```bash
python -m pytest -q \
  tests/test_historical_conditions.py \
  tests/test_historical_conditions_api.py \
  tests/test_data_validator.py \
  tests/test_microclimate.py \
  tests/test_open_meteo.py \
  tests/test_history_api.py \
  tests/test_history_repository.py \
  tests/test_dynamodb_repository.py
```

Result: **123 passed, 1 warning** (pytest-asyncio loop-scope deprecation warning only).

New tests: **23** total.

- `test_historical_conditions.py` (16 tests):
  - historical coverage distinguishes observations and forecasts across all five windows;
  - missing intervals and no zero-fill;
  - partial cumulative rainfall marking and dry-window unavailability;
  - stale records flagged without being discarded;
  - time alignment using slot offset and snapshot-run deduplication;
  - heat persistence previous-24h extremes, trends, hot-day/night streaks, incomplete-day behavior and expected practice period;
  - temperature trend warming detection;
  - incomplete day breaks streak;
  - dew and ground moisture combines current conditions, previous night, rainfall, wind/cloud, irrigation metadata and keeps three outputs separate;
  - identical regional evidence does not create artificial ground-to-ground differences;
  - air-quality observed-vs-modelled separation, trends, persistent runs, sudden changes, wind transport and mixed direction;
  - cricket practice impact separate experimental assessments, unique signals, confidence and stale observed AQI downgrade;
  - mock snapshots outside previous 24h downgrade heat confidence;
  - repeated pagination cursor flags truncation.
- `test_historical_conditions_api.py` (7 tests):
  - endpoint envelope and all sections;
  - 404/422 validation and OpenAPI parameters;
  - mock-seeded endpoint data;
  - forecast payload extended-field validation (missing and invalid values preserved as null with warnings);
  - forecast payload without extended fields remains valid;
  - weather payload extended fields validation;
  - forecast snapshot round-trip preserves precipitation and wind direction.

Compilation check: `python -m py_compile` passed for all changed Python modules (`COMPILE_OK`).

---

## 6. Scope and limitation notes

- No frontend pages were changed in this phase. The new API response is display-ready, but UI integration was not part of the requested backend implementation.
- No live AWS, DynamoDB or external weather/AQI services were called; verification used local in-memory repositories and mock providers.
- Heuristic assessments remain experimental until validated against ground observations.
- Actual ground moisture remains unavailable without a measured or reliably reported source.
- Historical weather is modelled forecast-snapshot history because observed weather variables are not stored.
- If stored snapshots use mixed slot-minute grids, coverage uses the dominant stored offset; this is noted as a residual limitation in the code review.

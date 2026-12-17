# Phase 6.1 — Historical Environmental Data Foundation + Forecast Horizon Alignment

**Project:** VAYORA (internally "Clear Air Window")  
**Date:** 2026-12-17  
**Scope:** read-only delivery of historical observation/forecast queries, dated forecast-run snapshots, a shared slot-aligned horizon helper, and a public history endpoint; no AWS deployment and no AWS resource change.  
**Before this phase:** 317 backend tests, 55 frontend tests, SAM validate/build pass (Phase 6.0 audit baseline).

---

## 1. Files changed

New/changed backend files:

| File | Reason |
| --- | --- |
| `backend/app/utils/datetime_utils.py` | Added `aligned_horizon_start` and `aligned_horizon_bounds` (shared slot-aligned horizon helper). |
| `backend/app/repositories/history.py` | Shared cursor encoding/decoding, sort-key helpers and range normalization used by both backends. |
| `backend/app/models/air_quality.py` | Added `ForecastSnapshotRecord` and `forecast_snapshot_records()`. |
| `backend/app/repositories/base.py` | Added `HistoryPage`, and abstract `put_forecast_series(..., snapshot_expires_at)`, `list_observations`, `list_forecast_snapshots`. |
| `backend/app/repositories/memory_repository.py` | Implemented the three new repository methods (thread-safe, no external I/O). |
| `backend/app/repositories/dynamodb_repository.py` | Implemented the three new methods with DynamoDB `Query` only; snapshot storage uses a separate partition key `snapshot#<ground_id>` plus composite sort key `<forecast_at>#<forecast_run_at>`. No `Scan` is used. |
| `backend/app/config.py` | Added `forecast_snapshot_retention_days` (default 30). |
| `backend/app/services/ingestion_service.py` | Passes `snapshot_expires_at` into `put_forecast_series` so dated snapshots are kept. |
| `backend/app/services/ranking_engine.py` | Uses `aligned_horizon_bounds` instead of raw `floor_hour(now)` for forecast selection. |
| `backend/app/services/intelligence_service.py` | Uses `aligned_horizon_bounds` for the air-quality view; added `get_air_quality_history` with full provenance/freshness response. |
| `backend/app/services/practice_window_engine.py` | Uses the shared `aligned_horizon_start` (same alignment as ranking and air quality). |
| `backend/app/api/routes.py` | Added public `GET /air-quality/{ground_id}/history`. |

---

## 2. Repository changes

**Interface (in `base.py` and `HistoryPage`):**
- `HistoryPage[T]` exposes `items`, `next_cursor`, `has_more`.
- `list_observations(ground_id, *, start=None, end=None, limit=100, cursor=None)` returns observed AQI records in chronological order.
- `list_forecast_snapshots(ground_id, *, start=None, end=None, forecast_run_at=None, limit=100, cursor=None)` returns dated forecast snapshots ordered by target time then run time.
- `put_forecast_series` gained an optional `snapshot_expires_at` kwarg so staggered TTLs are possible without touching current forecast TTL.

**Memory repository:**
- New dict `self._forecast_snapshots[ground_id][sort_key] = snapshot`.
- `put_forecast_series` preserves snapshots first, then replaces current forecast slots (thread-safe under one `RLock`).
- Identical runs are never duplicated and never overwrite existing snapshots.
- Empty series store no snapshots.
- Current forecast/list/latest-observed/count operations all remain unchanged.

**DynamoDB repository:**
- Uses `Query` only; a shared `_query_history_page` pager returns `Limit+1` pages with `ExclusiveStartKey` and `LastEvaluatedKey`.
- Snapshots live in the existing `clear-air-window-forecasts` table under partition key `snapshot#<ground_id>` and sort key `<forecast_at>#<forecast_run_at>`. No new table or GSI was created.
- `put_forecast_series` writes snapshot items with a conditional `attribute_not_exists` put so identical ingestion runs are idempotent and do not overwrite history; current forecast slots are then replaced.
- `list_observations` and `list_forecast_snapshots` accept start (inclusive), end (exclusive), optional forecast_run_at equality, limit and opaque cursor.
- Existing `get_forecast_series`, `get_latest_observed`, and all write methods are unchanged.

**Behavioral consistency between backends:**
- Both backends sort by `(forecast_at, forecast_run_at)` ascending; both use the same opaque cursor format (section cursors are `after_observed_at` or `after_snapshot_sort_key`).
- `start`/`end` bounds are interpreted the same way (start inclusive, end exclusive), and both reject invalid ranges with `ValueError`.

---

## 3. Historical API contract — example response

**Endpoint:** `GET /air-quality/{ground_id}/history` (public, unchanged envelope convention).

**Query parameters:** `start` (ISO-8601 with offset, inclusive), `end` (ISO-8601 with offset, exclusive), `limit` (1–200, default 50), `cursor` (opaque, optional).

**Example response** (abbreviated):

```json
{
  "data": {
    "ground": {
      "ground_id": "sample-ground-blr-1",
      "ground_name": "..."
    },
    "query": {
      "start": "2026-12-16T05:00:00Z",
      "end": "2026-12-16T06:00:00Z",
      "limit": 50,
      "start_inclusive": true,
      "end_exclusive": true
    },
    "observations": {
      "kind": "observed",
      "scale": "Indian CPCB AQI (0-500 scale)",
      "count": 2,
      "records": [
        {
          "ground_id": "sample-ground-blr-1",
          "observed_at": "2026-12-16T05:00:00Z",
          "fetched_at": "2026-12-16T05:00:00Z",
          "station_id": "STN-1",
          "station_name": "...",
          "city": "Bengaluru",
          "latitude": 12.9716,
          "longitude": 77.5946,
          "station_distance_km": 3.5,
          "cpcb_aqi": 120.0,
          "pollutant_subindices": {"PM2.5": 120.0, "PM10": 110.0},
          "source": "test_cpcb_observed",
          "source_type": "observed",
          "is_mock": false,
          "validation_status": "valid",
          "effective_status": "valid",
          "is_stale": false,
          "data_age_minutes": 0,
          "warnings": [],
          "units": {
            "cpcb_aqi": "CPCB AQI (Indian CPCB scale, 0-500)",
            "pollutant_subindices": "CPCB sub-index (0-500 scale)"
          },
          "kind": "observed"
        }
      ]
    },
    "forecast_snapshots": {
      "kind": "forecast_snapshot",
      "scale": "modelled pollutant concentrations (µg/m³)",
      "count": 3,
      "records": [
        {
          "ground_id": "sample-ground-blr-1",
          "forecast_at": "2026-12-16T06:00:00Z",
          "forecast_run_at": "2026-12-16T05:59:00Z",
          "fetched_at": "2026-12-16T05:59:00Z",
          "pm2_5": 22.0,
          "pm10": 41.0,
          "ozone": 50.0,
          "nitrogen_dioxide": 10.0,
          "source": "test_open_meteo_forecast",
          "source_type": "modelled_forecast",
          "is_mock": false,
          "timezone": "Asia/Kolkata",
          "latitude": 12.9716,
          "longitude": 77.5946,
          "hourly_units": {"pm2_5": "µg/m³", "pm10": "µg/m³", "ozone": "µg/m³", "nitrogen_dioxide": "µg/m³"},
          "model_metadata": {"timezone": "Asia/Kolkata", "timezone_abbreviation": "IST"},
          "validation_status": "valid",
          "effective_status": "valid",
          "is_stale": false,
          "data_age_minutes": 1,
          "warnings": [],
          "note": "Dated modelled forecast snapshot. Not an observed reading and not an actual outcome.",
          "kind": "forecast_snapshot"
        }
      ]
    },
    "pagination": {
      "limit": 50,
      "has_more": false,
      "next_cursor": null
    },
    "provenance": {
      "observations": {
        "sources": ["test_cpcb_observed"],
        "source_types": ["observed"],
        "contains_mock_data": false,
        "validation_statuses": ["valid"]
      },
      "forecast_snapshots": {
        "sources": ["test_open_meteo_forecast"],
        "source_types": ["modelled_forecast"],
        "contains_mock_data": false,
        "validation_statuses": ["valid"],
        "forecast_run_times": ["2026-12-16T05:59:00Z"]
      },
      "notes": [
        "Observed CPCB AQI and modelled forecast pollutant concentrations are kept separate.",
        "Forecast snapshots record what was forecast at a run time; they are not actual outcomes."
      ]
    },
    "freshness": {
      "generated_at": "2026-12-16T05:59:00Z",
      "scope": "returned_page",
      "observation_stale_after_minutes": 360,
      "forecast_stale_after_minutes": 360,
      "observations": {
        "stale_count": 0,
        "oldest_observed_at": "2026-12-16T05:00:00Z",
        "latest_observed_at": "2026-12-16T05:00:00Z"
      },
      "forecast_snapshots": {
        "stale_count": 0,
        "oldest_forecast_at": "2026-12-16T06:00:00Z",
        "latest_forecast_at": "2026-12-16T06:00:00Z",
        "latest_fetched_at": "2026-12-16T05:59:00Z",
        "latest_forecast_run_at": "2026-12-16T05:59:00Z"
      }
    },
    "notes": [
      "Historical observations use the Indian CPCB AQI scale and are never mixed with forecast pollutant concentrations.",
      "Forecast snapshots are dated modelled forecast runs. They are not observed readings and must not be read as actual outcomes.",
      "Missing pollutant values stay null and are never replaced with zero.",
      "Staleness is evaluated against the request time; historical records are expected to exceed current-data freshness limits."
    ]
  },
  "meta": {
    "request_id": "...",
    "data_mode": "mock",
    "generated_at": "..."
  }
}
```

**Behavioral rules enforced by the endpoint:**
- Unknown ground → `404 GROUND_NOT_FOUND`.
- Invalid timestamps → `400 INVALID_TIMESTAMP`.
- Invalid ranges (start not before end, including equal) → `400 INVALID_TIME_RANGE`.
- Invalid cursor → `400 INVALID_CURSOR`.
- Invalid limit (0, negative, >200) → `422 VALIDATION_ERROR` via FastAPI query validation.
- Missing environmental values stay `null`; observed records never expose a `pm2_5` key; forecast snapshots never expose `cpcb_aqi` or `pollutant_subindices`.
- Observations and forecast snapshots are returned in separate sections with different scales and separate provenance/freshness blocks.

---

## 4. Forecast snapshot design and retention behavior

**What is stored:** one `ForecastSnapshotRecord` per forecast hour per ingestion run, with:
- `ground_id`, `forecast_at`, `forecast_run_at` (defaults to `fetched_at`), `fetched_at`, `pm2_5`, `pm10`, `ozone`, `nitrogen_dioxide`, `validation_status`, `warnings`, `source`, `source_type`, `is_mock`, `timezone`, `latitude`, `longitude`, `hourly_units`, `model_metadata`, `series_warnings`, `series_validation_status`, `expires_at`.

**Where it is stored:** the existing forecasts table with a separate partition. No new DynamoDB table, GSI, or infrastructure change was added. TTL uses the existing `expires_at` attribute; that field is already enabled on the forecasts table. Snapshot retention is longer than current forecast TTL by default (30 days vs 7-day forecast TTL) so historical runs are available for later evaluation/backtesting.

**When it is written:** snapshots are written before current forecast slots are replaced during ingestion. This preserves date-stamped forecast runs without adding table scans or unbounded storage.

**Dedup:** identical ingestion runs (same `forecast_run_at` and `forecast_at`) are conditionally put with `attribute_not_exists` so they are inserted once. Subsequent runs with the same run timestamp do not overwrite historical snapshots and do not create duplicates.

**No silent overwrite:** historical snapshots are never silently replaced. Only current forecast slots are overwritten by `put_forecast_series`; snapshots survive.

**Rollback safety:** if a content check fails, the migration is an ordered set of additive Python/schema changes and a test-backend-only snapshot write. The deployable template is unchanged, so an approved Phase 5.3 deployment is not affected by this phase.

---

## 5. Horizon alignment changes

**Problem (ENV-5 / HIGH-2):** ranking and the air-quality view used UTC `floor_hour(now)` (`:00`), while practice-window alignment used the most common `(minute, second)` offset of the stored slots (which can be `:30` UTC for Asia/Kolkata local-hour forecast timestamps). This produced boundary-hour discrepancies across endpoints.

**Fix (shared helper in `datetime_utils.py`):**
- `aligned_horizon_start(reference, slot_times)` returns the latest slot boundary at or before `reference`. With no slot times it falls back to the UTC floor hour.
- `aligned_horizon_bounds(reference, slot_times, horizon_hours)` returns `[start, end)`.

**Where it is used:**
- `ranking_engine.py` uses `aligned_horizon_bounds(now, slot_times, horizon_hours)` instead of raw `floor_hour(now)`.
- `intelligence_service.get_air_quality` uses `aligned_horizon_bounds(current, slot_times, hours)` instead of raw `floor_hour(current)`.
- `practice_window_engine.py` uses the shared `aligned_horizon_start` instead of its local `_aligned_window_start`.

**What did not change in intended behavior:** non-overlapping practice windows, horizon limits, window selection, and missing/stale handling are unchanged. The new helper preserves the existing logic that windows anchor to the nearest slot boundary at or before the current time.

---

## 6. Tests added

New test files:
- `backend/tests/test_history_repository.py` — 3 tests covering observations and forecast snapshots on the memory backend: chronological ordering, start/end range filtering, pagination, cursor validation, invalidation of bad ranges, time filtering, filtering by `forecast_run_at`, pagination-following-cursor, snapshot persistence, duplicate-run handling, missing-value preservation, snapshot TTL absence for empty series, and explicit UTC cursor decode verification.
- `backend/tests/test_horizon_alignment.py` — 7 tests covering `:00` UTC slots, `:30` UTC slots, Asia/Kolkata local timestamps, day boundaries for both slot families, empty slot fallback to floor hour, ranking with `:30` slots including all 24 aligned slots, and stability of air-quality + practice-window + ranking alignment for the same `:30` series.
- `backend/tests/test_history_api.py` — 6 tests covering the happy-path response shape and field presence, separate observation/forecast sections, missing-value discipline (`cpcb_aqi` in observations, no `cpcb_aqi`/`pollutant_subindices` in snapshots, `pm2_5` absent from observations, `ozone` null not zero), combined pagination-following-cursor, start-inclusive/end-exclusive range filtering, IST-to-UTC timestamp acceptance, validation error paths, empty-ground and stale-record behavior, public access, and OpenAPI listing.

**Existing test updates:**
- `backend/tests/test_dynamodb_repository.py::test_forecast_round_trip_overwrites_by_key_and_removes_stale_slots` — updated to recognize the separate snapshot partition (`snapshot#g1`) and current forecast items (`g1`). Same assertions about current forecast round-trip behavior are preserved; snapshot counts are now expected.

**Test counts after changes:**

| Suite | Before | After | Signal |
| --- | --- | --- | --- |
| Backend tests (`cd backend && python -m pytest -q`) | 317 passed, 1 warning | **335 passed, 1 warning** | +18 tests, 0 failures |
| Backend compile (`cd backend && python -m compileall -q app scripts tests`) | PASS | PASS | exit 0 |
| Backend dependency consistency (`cd backend && python -m pip check`) | PASS | PASS | no broken requirements |
| Frontend tests (`cd frontend && npm run test:run`) | 10 files, 55 passed | 10 files, 55 passed | unchanged |
| Frontend lint (`cd frontend && npm run lint`) | 0 warnings/errors, 45 files | 0 warnings/errors, 45 files | unchanged |
| Frontend build (`cd frontend && npm run build`) | 2861 modules | 2861 modules | PASS |
| SAM validate (`sam validate --lint --region ap-south-1`) | PASS | PASS | valid SAM template |
| SAM build (`sam build`) | Build Succeeded | Build Succeeded | `ApiFunction`, `IngestFunction` |
| Live AWS (deployment/cognito/SNS/CloudWatch/budget/Amplify) | NOT TESTED / BLOCKED | NOT TESTED / BLOCKED | no deployment, no live AWS call, no credential use |

---

## 7. Actual test results

- `cd backend && python -m compileall -q app scripts tests` → exit 0.
- `cd backend && python -m pytest -q` → **335 passed**, 1 warning (third-party Dash `PytestRemovedIn10Warning`; stderr also emits the `pytest_asyncio` loop-scope deprecation). No failures.
- `cd backend && python -m pip check` → No broken requirements found.
- `cd frontend && npm run test:run` → **10 files, 55 passed**.
- `cd frontend && npm run lint` → 0 warnings, 0 errors on 45 files.
- `cd frontend && npm run build` → PASS, 2861 modules transformed.
- `cd backend/infrastructure && sam validate --lint --region ap-south-1` → PASS.
- `cd backend/infrastructure && sam build` → Build Succeeded.

Checks were run locally only. No AWS resources were created or modified and no live AWS calls were made.

---

## 8. Backward compatibility verification

- **API response shapes preserved:** existing endpoints (`/health`, `/grounds`, `/grounds/{ground_id}`, `/grounds/compare`, `/air-quality/{ground_id}`, `/practice-windows/{ground_id}`, `/recommendations`, `/notifications/subscribe`, `/notifications/subscribe/{ground_id}`) unchanged. New endpoint is additive.
- **Envelope convention preserved:** history uses the same `data`/`meta` convention.
- **Repository behavior preserved:** `put_forecast_series`, `get_forecast_series`, `get_latest_observed`, `put_observed`, ground, recommendation and subscription methods all unchanged in signature or behavior. `HistoryPage` and the new methods are additive.
- **Snapshot storage is backward compatible:** snapshots use a separate partition key in the existing forecasts table. Existing items with partition key `g1` and sort key `forecast_at` are not affected by snapshot reads.
- **Horizon behavior preserved for `:00` slots and empty series:** the shared helper falls back to UTC floor hour when there are no slot times and reproduces the existing `:00` alignment for hour-aligned slots; `:30` slots now align consistently across ranking, air quality and practice windows.
- **Ingestion response shape:** unchanged. Only snapshot retention is now configured via a new setting; current forecast TTL and ingestion summary structure are unchanged.

---

## 9. Remaining limitations

These are documented as limitations, not fixed in this phase.

**Local-only:**
- Live AWS verification remains NOT TESTED / BLOCKED: Cognito token claims/authorizer, API Gateway CORS, DynamoDB table creation/PITR/deletion protection, SNS confirmation/delivery, CloudWatch alarms, budget and Amplify hosting were not tested with live AWS resources.

**API/Design:**
- Forecast snapshots in this implementation are stored per forecast hour under the existing forecasts table with a separate partition. That avoids new tables and scans, but a future Phase 6.2+ could prefer a dedicated snapshot table with dedicated indexes if snapshot volumes or query patterns grow.
- Memory snapshot storage does not enforce TTL; it is a development retains memory store, bounded by the container's lifetime. DynamoDB TTL is the production retention mechanism.
- The history endpoint is intentionally read-only. No write, upsert, or delete of historical snapshots is exposed through this API.
- The response does not invent confidence percentages for historical forecasts; it only reports `effective_status`, `is_stale`, `data_age_minutes`, `source`, `source_type`, `is_mock`, `fetched_at`, `forecast_at`, `forecast_run_at`, `validation_status`, `warnings`, `units`, `model_metadata` and `note`.
- The freshness block is scoped to the returned page (`scope: "returned_page"`), which is intentional because behavior and staleness are relative to the request time.
- Staleness thresholds (360 minutes default) are still applied to historical records at request time, so old snapshots are expected to surface as stale.

**Out of Phase 6.1 scope (left for later phases):**
- Frontend historical charts, pollutant breakdown and provenance display.
- Smart Session Replanner, Academy Alert Network, admin UI, sign-out UI, token refresh.
- ML model evaluation/backtesting (this phase adds the data foundation only).

---

## 10. Confirmation that no AWS resources were created or modified

- No deployment was run (`sam deploy` was not run).
- No `sam sync` or `sam local invoke` against AWS credentials was run.
- No AWS SDK calls were made to live AWS. All DynamoDB tests use `moto` mock AWS resources; Motos does not contact real AWS.
- The SAM template was reused (not modified) for the SAM validate and SAM build checks. The template itself was not changed in this phase.
- The Phase 5.3 infrastructure (conditional tables, alarms, ops topic, budget, narrowed secret ARN, Cognito outputs) is untouched.
- No credentials were requested or supplied, and no AWS profiles were modified.
- The backend runs all new history code against the local in-memory repository and the `moto` DynamoDB repository in tests; live AWS verification is out of scope for this phase.

---

## Exact next implementation task

This phase is complete. The recommended next step when approved is Phase 6.2 (cricket planning workflows and Smart Session Replanner), or Phase 6.3 if the user wants frontend UX before backend replanning features. Do not begin Phase 6.2/6.3 until explicitly asked.

---

## Audit-only rules preserved

This phase did not modify Phase 5.3 functionality or Safe defaults. It did not assume any feature worked without checking code and tests. It distinguished implemented, partially implemented, missing and unverified behavior in the new code (for example, historical snapshots are implemented; live AWS behavior remains unverified). It never mixed CPCB Indian AQI and US AQI or forecast pollutant concentrations. Missing values are never treated as zero. Timestamps remain UTC-aware. All new behavior has tests.

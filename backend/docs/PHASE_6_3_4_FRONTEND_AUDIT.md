# Phase 6.3.4 — Historical Environmental Intelligence Frontend Audit

**Project:** VAYORA (Clear Air Window)  
**Date:** 2026-12-17  
**Scope:** Read-only audit of the React frontend and the existing backend `GET /historical-conditions/{ground_id}` response before frontend implementation.  
**Out of scope / unchanged:** backend scoring, ranking weights, recommendation engine, AWS/CloudFormation/SAM infrastructure, Cognito authentication, DynamoDB schema, dependencies, deployment, staging, commits, Phase 6.4.

**Baseline verified before changes:**
- Frontend: `npm run test:run` → **21 test files / 153 tests passed**.
- Backend historical conditions endpoint already exists with tests in `backend/tests/test_historical_conditions.py` and `backend/tests/test_historical_conditions_api.py`.
- Known pre-existing uncollectable backend test `backend/tests/test_dynamodb_history_filter_pagination.py` remains untouched.

---

## 1. Frontend architecture

| Area | Finding |
|---|---|
| Stack | React 19, TypeScript, Vite, React Router, Tailwind CSS tokens, Recharts (`recharts` already a dependency). |
| API client | Single `frontend/src/api/client.ts` with `apiRequest<T>`, `ApiClientError`, request id, timeout, optional `requireAuth`, in-memory bearer token getter and 401 unauthorized handler. No second client is needed. |
| API functions | `frontend/src/api/index.ts` wraps existing endpoints with encoded ids and typed `ApiSuccess<T>` responses. |
| Types | `frontend/src/types/index.ts` contains shared response types, including existing microclimate types. No historical-conditions response type existed. |
| Routing | `frontend/src/routes/index.tsx` protects app pages through `ProtectedRoute`; ground details route is `/grounds/:groundId`; practice windows route is `/practice-windows?ground=...`. |
| Auth | Tokens stay in memory; HTTP 401 invokes the auth handler. Historical conditions should follow the same public API convention as `/air-quality` and `/microclimate` (no `requireAuth` flag) without changing authentication. |

### 1.1 Pages inspected

| Page | Current behavior relevant to this phase |
|---|---|
| `GroundDetailPage.tsx` | Fetches ground first (critical), then isolates air quality, practice windows, grounds list and comparison with `Promise.allSettled`/guarded compare. Uses `useAsync` keyed by `[id]`. Shows explicit alerts for each failed auxiliary section. Has no historical conditions section. |
| `GroundsPage.tsx` | Lists grounds with search/filter/sort/location discovery, observes/forecast summaries and compare scores. No historical section; not the primary detail destination. |
| `AirQualityPage.tsx` | Ground selector; observed CPCB AQI and modelled forecast shown separately; stale forecast warning; Recharts hourly forecast line chart with IST labels, `connectNulls={false}`, `role="img"` aria label; loading, error, retry and empty states; hides previous ground data while switching using `ground_id` matching. |
| `PracticeWindowsPage.tsx` | Ground selector/search, horizon/window/limit controls, `useAsync`, suitability timeline, best/alternative windows, confidence, loading/error/retry/empty states; hides stale ground data using `ground_id` matching. No historical context. |
| `DashboardPage.tsx` | Actionable KPI cards, best window, timeline, Ground ranking Recharts bar chart, freshness/system status and partial failure alerts. Not the main historical detail surface. |

### 1.2 Loading, error, empty and partial-data patterns found

- `useAsync` provides `{ data, loading, error, reload }` with an `active` cleanup guard.
- `GroundDetailPage` isolates auxiliary request failures so the ground overview stays visible.
- `AirQualityPage` and `PracticeWindowsPage` hide old ground data during a ground change by checking the returned ground id and showing loading/error states.
- Shared UI components available: `Card`/`CardHeader`, `Badge`, `Alert`, `Button`, `EmptyState`, `LoadingState`, `Select`, `Input`.
- Existing tests use Vitest + Testing Library + user-event + jsdom.

### 1.3 Charts and visualisation components found

- Recharts is already installed and used in `AirQualityPage` (`LineChart`) and `DashboardPage` (`BarChart`).
- Existing patterns: `ResponsiveContainer`, `CartesianGrid`, `XAxis`, `YAxis`, `Tooltip`, `Legend`, IST labels, `role="img"` with descriptive `aria-label`, and screen-reader-only value lists for chart data.
- No shared chart component exists; historical charts should reuse the same Recharts dependency and follow the existing responsive/accessibility patterns.
- No new chart dependency is needed.

### 1.4 Existing historical data in frontend

- **None displayed.** `fetchMicroclimate` and microclimate types exist in the API/types files but no page consumes them.
- No `fetchHistoricalConditions` API function or historical response types exist.
- No historical section exists on `GroundDetailPage`.
- No historical context exists on `PracticeWindowsPage`.

---

## 2. Actual backend response audit

Endpoint audited: `GET /historical-conditions/{ground_id}?practice_horizon_hours=24`.

- `practice_horizon_hours` accepts 1–48, default 24.
- Success envelope uses the existing `{ data, meta }` response envelope.
- Missing ground returns `404 GROUND_NOT_FOUND`; invalid ground id or parameter returns `422 VALIDATION_ERROR`.
- Verified against `HistoricalConditionsService`, backend tests, and a local mock-mode request to `sample-ground-blr-1`.

### 2.1 Response sections and usable fields

| Section | Actual fields relevant to frontend |
|---|---|
| Root | `ground`, `generated_at`, `windows` (`24h`, `3d`, `7d`, `14d`, `30d`), `practice_horizon_hours`, `historical_data`, `air_quality_trend`, `dew_and_ground_moisture`, `heat_persistence`, `cricket_practice_impact`, `data_quality`, `provenance`, `notes`. |
| `historical_data` | `windows[label]`: `start`, `end`, `expected_hours`, `observations` (`record_count`, `expected_hours`, `covered_hours`, `coverage_ratio`, `missing_intervals`, `oldest_observed_at`, `latest_observed_at`, `latest_fetched_at`, `data_age_minutes`, `effective_status`, `is_stale`, `sources`, `source_types`, `contains_mock_data`, `validation_statuses`, `warnings`, `note`), `forecast_snapshots` (same coverage pattern plus `raw_snapshot_count`, `deduped_target_hour_count`, `excluded_runs_after_target`, `pollutant_coverage`, `latest_forecast_run_at`, `latest_fetched_at`), `historical_forecast_weather` (`variables` per weather field with present/missing/coverage/unit, `missing_intervals`, `source`, `is_stale`, `warnings`, `observed_weather_available: false`). `time_alignment` has `reference_time`, `slot_minute`, `slot_second`, `slot_offset_source`, `window_definition`. |
| `air_quality_trend.current_observations` | `available`, `observed_at`, `fetched_at`, station fields, `cpcb_aqi`, `pm2_5_subindex`, `pm10_subindex`, `no2_subindex`, `pollutant_subindices`, `scale`, `source`, `source_type`, `is_mock`, `effective_status`, `is_stale`, `data_age_minutes`, `warnings`, `note`. |
| `air_quality_trend.trends` | `24h` and `7d`, each: `expected_hours`, `observed_record_count`, `observed_cpcb_aqi`, `observed_pm2_5_subindex`, `observed_pm10_subindex`, `modelled_forecast_pm2_5`, `modelled_forecast_pm10`, `recent_rainfall`, `recent_wind_and_cloud`. Each trend has `available`, `direction` (`improving`/`deteriorating`/`stable`/`insufficient_data`), `sample_count`, `earlier_mean`, `recent_mean`, `change`, `percent_change`, `first_value`, `last_value`, `first_at`, `last_at`, `label`, `scale`, `experimental`, `note`. |
| `air_quality_trend` other | `direction` (can be `mixed`), `direction_basis`, `direction_note`, `persistent_pollution_patterns` (`available`, `threshold_cpcb_aqi`, `runs`, `longest_run_count`), `sudden_changes` (`observed_cpcb_aqi_7d`, `modelled_forecast_pm2_5_7d` with events), `wind_transport`, `causation_note`, `contains_mock_data`, `experimental`, `validation_status`, `notes`. |
| `dew_and_ground_moisture` | `regional_atmospheric_dew_potential` (existing microclimate fields plus `historical_context` with `current_conditions`, `previous_night`, `recent_rainfall`, `recent_wind_and_cloud`), `ground_specific_dew_susceptibility` (existing fields plus `reported_irrigation`, `ground_characteristics`), `actual_ground_moisture` (existing fields plus `reported_irrigation_is_not_a_measurement`), `ground_characteristics`, `confidence` for each of the three outputs and `historical_context`, `contains_mock_data`, `experimental`, `validation_status`, `notes`. |
| `historical_context.current_conditions` | Weather slot: `available`, `forecast_at`, `temperature_2m`, `relative_humidity_2m`, `dew_point_2m`, `dew_point_depression_c`, `wind_speed_10m`, `wind_direction_10m`, `cloud_cover`, `precipitation`, validation metadata, source, fetched_at, note. |
| `historical_context.previous_night` | `available`, `start`, `end`, `definition`, `expected_hours`, `covered_hours`, `missing_hours`, `coverage_ratio`, `min_temperature_c`, `max_temperature_c`, `mean_temperature_c`, `mean_relative_humidity_2m`, `max_relative_humidity_2m`, `min_dew_point_depression_c`, `sources`, `is_mock`, `warnings`, `note`. |
| `historical_context.recent_rainfall` | Keys `24h`, `3d`, `7d`; each: `available`, `accumulation_mm`, `available_hours`, `expected_hours`, `missing_hours`, `complete`, `coverage_ratio`, `sources`, `is_mock`, `warnings`, `note`. |
| `historical_context.recent_wind_and_cloud` | Keys `24h`, `7d`; each: `available`, `expected_hours`, `wind_speed_available_hours`, `wind_speed_mean_kmh`, `wind_speed_max_kmh`, `cloud_cover_available_hours`, `cloud_cover_mean_percent`, `cloud_cover_max_percent`, `wind_direction`, `sources`, `is_mock`, `warnings`, `note`. |
| `wind_direction` | `available`, `sample_count`, `dominant_direction_deg`, `dominant_direction_cardinal`, `transport_toward_deg`, `transport_toward_cardinal`, `direction_consistency`, `note`. Missing direction is reported with `available: false` and null values. |
| `heat_persistence` | `current_conditions`, `previous_24h`, `temperature_trends` (`3d`, `7d`), `consecutive_hot_days_and_nights` (`hot_days`, `hot_nights` with `threshold_c`, `complete_days_evaluated`, `incomplete_days`, `hot_count`, `current_streak`, `longest_streak`, `days`), `forecast_conditions` (hourly list plus summary and daily extremes), `expected_practice_period`, `heat_persistence_level`, `heat_persistence_basis`, `thresholds`, `official_heat_index` (always null), `heat_index_note`, `ground_exposure_and_surface`, `confidence`, `contains_mock_data`, `experimental`, `validation_status`, `notes`. |
| `expected_practice_period` | `horizon_hours`, `start`, `end`, `available`, `hours_expected`, `hours_with_weather`, `hours_with_temperature`, temperature min/max/mean, RH mean/max, wind mean/max, cloud mean, `precipitation_total_mm`, `precipitation_available_hours`, `precipitation_complete`, `hot_hours_count`, `warm_night_hours_count`, forecast hot days/nights, `heat_persistence_level`, `heat_persistence_basis`, `experimental`, `note`. |
| `heat_persistence.forecast_conditions.hourly` | Hourly weather slots with `forecast_at`, temperature, RH, dew point, depression, wind speed/direction, cloud cover, precipitation and validation/source metadata. |
| `cricket_practice_impact` | Separate `batting`, `bowling`, `fielding`, `general_practice`, each with `impact_level`, `experimental`, `heuristic`, `validation_status`, `not_medical_or_safety_guarantee`, `factors`, `explanation`, `limitations`, `confidence`; plus `signals` and notes. |
| `data_quality` | Explicit statements on observed/forecast separation, CPCB scale, missing values, deduplication, regional/ground handling, heuristic labels, official heat index, causation and overall `confidence`. |
| `provenance` | `observations`, `forecast_snapshots`, `current_forecast`, `ground_metadata`, `ground_measurements`, `truncation`. |

### 2.2 Important data facts found in audit

1. **No observed weather history is stored.** Historical weather is modelled forecast-snapshot history. Observed data is CPCB AQI only. UI must label historical weather as modelled forecast history, not observed weather.
2. **No hourly historical time series is returned.** The response provides window aggregates/trend summaries and the current/upcoming forecast hourly list. Historical charts must use supported aggregate summaries; hourly forecast charts must be clearly labelled as forecast.
3. **No observed rainfall total is returned.** Rainfall is modelled forecast-history precipitation. 24h, 3d and 7d totals overlap and must not be added together or presented as independent observed totals.
4. **No wind gust field is returned.** `wind_speed_max_kmh` is the maximum stored hourly wind speed, not a gust measurement.
5. **No official heat index or WBGT is returned.** `official_heat_index` is null. Heuristic heat persistence must be labelled calculated/experimental, not measured heat stress.
6. **No actual ground moisture measurement is returned.** The response reports measurement status and separates regional dew potential from ground susceptibility. UI must not imply the ground is wet.
7. **Observed CPCB AQI and modelled forecast concentrations are separate scales.** UI must never combine them on one chart or display unavailable pollutants as zero.
8. **Missing wind direction has null values and `available: false`.** It must display as unavailable, never as `0°`.
9. **Mock and stale flags are present per section.** UI must display them clearly.

---

## 3. Gaps and implementation plan

| Gap | Planned action |
|---|---|
| No historical response types | Add typed interfaces in `frontend/src/types/index.ts` covering the audited sections and nested fields. |
| No historical API function | Add `fetchHistoricalConditions(groundId, practiceHorizonHours = 24)` in `frontend/src/api/index.ts` using the existing `apiRequest`. Encode id and query parameter safely. |
| No stale-response protection for historical data | Add a dedicated hook with request cancellation/active guard and ground-id match, so old ground data never displays after ground selection changes. |
| Historical section missing on ground details | Add a dedicated `HistoricalConditionsSection` on `GroundDetailPage`, showing Air Quality History, Rainfall History, Wind/Cloud Conditions, Heat Persistence, Previous-Night Conditions, provenance/coverage and confidence. |
| Practice windows lack historical context | Add a compact `HistoricalPracticeContext` card on `PracticeWindowsPage` using historical indicators as explanatory context only. Do not alter scores, ranking, weights or confidence. |
| No historical charts | Add Recharts charts using existing dependency: observed AQI trend summary bars, rainfall history bars, upcoming forecast temperature/dew-point line chart. Label observed vs modelled, show partial/missing states, use `connectNulls={false}` and accessible labels. |
| Provenance labels | Add a small reusable provenance badge/label component with clear labels: Observed data, Modelled forecast, Calculated indicator, Experimental estimate, Unavailable, Insufficient historical coverage. |
| Error state mapping | Map 401/403/404/429/server errors to clear messages using `ApiClientError` status/code; keep existing client error semantics. |
| Long explanations | Use expandable `<details>` sections for technical notes, warnings and limitations; keep primary cards concise. |

### 3.1 Integration boundaries

- Ground details is the primary historical surface; Practice Windows displays contextual indicators only.
- Existing scoring, ranking, weights, recommendation engine and confidence calculations are not changed.
- No backend API contract changes are needed based on this audit.
- Historical indicators never automatically reject a practice window.
- No fake environmental values or fallback zeroes are introduced.

---

## 4. Reusable components identified

- `Card`, `CardHeader`, `Badge`, `Alert`, `Button`, `EmptyState`, `LoadingState`, `Select`, `Input`.
- `formatNumber`, `formatDate`, `formatIst`, `formatWindow`, `toIstParts`, `confidenceTone`, `confidenceLabel`.
- `useAsync` pattern and existing stale-ground checks.
- Recharts patterns from `AirQualityPage` and `DashboardPage`.
- Existing `RegionalDewPotential`, `GroundDewSusceptibility`, `GroundMoisture`, `GroundCharacteristics` types can be extended for historical dew output.

---

**Audit conclusion:** The existing frontend has the API client, design system, chart dependency, error/empty/loading patterns and page structure needed for this phase. Implementation can proceed without a second API client, new dependencies, backend contract changes, or scoring changes.

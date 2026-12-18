# Clear Air Window API

Base URL (local mock mode): `http://127.0.0.1:8000`

Interactive docs: `/docs` (Swagger UI), `/redoc`, and the raw schema at
`/openapi.json`. These are enabled by default in local/test stages and disabled
by default in deployed stages (`ENABLE_API_DOCS`).

## Response envelope

Every API response is JSON.

Success:

```json
{
  "data": {},
  "meta": {
    "request_id": "b0b4a1c2d3e4f5a6",
    "data_mode": "mock",
    "generated_at": "2026-12-16T06:00:00Z"
  }
}
```

Some endpoints also include a top-level `message` (for example `POST /grounds`).

Error:

```json
{
  "error": {
    "code": "GROUND_NOT_FOUND",
    "message": "Ground 'missing-id' was not found.",
    "details": {"ground_id": "missing-id"}
  },
  "meta": {
    "request_id": "b0b4a1c2d3e4f5a6",
    "data_mode": "mock",
    "generated_at": "2026-12-16T06:00:00Z"
  }
}
```

- `meta.data_mode` is `"mock"` when `MOCK_MODE=true` and `"live"` otherwise.
- Send an `X-Request-ID` header to set the request id. The response echoes it in
  the header and in `meta.request_id`.
- Common error codes: `VALIDATION_ERROR` (422), `BAD_REQUEST` (400),
  `GROUND_ALREADY_EXISTS` (409), `GROUND_NOT_FOUND` (404),
  `NO_GROUNDS_FOUND` (404), `INVALID_GROUND_IDS`, `TOO_MANY_GROUNDS`,
  `INVALID_HORIZON`, `INVALID_WINDOW`, `INVALID_CITY`, `INVALID_COORDINATES`,
  `INVALID_RADIUS` (400), `INTERNAL_ERROR` (500).

All ground times are returned in UTC (ISO-8601 with `Z`). The API applies the
`Asia/Kolkata` timezone when it parses provider data.

## Authentication

- **Auth-enabled deployment:** when Cognito is configured (always required in
  deployed stages), protected endpoints require `Authorization: Bearer <access_token>`.
  Missing/invalid tokens return `401 UNAUTHENTICATED`; an unavailable auth provider
  returns `503 AUTH_PROVIDER_UNAVAILABLE`; a deployed app without auth configuration
  fails closed with `503 AUTH_NOT_CONFIGURED`.
- **Local auth-disabled development:** when `DEPLOYMENT_TARGET=local`, `APP_ENV` is
  local/dev/test, and Cognito is not configured, owner-scoped endpoints fall back to
  the local owner identity. The frontend development build mirrors this by sending
  owner-scoped requests without a bearer token only when Cognito is not configured;
  production frontend builds always require a token.
- Ownership comes only from the verified token `sub` (or the local owner fallback).
  Request bodies reject client-supplied `owner_sub` with `422 VALIDATION_ERROR`.

## Endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | Service status, data mode, configured providers |
| GET | `/grounds` | List grounds, optional `city` filter |
| POST | `/grounds` | Register a ground |
| GET | `/grounds/compare?ground_ids=a,b` | Compare 2–10 grounds by Ground Intelligence Score |
| GET | `/grounds/{ground_id}` | Get one ground |
| GET | `/places/nearby?latitude=&longitude=&radius_km=50` | Discover mapped OpenStreetMap cricket facilities by actual coordinates (max 50 km) |
| GET | `/places/environment?latitude=&longitude=` | Environmental intelligence for an external facility coordinate |
| POST | `/places/reports` | Report an incorrect classification or missing ground |
| GET | `/air-quality/{ground_id}?hours=48` | Observed AQI section + hourly forecast section |
| GET | `/historical-conditions/{ground_id}?practice_horizon_hours=24` | Historical weather, cumulative air quality, dew and heat intelligence |
| GET | `/practice-windows/{ground_id}` | Ranked hours and contiguous practice windows |
| GET | `/recommendations?city=Bengaluru` | City ranking with best windows |
| POST | `/notifications/subscribe` | Save notification preferences for a ground |
| DELETE | `/notifications/subscribe/{ground_id}` | Unsubscribe an owned notification preference |
| GET | `/practice-sessions/recommendations?ground_id=&duration_hours=` | Duration-aware practice-window recommendations (public; no private session data) |
| POST | `/practice-sessions` | Create an owned practice session; returns evaluation and recommendations |
| GET | `/practice-sessions` | List the authenticated owner's practice sessions |
| GET | `/practice-sessions/{session_id}` | Get one owned practice session |
| POST | `/practice-sessions/{session_id}/replan` | Evaluate replan alternatives without changing the session |
| POST | `/practice-sessions/{session_id}/replan/confirm` | Confirm a replacement with optimistic version check |
| GET | `/practice-sessions/{session_id}/replan-history` | Focused original/current plan and immutable replan decisions |

### GET /health

Returns `status`, `service`, `version`, `environment`, `data_mode`, `mock_mode`,
`storage_backend`, `forecast_provider`, `observed_provider`,
`observed_provider_configured`, `capabilities`, `time_utc` and `disclaimer`.

`observed_provider_configured` is `false` in live mode when CPCB is disabled or
no API key is set. In mock mode both providers report `mock_synthetic`.

### GET /grounds

Query parameter: `city` (optional, case-insensitive, spaces are normalized).

Response `data`: `{ "count": N, "city": "Bengaluru" | null, "grounds": [Ground, ...] }`.

### POST /grounds

Request body (`docs/samples/ground-create-request.json`):

| Field | Type | Required | Rules |
| --- | --- | --- | --- |
| `ground_id` | string | No | Lowercase letters, digits, `-`, `_`; 2–64 chars. Generated as `gnd-<10 hex>` when omitted |
| `ground_name` | string | Yes | 1–120 chars |
| `city` | string | Yes | 1–80 chars, stored normalized in title case |
| `latitude` | number | Yes | −90 to 90 |
| `longitude` | number | Yes | −180 to 180 |
| `address` | string | Yes | 1–300 chars |
| `nearest_monitoring_station_id` | string or null | No | Exact CPCB station name. When null, the CPCB provider matches by city |

Returns `201` with the stored ground. A duplicate `ground_id` returns `409`
`GROUND_ALREADY_EXISTS`. See `docs/samples/ground-create-response.json`.

### GET /grounds/{ground_id}

Returns one ground, or `404` `GROUND_NOT_FOUND`. Only registered VAYORA grounds
are returned here; discovered external facilities never appear in this endpoint.

### External facility discovery (Phase 6.3.6 — OpenStreetMap Overpass)

Discovery is separate from registration. External results are provider
observations with their own `place_id` namespace, never registered grounds. They
are not valid inputs to `/air-quality/{ground_id}`, `/grounds/compare`,
`/practice-windows/{ground_id}`, or other registered-ground endpoints. No
synthetic, local, or hardcoded fallback grounds are ever substituted when a
provider is unavailable.

#### GET /places/nearby?latitude=17.385&longitude=78.4867&radius_km=50

| Name | Required | Rules |
| --- | --- | --- |
| `latitude` | Yes | Finite value −90 to 90 (device/user coordinate) |
| `longitude` | Yes | Finite value −180 to 180 (device/user coordinate) |
| `radius_km` | No | One of `5`, `10`, `25`, `50` (default `50`; maximum `50`, invalid values rejected) |
| `query` | No | Optional name text filter, max 120 chars |

Response `data`:

- `latitude`, `longitude`, `radius_km`, `count`
- `provider`: `name`, `status`, `reason`, `attribution`, `warnings`. Status is
  `available`, `partial`, `no_results`, `unavailable`, or `not_configured`.
- `search_terms`: provider terms actually requested (the bounded OpenStreetMap
  Overpass query for the selected radius).
- `places`: each has `place_id`, `provider`, `source_id`, `name`, coordinates,
  `address`, `city`, `district`, `classification`, `kind`,
  `classification_reasons`, `types`, `source_url`, `attribution`,
  `distance_km`, `is_registered`, `matched_ground_id`, `registration_status`,
  `verification_note`, `environmental_intelligence`, `also_reported_by`, and
  `limitations`.
- `coverage_note`, `notes`.

Classification values:

- `confirmed_cricket`: provider data explicitly says cricket ground/stadium/
  academy/practice nets/training facility.
- `likely_cricket`: provider data contains cricket but not a verified type.
- `general_sports`: generic sports complex/field/club/stadium with no cricket
  evidence; never presented as a confirmed cricket ground.
- `unverified`: no cricket or sports facility signal.

Registration states:

- `discovered_externally`: external result with no registered-ground match.
- `ground_details_verified`: provider supplied name, coordinates, address and
  stable id. This is **provider detail completeness**, not VAYORA field verification.
- `registered_in_vayora`: matched to an existing registered ground by validated
  coordinate proximity and name similarity; `matched_ground_id` identifies it.

`environmental_intelligence.status` is `not_checked` in the list response. Use
`/places/environment` with the place's own coordinates to retrieve real data.
Zero results never mean "there are no cricket grounds nearby": the response
always carries `coverage_note`, and provider failures are reported explicitly.

Invalid coordinates return `400 INVALID_COORDINATES`; an unsupported radius
returns `400 INVALID_RADIUS`.

#### GET /places/environment?latitude=17.385&longitude=78.4867&name=Ground

Fetches modelled forecast and nearest official observed station using **only the
supplied coordinate** and a transient, unregistered ground object. No reading is
copied from another registered ground.

Response `data`:

- `latitude`, `longitude`, `status` (`available`/`unavailable`), `reason`, `note`
- `station`: `station_id`, `station_name`, `distance_km`, `city` (from published
  CPCB station coordinates), or null.
- `observed`: `available`, `record` (CPCB AQI, sub-indices, source, timestamp),
  `warnings`, `note`. Observed AQI stays on the Indian CPCB 0–500 scale.
- `forecast`: `available`, `slot_count`, `is_mock`, `source`, `fetched_at`,
  `warnings`. Forecast values are provider-grid model output, not ground
  measurements.
- `limitations`.

Missing providers return explicit unavailable sections, never zeros or copied
values.

#### POST /places/reports

Body (`extra="forbid"`):

| Field | Type | Required | Rules |
| --- | --- | --- | --- |
| `provider` | string | Yes | 1–64 chars |
| `place_id` | string | Yes | 1–256 chars |
| `report_type` | `incorrect_classification` \| `missing_ground` \| `other` | Yes | — |
| `details` | string | No | Max 5000 chars |

Returns `accepted`, `report_type`, `note`, and `stored`. Reports are recorded in
the serving process and structured logs; they do not mutate the registered-ground
registry.

### GET /grounds/compare?ground_ids=id1,id2

- `ground_ids` is required: comma-separated, at least 2 unique ids, at most
  `MAX_COMPARE_GROUNDS` (default 10).
- Response `data` (`docs/samples/compare-response.json`):
  - `generated_at`, `forecast_only` (`true` when no compared ground used observed data)
  - `weights_configured`: the configured comparison weights
  - `grounds`: one `GroundScore` per ground, sorted by score, then by ranking rules
  - `ranking`: ground ids in rank order
  - `notes`

Each `GroundScore` contains `score` (0–100 or null), `rank` (null when no data),
`available`, `forecast_only`, `observed_aqi` and `observed_scale`
(`"Indian CPCB AQI (0-500 scale)"` when present), `forecast_score`,
`station_distance_km`, `weights_used` (after
re-normalization), `component_scores`, `data_freshness`, `explanation`,
`limitations`, `source_information` and `confidence`.

`confidence` is separate from `score`. It has `confidence_level`
(`high`|`medium`|`low`|`very_low`|`unknown`), `confidence_score`, `data_source`,
`sources`, `last_updated`, `station_distance_km`, `limitations` and `factors`.

Scoring notes:

- Comparison weights: observed 0.40, forecast 0.30, freshness 0.15, station
  proximity 0.15. These are product-design weights, not health standards.
- Forecast-only grounds drop both observed and station proximity and
  re-normalize over the remaining weights (forecast 0.30/0.45, freshness
  0.15/0.45), and are marked `forecast_only=true`.
- Observed data that is missing, stale, or marked `invalid` by validation is
  not used for scoring. Stale or invalid observed data is still reported by
  `/air-quality/{ground_id}` (stale data keeps its record and status).
- Pollutant sub-scores use relative ceilings (`app/services/scoring.py`):
  PM2.5 120, PM10 250, O3 200, NO2 100 µg/m³. Observed CPCB AQI is mapped from
  the 0–500 scale. These anchors are comparative and are not official health
  thresholds.
- A ground with neither a usable forecast nor a usable observed reading is
  `available=false`, `score=null`, `rank=null`, and gets confidence `unknown`.

### GET /air-quality/{ground_id}?hours=48

- `hours`: 1–48, default 48. Returns slots from the start of the current hour
  (UTC hour boundary) up to `hours` ahead.
- Response `data` (`docs/samples/air-quality-response.json`):
  - `ground`
  - `observed`: `available`, `usable_for_scoring`, `effective_status`, `record`
    (with `cpcb_aqi`, `pollutant_subindices`, station info, `is_mock`) or null,
    `warnings`, `note`.
  - `forecast`: `available`, `source`, `source_type`, `is_mock`, `fetched_at`,
    `timezone`, `latitude`, `longitude`, `hourly_units`, `model_metadata`,
    `validation_status`, `effective_status`, `is_stale`, `data_age_minutes`,
    `returned_hours`, `slot_count`, `warnings`, `slots`.
  - `notes`

Status values: `valid`, `partially_valid`, `invalid`, `stale`, `unavailable`.
Forecast values are modelled estimates, never labelled as measured readings.
Mock data sets `is_mock=true` and adds a warning. Missing values are `null`.

### GET /historical-conditions/{ground_id}?practice_horizon_hours=24

- `practice_horizon_hours`: 1–48, default 24. Sets the current-forecast dew
  screening horizon and the expected practice-period forecast horizon.
- Returns `404 GROUND_NOT_FOUND` for an unknown ground and `422 VALIDATION_ERROR`
  for invalid ids or parameters.
- Response `data`:
  - `ground`, `generated_at`, `windows` (`24h`, `3d`, `7d`, `14d`, `30d`),
    `practice_horizon_hours`
  - `historical_data`: per-window coverage, missing intervals, sources,
    timestamps, freshness and separate sections for observed CPCB AQI,
    historical forecast snapshots and historical forecast weather. Includes
    `time_alignment` with the stored slot minute/second offset.
  - `air_quality_trend`: current observed CPCB AQI and sub-indices; 24h/7d
    observed AQI/sub-index trends; 24h/7d modelled forecast PM2.5/PM10 trends;
    recent rainfall and wind/cloud summaries; possible wind transport direction;
    persistent runs; sudden changes; `direction` (`improving`, `deteriorating`,
    `stable`, `mixed`, `insufficient_data`); causal disclaimer.
  - `dew_and_ground_moisture`: separate
    `regional_atmospheric_dew_potential` (with current conditions, previous local
    night, recent rainfall and wind/cloud history),
    `ground_specific_dew_susceptibility` (with reported irrigation and ground
    characteristics) and `actual_ground_moisture` (measurement status only).
  - `heat_persistence`: current conditions, previous-24h extremes, 3d/7d
    temperature trends, consecutive hot days/nights, forecast conditions,
    expected practice-period summary, ground exposure/surface metadata,
    confidence, and `official_heat_index: null` (no official heat index is
    calculated).
  - `cricket_practice_impact`: separate `batting`, `bowling`, `fielding` and
    `general_practice` assessments with unique signals combined by maximum
    severity, experimental flags and non-medical/non-safety limitations.
  - `data_quality`, `provenance` and `notes`.

Rules: forecast snapshots are deduplicated to the latest run issued at or before
each target hour; windows are half-open `[now - days, now)` aligned to the
stored slot offset; missing values stay `null` and are never zero-filled; partial
rainfall totals are marked `complete: false`; observed CPCB AQI is never mixed
with modelled forecast concentrations or converted to US AQI; regional weather is
not adjusted per ground; trend, dew, heat and practice assessments are
`experimental_heuristic` until validated. Optional forecast weather fields
`precipitation` (mm) and `wind_direction_10m` (°) are stored when supplied.

### GET /practice-windows/{ground_id}

Query parameters:

| Name | Default | Range | Notes |
| --- | --- | --- | --- |
| `hours` | `DEFAULT_PRACTICE_HORIZON_HOURS` (24) | 6–48 | Must not exceed `MAX_PRACTICE_HORIZON_HOURS` (48) |
| `window_hours` | `DEFAULT_WINDOW_HOURS` (3) | 1–6 | Must not exceed `hours` |
| `limit` | `DEFAULT_WINDOW_LIMIT` (5) | 1–10 | Number of best windows |

Response `data` (`docs/samples/practice-windows-response.json`):

- `ground_id`, `ground_name`, `generated_at`, `horizon_hours`, `window_hours`, `available`
- `best_windows`: each has `window_id` (`<ground_id>:<start_iso>:<hours>h`),
  `rank`, `start`, `end`, `score`, `hourly_slot_count`,
  `pollutants_considered`, `explanation`, `warnings`, `confidence`
- `hourly_ranking`: scored slots in the horizon with `forecast_at`, `score`,
  `rank`, `pollutants_available`, `pollutants_missing`, `validation_status`,
  `is_low_confidence`
- `confidence`, `limitations`, `explanation`

Windows use only the stored hourly forecast. The horizon aligns to the minute
offset of the stored slots, so Open-Meteo's Asia/Kolkata hour stamps (`:30` UTC)
and UTC-hour synthetic slots both work. Returned windows do not overlap; they
are alternative practice slots, ranked 1..N. If no forecast is stored, the
result is `available=false` with empty lists and confidence `unknown`. Windows
are planning aids, not medical safety claims.

### GET /recommendations?city=Bengaluru

`city` is required. Matching is normalized for case and spacing. Returns `404`
`NO_GROUNDS_FOUND` when no ground is registered in that city.

Response `data` (`docs/samples/recommendations-response.json`):

- `city`, `generated_at`, `count`
- `grounds`: each has `ground_id`, `ground_name`, `rank`, `score`, `available`,
  `planning_status` (`observed_and_forecast`, `forecast_only`, `unavailable`),
  `forecast_only`, `best_window` (first practice window or null), `confidence`,
  `explanation`, `limitations`
- `notes`

### POST /notifications/subscribe

Request body (`docs/samples/subscribe-request.json`):

| Field | Type | Required | Rules |
| --- | --- | --- | --- |
| `ground_id` | string | Yes | Must be a registered ground |
| `email` | string | Yes | Valid email |
| `score_change_threshold` | number | No | 1–100 points; defaults to the saved value, or `NOTIFICATION_SCORE_CHANGE_THRESHOLD` (10) |

Returns `201` with the saved preference (`docs/samples/subscribe-response.json`).
Subscribing again with the same email and ground updates the threshold and
reactivates the preference. A missing ground returns `404`.

Alert behaviour: the first ingestion evaluation after subscribing records a
baseline and sends nothing. Later evaluations send an alert only when the
planning status changes or the absolute score changes by at least the
subscription threshold, the cooldown (`NOTIFICATION_COOLDOWN_MINUTES`, default
180) has passed, and the alert signature differs from the last one. Delivery is
through the single configured SNS topic (`SNS_TOPIC_ARN`); in mock mode alerts
are only logged.

## Practice sessions (Phase 6.2)

Practice-session planning and replanning reuse the existing hourly forecast slots,
scoring, confidence and freshness rules. They are deterministic, explainable planning
aids — not machine-learning predictions and not medical safety claims. Session
storage and concurrency details are in `docs/DATABASE.md`.

### GET /practice-sessions/recommendations?ground_id={ground_id}&duration_hours={1-6}

Public, ground-scoped recommendations with no owner or session data.

- `ground_id`: required registered ground id (`404 GROUND_NOT_FOUND` if missing).
- `duration_hours`: optional integer 1–6, default 3 (`400 INVALID_DURATION` if outside).
- Response `data`: `ground_id`, `ground_name`, `generated_at`, `duration_hours`,
  `horizon_hours`, `available`, `windows`, `confidence`, `data_freshness`,
  `missing_data`, `stale_data`, `warnings`, `limitations`, `explanation`, `notes`.
- Each window has `window_id`, `rank`, `start`, `end`, `score`,
  `hourly_slot_count`, `pollutants_considered`, `explanation`, `warnings`,
  `confidence`.
- Candidate windows are filtered to starts strictly after the evaluation time
  **before** ranking, non-overlap selection and the top-N limit. Ranks therefore run
  `1..N`, counts in `explanation` match the returned list, and the described best
  window is the first returned window. No usable forecast → `available=false`,
  empty `windows`, `unknown` confidence and an explicit explanation.

### POST /practice-sessions

Owner-scoped create. Request body (`extra="forbid"`):

| Field | Type | Required | Rules |
| --- | --- | --- | --- |
| `ground_id` | string | Yes | Registered ground id |
| `planned_start` | ISO-8601 timestamp with offset | Yes | Must be strictly in the future, within `practice_session_max_days_ahead` (default 14 days), and aligned to a stored forecast slot boundary when usable forecast slots exist |
| `duration_hours` | integer | Yes | 1–6 whole hours |
| `practice_type` | string | No | `batting`, `bowling`, `fielding`, `general_practice` (default `general_practice`) |

Validation:

- Naive timestamps and extra fields (including `owner_sub`) return `422 VALIDATION_ERROR`.
- Past/current starts return `400 PLANNED_START_IN_PAST`; starts too far ahead return
  `400 PLANNED_START_TOO_FAR`.
- **Slot alignment:** when the ground has usable forecast slots, `planned_start` must
  match the stored hourly forecast grid. `400 PLANNED_START_NOT_ALIGNED` includes
  `details.required_minute_in_ist` and `details.required_minute_in_utc` (the grid can
  be `:00` or `:30` in IST because Open-Meteo local-hour slots are `:30` UTC). With no
  stored forecast/no usable slots, alignment is not enforced and the session is
  created with an `unavailable` evaluation.
- Unknown ground returns `404 GROUND_NOT_FOUND`; malformed ids/durations/types return
  `422 VALIDATION_ERROR`.

Returns `201` with `data`: `session`, `evaluation`, `recommendations`.

- `session`: `session_id` (`ps_<hex>`), `ground_id`, `ground_name`, `planned_start`,
  `planned_end`, `original_planned_start`, `original_planned_end`, `duration_hours`,
  `practice_type`, `status` (`planned`/`replanned`), `version`, `created_at`,
  `updated_at`, `last_replanned_at`, `replan_count`, `replan_history`,
  `planned_date` and `preferred_start_time` (IST computed fields). `owner_sub` is
  never returned.
- `evaluation`: `WindowEvaluation` for the exact planned window with `available`,
  `status` (`available`, `stale`, `incomplete`, `unavailable`,
  `outside_forecast_horizon`), `score` (0–100 or null), `confidence`,
  `data_freshness`, `missing_data`, `stale_data`, `warnings`,
  `pollutants_considered`, `explanation`. Missing required hours are never filled
  or scored.
- `recommendations`: same shape as the public recommendations endpoint.

### GET /practice-sessions and GET /practice-sessions/{session_id}

Owner-scoped list (`{count, sessions}` ordered newest first) and single-session view.
Unknown and other-owner session ids both return `404 SESSION_NOT_FOUND` so session
existence is not disclosed. Malformed session ids return `422 VALIDATION_ERROR`.

### POST /practice-sessions/{session_id}/replan

Evaluates the stored session against current forecast data **without mutating it**:

- `original_evaluation`: fresh evaluation of the stored planned window.
- `alternatives`: future windows at the same ground/duration, excluding the original
  start and already-started windows **before** ranking/non-overlap/top-N selection, so
  ranks are contiguous `1..N`. Each includes `alternative_id`, `rank`, `start`, `end`,
  `score`, `confidence`, `data_freshness`, `pollutants_considered`, `warnings`,
  `missing_data`, `stale_data`, `explanation`, `comparison_summary`,
  `score_delta_vs_original`.
- Also returns `session_id`, `ground_id`, `ground_name`, `evaluated_at`,
  `session_version`, `requires_confirmation=true`, `no_alternative_reason`,
  `confidence`, `data_freshness`, `missing_data`, `stale_data`, `warnings`,
  `limitations`, `explanation`, `notes`.
- Past stored sessions return `400 SESSION_IN_PAST`.

### POST /practice-sessions/{session_id}/replan/confirm

Request body (`extra="forbid"`):

| Field | Type | Required | Rules |
| --- | --- | --- | --- |
| `expected_version` | integer | Yes | Must equal the stored session version |
| `replacement_start` | ISO-8601 timestamp with offset | Yes | Must match a freshly evaluated alternative start |
| `alternative_window_id` | string | No | If supplied, must match the matched alternative id |
| `reason` | string | No | Max 500 chars; whitespace-only becomes the default reason |

Confirmation re-evaluates current forecast data and requires the selected replacement
to be available. Mismatched start/id returns `400 INVALID_REPLAN_SELECTION`; stale
version or a lost concurrent update returns `409 SESSION_VERSION_CONFLICT`;
unavailable/unmatched replacement or no longer evaluable window returns
`409 REPLACEMENT_UNAVAILABLE`. Success returns `data {session, decision}` where the
session version increments, `status="replanned"`, `original_planned_*` is preserved,
and an immutable `ReplanRecord` is appended (`sequence`, `decided_at`,
`selected_alternative_id`, original/replacement evaluations, `reason`,
`comparison_summary`, `session_version_before`). Duplicate/stale confirms cannot
mutate twice.

### GET /practice-sessions/{session_id}/replan-history

Owner-scoped response: `session_id`, `ground_id`, `ground_name`, `status`, `version`,
`original_planned_start`, `original_planned_end`, `current_planned_start`,
`current_planned_end`, `last_replanned_at`, `count`, `history` (ordered immutable
`ReplanRecord` list).

### Practice-session error codes

| HTTP | Code | Meaning |
| --- | --- | --- |
| 400 | `PLANNED_START_IN_PAST` | Planned start is not strictly in the future |
| 400 | `PLANNED_START_TOO_FAR` | Planned start exceeds the configured planning window |
| 400 | `PLANNED_START_NOT_ALIGNED` | Start does not align to the stored hourly forecast grid |
| 400 | `INVALID_DURATION` | Duration outside 1–6 hours |
| 400 | `SESSION_IN_PAST` | Replan attempted for a session that already started |
| 400 | `INVALID_REPLAN_SELECTION` | Replacement start/id mismatch |
| 401 | `UNAUTHENTICATED` | Auth enabled and token missing/invalid |
| 404 | `GROUND_NOT_FOUND` / `SESSION_NOT_FOUND` | Missing ground / missing or non-owned session |
| 409 | `SESSION_VERSION_CONFLICT` | Stale `expected_version` or concurrent update |
| 409 | `REPLACEMENT_UNAVAILABLE` | Selected alternative is not currently available/evaluable |
| 409 | `SESSION_ALREADY_EXISTS` | Session id collision on create |
| 503 | `AUTH_PROVIDER_UNAVAILABLE` / `AUTH_NOT_CONFIGURED` | Auth dependency failure / deployed without auth config |

## Sample files

- `docs/samples/ground-create-request.json`
- `docs/samples/ground-create-response.json`
- `docs/samples/compare-response.json`
- `docs/samples/air-quality-response.json`
- `docs/samples/practice-windows-response.json`
- `docs/samples/recommendations-response.json`
- `docs/samples/subscribe-request.json`
- `docs/samples/subscribe-response.json`
- `docs/samples/error-response.json`

These samples were generated from the mock-mode app with a fixed clock, so they
show synthetic data and `"data_mode": "mock"`.

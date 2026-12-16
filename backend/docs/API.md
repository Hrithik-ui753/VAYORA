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
  `INVALID_HORIZON`, `INVALID_WINDOW`, `INVALID_CITY` (400), `INTERNAL_ERROR` (500).

All ground times are returned in UTC (ISO-8601 with `Z`). The API applies the
`Asia/Kolkata` timezone when it parses provider data.

## Endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | Service status, data mode, configured providers |
| GET | `/grounds` | List grounds, optional `city` filter |
| POST | `/grounds` | Register a ground |
| GET | `/grounds/compare?ground_ids=a,b` | Compare 2–10 grounds by Ground Intelligence Score |
| GET | `/grounds/{ground_id}` | Get one ground |
| GET | `/air-quality/{ground_id}?hours=48` | Observed AQI section + hourly forecast section |
| GET | `/practice-windows/{ground_id}` | Ranked hours and contiguous practice windows |
| GET | `/recommendations?city=Bengaluru` | City ranking with best windows |
| POST | `/notifications/subscribe` | Save notification preferences for a ground |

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

Returns one ground, or `404` `GROUND_NOT_FOUND`.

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

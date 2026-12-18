# Phase 6.3.10 Validation Report

## Backend connectivity

- Frontend development API base URL: `http://127.0.0.1:8000`.
- Backend health: HTTP 200.
- `/health`:
  - `status`: ok
  - `data_mode`: live
  - `mock_mode`: false
  - `storage_backend`: memory
  - `forecast_provider`: open_meteo_air_quality_api (modelled forecast)
  - `observed_provider`: cpcb_ogd_realtime_aqi (observed, Indian CPCB scale)
  - `observed_provider_configured`: false

## Registered grounds

- `/grounds`: HTTP 200, count 0.
- No mock grounds were seeded in real-data mode.

## Geocoding

Hyderabad:

- Request: `GET /geocode/search?q=Hyderabad`
- HTTP status: 200
- Result count: 2
- First result: Hyderabad, Bahadurpura mandal, Hyderabad, Telangana, India (17.360589, 78.4740613)
- Response time: 0.516 seconds

Hayathnagar:

- Request: `GET /geocode/search?q=Hayathnagar,+Hyderabad`
- HTTP status: 200
- Result count: 1
- Result: Hayathnagar mandal, Greater Hyderabad Municipal Corporation East Zone, Hyderabad, Ranga Reddy, Telangana, India
- Coordinates: 17.3281147, 78.6045399
- Response time: 1.078 seconds

## OSM discovery

Hayathnagar, radius 5 km:

- Request: `GET /places/nearby?latitude=17.3281147&longitude=78.6045399&radius_km=5`
- HTTP status: 200
- Provider status: no_results
- Count: 0
- Reason: none returned by provider

Hayathnagar, radius 10 km:

- Request timed out at the client side in one live run.
- Provider behavior remains timeout -> unavailable; no synthetic fallback.

Hyderabad, radius 5 km:

- Public Overpass returned HTTP 502 after retries.
- Provider status: unavailable.
- Count: 0.

No live run produced fabricated facilities.

## Environmental data

Forecast:

- Request: `GET /places/environment?latitude=17.3281147&longitude=78.6045399&name=Hayathnagar`
- HTTP status: 200
- Status: available
- Forecast available: true
- Slot count: 48
- `is_mock`: false
- Source: open_meteo_air_quality_api
- Validation status: valid
- Weather status: available
- Response time: 1.92 seconds

Observed AQI:

- Available: false
- Reason: Observed AQI unavailable: ProviderNotConfigured.
- No CPCB API key is configured.
- No observed value was substituted.

## Test results

Backend:

- Full suite, excluding pre-existing broken file: 443 passed.
- Places discovery: 27 passed.
- Open-Meteo: passed.
- CPCB provider: passed.

Frontend:

- Full suite: 24 files, 216 tests passed.
- Lint: 0 warnings, 0 errors.
- Production build: passed.

## Remaining limitations

- Public Overpass endpoint capacity can still cause timeouts or HTTP 502.
- OSM coverage is incomplete.
- Discovered facilities are not registered or verified grounds.
- CPCB observed AQI requires a data.gov.in API key.
- Cooldown state is process-local.
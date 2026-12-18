# Phase 6.3.9 Real Data Mode Investigation

## Root cause

The local Grounds page shows mock data because the local backend is configured with:

- `MOCK_MODE=true`
- `AUTO_SEED_MOCK=true`
- `STORAGE_BACKEND=memory`

This is the intended local development default. On startup the backend seeds three sample grounds, so `/grounds` returns three registered grounds with synthetic AQI and forecast values.

## Relevant frontend configuration and source files

- `frontend/src/api/client.ts`: development API base URL is `http://127.0.0.1:8000`.
- `frontend/src/pages/GroundsPage.tsx`: displays `Data mode` from backend metadata and lists registered grounds.
- `frontend/src/pages/GroundsPage.tsx`: discovered OpenStreetMap facilities are shown separately under "Nearby cricket facilities".

## API base URL and backend connectivity

The frontend development build connects to the local FastAPI backend at `http://127.0.0.1:8000`. The backend was reachable during this investigation.

## Actual endpoint responses

`/health`:

- `mock_mode`: true
- `data_mode`: mock
- `storage_backend`: memory
- `forecast_provider`: mock_synthetic
- `observed_provider`: mock_synthetic

`/grounds`:

- Registered ground count: 3
- Data mode: mock
- Ground names: Sample Turf Ground 1, 2, and 3
- Cities: Bengaluru

## Geocoding and Overpass results for Hayathnagar

`/geocode/search?q=Hayathnagar,+Hyderabad`:

- Result count: 1
- Selected result: Hayathnagar mandal, Greater Hyderabad Municipal Corporation East Zone, Hyderabad, Ranga Reddy, Telangana, India
- Coordinates: 17.3281147, 78.6045399

`/places/nearby` for the selected coordinates:

- Radius tested: 5 km
- Provider status: no_results
- Discovered facility count: 0
- Reason: none returned by provider

The request completed with HTTP 200. No synthetic or fabricated facilities were added.

## Registered versus discovered ground counts

- Registered grounds: 3 (mock seeded sample grounds).
- Discovered facilities: 0 for the tested 5 km radius.

These two groups are intentionally separate. Discovered facilities do not replace or become registered grounds.

## Classification of the issue

The issue is configuration, not API connectivity or frontend integration. The frontend is connected to the intended backend. The mock registered grounds come from local mock mode. Real discovery is available through the manual location search and appears under "Nearby cricket facilities".

## Recommended minimal remediation

For a real-data local test, set:

- `MOCK_MODE=false`
- `AUTO_SEED_MOCK=false`

Then restart the backend. Registered grounds will no longer be seeded. Real discovered facilities will still require a location search and an available Overpass endpoint. No frontend integration change is required.
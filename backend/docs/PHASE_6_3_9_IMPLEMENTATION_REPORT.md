# Phase 6.3.9 Implementation Report

## Scope

Phase 6.3.9 remediated three issues found during live browser smoke testing:

1. Stale GPS-derived "Detected city" information remained visible after switching to manual mode.
2. Local CORS configuration did not include `http://127.0.0.1:5173`.
3. Overpass timeout behavior needed verification and documentation.

No discovery architecture, scoring, authentication, AWS, or Phase 6.4 work was changed.

## Changes

### Frontend location state

File: `frontend/src/pages/GroundsPage.tsx`

- `handleSelectGeocodeResult` now clears GPS-derived city, locality, region, and city-detection state before showing the manual result.
- `handleSelectGeocodeResult` now increments `geocodeRequestRef` so a stale geocode response cannot overwrite the new mode.
- `handleLocate` now increments `geocodeRequestRef` so a stale geocode response cannot overwrite GPS mode.
- `clearLocationState` now increments `geocodeRequestRef` so stale geocode responses cannot reappear after clearing.

Existing behavior preserved:

- GPS start clears stale manual coordinates, manual label, geocode query, results, and error.
- Manual selection clears geocode suggestions.
- Location, places, and geocode request IDs continue to protect against stale async responses.

### Local CORS

Files:

- `backend/app/config.py`
- `backend/.env.example`

- Added `http://127.0.0.1:5173` to the default local CORS origin list.
- Preserved `http://localhost:5173`.
- Updated `.env.example` with both local frontend origins.
- No wildcard origins were introduced.
- Exact-origin matching remains in place.
- Deployed-environment validation still rejects empty and wildcard CORS origins.

### Regression tests

Frontend:

- Added `GPS to manual switch clears detected city state`.
- Added `delayed GPS response does not overwrite manual mode`.
- Added `delayed geocode response does not overwrite GPS mode`.

Backend:

- Added `test_local_default_cors_includes_both_frontend_origins`.

### Overpass timeout handling

No architecture change was made. Existing behavior was verified:

- `httpx.TimeoutException` maps to `ProviderError(category="timeout")`.
- `OverpassPlacesProvider` maps provider failure to `status="unavailable"`.
- The frontend shows an unavailable alert instead of zero facilities.
- Existing results are cleared when location changes.
- Retry remains available through location refresh or radius change.
- No mock or synthetic fallback is introduced.
- No automatic retry loop is introduced.

## Files changed

- `frontend/src/pages/GroundsPage.tsx`
- `frontend/src/test/manualLocationSearch.test.tsx`
- `backend/app/config.py`
- `backend/.env.example`
- `backend/tests/test_auth_security.py`

## Test results

- Frontend: 24 test files, 216 tests passed.
- Backend: 430 tests passed, excluding the pre-existing broken file and moto-dependent DynamoDB tests.
- Lint: 0 warnings, 0 errors.
- Production build: passed.
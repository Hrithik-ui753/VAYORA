# Phase 6.3.13.1 Validation Report

## Test environment

- Backend URL: http://127.0.0.1:8000
- Frontend URL: not started for live validation
- Data mode: live (MOCK_MODE=false)
- Storage backend: memory
- Provider attempted: OpenStreetMap Overpass (official endpoint timed out; mirror returned XML/invalid JSON)

## OSM discovery

- Live OSM discovery: BLOCKED (provider unavailable/invalid response in this environment).
- Controlled discovery with a provider returning genuine-shaped OSM candidates: PASSED.
- Facilities discovered: 1 (controlled)
- Facilities persisted: 1 (controlled)
- Duplicate detection: PASSED (bidirectional warnings).

## Admin workflow

- Admin dashboard route: implemented.
- Verify/reject/request-information/register: PASSED in controlled local mode.
- Authorization: backend authoritative; deployed mode returns 401/403 as tested.

## Registry integration

- Registered ground created: PASSED (ground-osm-node-999001).
- Ground lookup: PASSED.
- Practice windows: 200, available=false (no forecast data).
- Air quality: 200 (no observed/forecast data).
- Recommendations: 200.

## Regression

- Backend: 472 passed (excluding known broken DynamoDB pagination test).
- Frontend: 216 passed.
- Lint: 0 warnings/errors.
- Build: passed.
- git diff --check: clean.

## Blocked tests

- Live OSM provider validation: BLOCKED.
- Cognito admin authentication: BLOCKED (no credentials).
- Environmental forecast/observed data: not tested (no ingestion).

## Limitations

- No live OSM success.
- No live AWS verification.
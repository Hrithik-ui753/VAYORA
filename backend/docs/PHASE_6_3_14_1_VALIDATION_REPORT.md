# Phase 6.3.14.1 — Live OSM Discovery, Persistence & Registration Validation

## 1. Phase verdict

APPROVED WITH LIMITATIONS.

Live OpenStreetMap discovery was exercised against the real Overpass provider for
Hyderabad (17.385044, 78.486671, 50 km). Genuine OSM records were persisted,
verified by an admin action, and registered into the registered-ground pipeline.
Idempotency, state transitions, authorization boundaries and provider-truthful
behaviour were validated. No production code changes were required.

## 2. Source-level audit

Reviewed files:
- `backend/app/models/discovery.py` (`DISCOVERY_ID_PATTERN`, `DiscoveredGround`).
- `backend/app/services/discovery_service.py` (`_persist_discovered`, `nearby_places`, `_classify`, `_dedupe`).
- `backend/app/services/ground_verification_service.py` (`register`, `_transition`, `verify/reject/request_information`).
- `backend/app/repositories/base.py`, `memory_repository.py`, `dynamodb_repository.py`.
- `backend/app/api/routes.py` (admin discovered endpoints, path/payload validation).
- `backend/app/container.py`, `backend/app/services/places/overpass.py`.
- `backend/app/api/auth.py`.
- `frontend/src/pages/AdminGroundVerificationPage.tsx`, `frontend/src/api/index.ts`.

Findings:
- Registration idempotency: enforced at persistence layer (`put_ground(overwrite=False)`) plus service-level replay/recovery. Confirmed live.
- Concurrency: optimistic `update_discovered_ground` with `expected_version`; service re-reads and recovers. Not exercised with true concurrent clients live, but unit/adversarial tests cover it.
- Partial failure: `register()` re-reads discovery record and accepts consistent concurrent result. Confirmed by code path.
- Version tracking: versions increment on transitions and bidirectional duplicate updates. Live run showed versions 1, 2, 3.
- Bidirectional duplicate warnings: persisted pairs observed (e.g. `osm-way-839364278` <-> `osm-way-853245655`).
- Admin authorization: backend authoritative; local mode uses `admin_sub="local"` (auth disabled). Deployed mode requires Cognito admin group. Not live-tested with Cognito.
- URL-safe discovery IDs: all 46 persisted IDs match `DISCOVERY_ID_PATTERN`; original OSM type/ID preserved separately.
- Repeated discovery: persistence uses conditional puts; no duplicate records expected. Live cache prevented a second Overpass call within TTL.
- Discovery/registration separation: discovered records never auto-register; registration is an explicit admin action. Confirmed.

## 3. Local environment validation

- Backend started on `127.0.0.1:8000`; health returned `status: ok`, `data_mode: live`, `mock_mode: false`, `storage_backend: memory`, `places_provider: overpass_osm` (via `/health`).
- Frontend dev server already running on `127.0.0.1:5173` (HTTP 200). API base defaults to `http://127.0.0.1:8000` in dev mode.
- CORS origins include `http://localhost:5173` and `http://127.0.0.1:5173`.
- No AWS deployment or resource modification attempted.
- Storage is in-memory only; DynamoDB persistence was not live-validated.

## 4. Live OSM provider validation

Request:
`GET /places/nearby?latitude=17.385044&longitude=78.486671&radius_km=50`

Results:
- Provider: `overpass_osm`, status `available`, no warnings, no remark.
- Candidates: 46 persisted, 40 returned (capped by `PLACES_MAX_RESULTS=40`).
- Classifications: 37 `confirmed_cricket`, 9 `likely_cricket` (persisted set). Response set: 32 `confirmed_cricket`, 8 `likely_cricket`.
- All records have stable OSM identity (`osm_type` in {node, way, relation}, non-empty `osm_id`).
- Discovery IDs: 46/46 valid (`osm-{type}-{id}`).
- Source attribution: OpenStreetMap contributors (ODbL), present on records.
- Coordinates: all within valid ranges.
- No generic-sports/unverified facilities in this result (query is cricket-scoped).
- Facility names included non-cricket-named entries (e.g. "Football Ground") that carry explicit cricket sport tags; classification is based on OSM tags, not names. Kept distinct from confirmed cricket grounds where tags indicate otherwise.

Provider failure handling (covered by unit tests and observed in this run):
- Initial Overpass call returned HTTP 502; provider retried and succeeded on the alternate attempt. Failure was not reported as zero grounds; no fake records were created.
- Timeout/429/502-504/invalid/empty responses are handled as `unavailable`/`no_results` per `test_places_discovery.py` (429, 504, 503, timeout tests pass).
- Recovery after failure: confirmed by successful subsequent request.

## 5. Discovery persistence validation

- Initial discovery persisted 46 `DISCOVERED_GROUND` records with `verification_status=discovered`.
- Discovery IDs match `DISCOVERY_ID_PATTERN` (46/46).
- Original OSM type and ID preserved on every record (46/46).
- OSM tags stored in `osm_tags.types` and attribution.
- Classification stored per record.
- Possible-duplicate warnings: 8 records carry bidirectional pairs.
- Versions: mix of 1 and 2 (2 for records touched by bidirectional duplicate updates).
- Public endpoint (`/grounds/discovered`) strips `verification_notes` and `verified_by`.
- Admin endpoint (`/admin/grounds/discovered`) exposes full record.

## 6. Registration validation

Live flow on `osm-way-229848422`:
1. Verify: status `discovered` -> `verified` (version 2), `verified_by=local`.
2. Register: created `ground-osm-way-229848422` in registered grounds; discovery status -> `registered`, `registered_ground_id` set (version 3).
3. Re-register: returned the same ground id (idempotent replay).
4. Registered ground retrievable via `/grounds/{ground_id}`.

Enforcement:
- Register on unverified record (`osm-way-238168753`): HTTP 400 `NOT_VERIFIED`.
- Register on rejected record: HTTP 400 `NOT_VERIFIED`.
- State machine: rejected -> needs_information returns HTTP 400 `INVALID_TRANSITION`.
- Malformed discovery id path: HTTP 422 `VALIDATION_ERROR`.
- Nonexistent discovery: HTTP 404 `NOT_FOUND`.

## 7. Security validation

- Public endpoint does not expose `verification_notes` or `verified_by`.
- Admin-only endpoints enforce `require_admin_user`; deployed mode fails closed without Cognito.
- Input validation: path pattern and `ground_id` pattern enforced.
- No admin credentials invented; local auth-disabled mode used.
- Environmental endpoint returned forecast from live Open-Meteo and observed unavailable (CPCB not configured), with no fabricated values.

## 8. Test results

- Backend: `499 passed` (`--ignore=tests/test_dynamodb_history_filter_pagination.py`).
- Targeted: `test_registration_hardening.py` + `test_places_discovery.py` + `test_places_concurrency.py` = 73 passed.
- Frontend: `227 passed` (25 files).
- Frontend lint: 0 warnings/errors.
- Frontend build: passed (tsc -b + vite build).
- `git diff --check`: clean (exit 0).

## 9. Known limitations / blocked items

- DynamoDB persistence not live-validated (in-memory storage only; moto-based repository tests pass).
- Cognito admin authentication not tested (no credentials; local auth-disabled mode used).
- Environmental ingestion not exercised (only live forecast call validated; observed unavailable because CPCB disabled).
- Admin UI accessibility not browser-tested.
- Overpass is a public shared service; first live call took ~2.5 minutes due to a 502 and retry. No production traffic guarantees.
- The pre-existing broken test `tests/test_dynamodb_history_filter_pagination.py` (IndentationError) remains excluded and documented.

## 10. Changed files

No production code changes. Added report only:
- `backend/docs/PHASE_6_3_14_1_VALIDATION_REPORT.md`

No commits, no pushes, no AWS changes.
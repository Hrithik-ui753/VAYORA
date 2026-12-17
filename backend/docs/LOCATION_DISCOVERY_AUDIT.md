# Phase 6.3.2 — Automatic Location-Based Ground Discovery Audit

**Project:** VAYORA (Clear Air Window)  
**Date:** 2026-12-17  
**Scope:** Pre-implementation audit of existing ground discovery, backend ground listing/repository, environmental intelligence reuse, privacy constraints, and test coverage for automatic location-based ground discovery.  
**Out of scope / untouched:** Phase 6.4, AWS deployment, DynamoDB schema/GSI redesign, `backend/infrastructure/template.yaml`, Cognito authentication/authorization, existing environmental scoring logic, and the known uncollectable Phase 6.1 backend test.

**Audit inputs reviewed:** `frontend/src/pages/GroundsPage.tsx`, `frontend/src/pages/GroundDetailPage.tsx`, `frontend/src/api/index.ts`, `frontend/src/api/client.ts`, `frontend/src/types/index.ts`, `frontend/src/hooks/useAsync.ts`, `frontend/src/utils/format.ts`, `frontend/src/test/groundsPage.test.tsx`, `frontend/src/test/fixtures.ts`, `backend/app/api/routes.py` (`/grounds`, `/grounds/compare`, intelligence routes), `backend/app/services/ground_service.py`, `backend/app/models/ground.py`, `backend/app/repositories/base.py`, `backend/app/repositories/memory_repository.py`, `backend/app/repositories/dynamodb_repository.py`, `backend/app/sample_data.py`, and `backend/infrastructure/template.yaml` (read-only). No live AWS, network provider, browser geolocation, or external data calls were made during this audit.

---

## 1. Executive summary

VAYORA already has the required **data foundation** for location-based discovery:

- `GET /grounds` returns all registered grounds with `latitude` and `longitude` (validated by the `Ground` model to be finite-range coordinates) and preserves the existing normalized optional `city` filter.
- The frontend already fetches all grounds on `/grounds`, enriches cards with Ground Intelligence Score, observed CPCB AQI, modelled forecast metadata, freshness, and confidence, and links to detail/compare pages.
- No backend route returns fabricated grounds or coordinates, and the existing repository uses only `GetItem`/`Query` (no table `Scan`).

The missing work is **frontend discovery and privacy UX**, not backend data access:

1. No browser Geolocation flow, explanation, permission/error states, refresh, or manual fallback.
2. No reverse-geocoding provider integration or detected city/locality display.
3. No Haversine distance calculation, distance sorting, radius filtering (5/10/25/50 km), or distance labels.
4. No nearby-ground practice-window enrichment on discovery cards.
5. No tests for location permission/error paths, geocoding failure, invalid/absent coordinates, radius filtering, distance sorting, or manual city fallback.

### Backend decision

**No backend production/API/schema change is required for this phase.** The existing `GET /grounds` response already provides all registered grounds and their validated coordinates without pagination. Distance calculation and radius filtering can be performed in the frontend over the existing response:

- No DynamoDB `Scan` is introduced.
- No new GSI, schema attribute, infrastructure change, or API contract change is needed.
- Existing `GET /grounds?city=...` semantics remain untouched.
- No ground or coordinate is fabricated; grounds with missing/non-finite/out-of-range coordinates are excluded from nearby results and counted in an explicit note.

**Documented scalability limitation:** client-side filtering over `GET /grounds` is appropriate while the registered-ground registry is small (the existing UI already enriches every ground with air-quality calls). If the registry grows substantially, a future phase could add an optional backend nearby endpoint backed by a geographic index; that would require an infrastructure/schema decision and is explicitly out of scope here.

---

## 2. Current-state findings

### 2.1 Backend and API contract

| ID | Area | Finding | Evidence |
| --- | --- | --- | --- |
| B1 | Ground list endpoint | `GET /grounds` accepts optional `city`, rejects blank city, normalizes city in the repository, and returns `{count, city, grounds}` envelopes with all fields including `latitude`/`longitude`. No pagination and no auth requirement (ground registry is public planning data). | `backend/app/api/routes.py` `list_grounds`; `backend/tests/test_api.py` list/city tests. |
| B2 | Coordinate validity | `GroundBase` requires `latitude` in `[-90, 90]` and `longitude` in `[-180, 180]`. Registration validation therefore prevents storing unvalidated coordinates through the API. However, legacy/corrupt records or frontend test fixtures can still expose non-finite values, so the client must defensively validate. | `backend/app/models/ground.py`; `frontend/src/pages/GroundDetailPage.tsx` missing-coordinate handling. |
| B3 | Repository behavior | DynamoDB `list_grounds()` uses `Query` on `city-index` or `all-grounds-index`; no `Scan`. The grounds table has only `city-index` and `all-grounds-index` (no geographic/geohash index). | `backend/app/repositories/dynamodb_repository.py`; `backend/infrastructure/template.yaml` grounds table/GSI definitions. |
| B4 | Nearby-search necessity | Adding DB-level geographic filtering without `Scan` would require a new geographic index (e.g. geohash/bucket GSI) and data migration/schema changes, which are forbidden by phase scope. Existing `GET /grounds` returns all registered records, so no backend change is necessary for correct client-side Haversine filtering at current scale. | `backend/infrastructure/template.yaml` (read-only); `backend/app/repositories/base.py`. |
| B5 | Environmental intelligence | Existing endpoints provide comparative Ground Intelligence Score (`/grounds/compare`), per-ground observed/forecast data (`/air-quality/{id}`), and practice windows (`/practice-windows/{id}`). These can enrich nearby cards without backend changes. | `backend/app/api/routes.py`; `frontend/src/api/index.ts`. |

### 2.2 Frontend discovery current state

| ID | Area | Finding | Required remediation |
| --- | --- | --- | --- |
| F1 | No geolocation | No use of `navigator.geolocation`, no permission explanation, no permission-denied/timeout/unavailable handling, no refresh control, no manual fallback. | Add user-initiated, permission-based geolocation service with explicit error mapping, refresh, and manual city fallback. Never call `watchPosition`, never request automatically on render, never persist coordinates. |
| F2 | No reverse geocoding | No city/locality resolution. | Add inverse-geocoding integration using a reliable HTTPS provider. Send rounded coordinates only; validate provider response; display detected city/locality; if resolution fails, show explicit failure and do not assume/display a city from coordinates. |
| F3 | No distance/radius logic | Ground cards show only registered city/address; no Haversine calculation, distance sort, or 5/10/25/50 km filter. | Add pure geo utilities with Haversine, coordinate validation, rounding, formatting; add distance sorting and radius filter. Exclude grounds without valid coordinates with a visible note. |
| F4 | Location UI hierarchy | Grounds page starts with search/filter card only; no "Find grounds near you" explanation or detected location summary. | Add accessible location panel with explanation, "Use my location", status/loading/error, detected city/locality, radius control, refresh, clear, and manual city selector. Preserve existing filter/search/sort and cards. |
| F5 | Nearby environmental intelligence | Cards show score, observed AQI summary, forecast slot count, confidence, but no recommended practice window and no explicit observed/forecast timestamps/source per card. | In location mode, fetch practice windows for nearby grounds and show best recommended window (or explicit unavailable/load failure). Add compact observed/forecast freshness/source/timestamp metadata while keeping observed and modelled forecast separate. |
| F6 | Nearby score coverage | Current `useAsync` only compares the first 10 grounds; a nearby ground outside that slice could show no score even though comparison exists. | Batch comparison requests across all loaded grounds (respecting backend max 10 per call) and merge partial results; isolate failures per batch. Preserve single failure warning. |
| F7 | Nearby empty/filter states | Existing states cover no grounds and no filter matches, but not "no ground within radius" or "expand radius". | Add radius-specific empty state with next-radius expand action; preserve existing no-ground and no-match states for non-location mode. |

### 2.3 Privacy and security findings / requirements

| ID | Requirement | Planned control |
| --- | --- | --- |
| P1 | Permission-based, no silent tracking | Geolocation is only called after the user activates **Use my location** / **Refresh location**. No mount-time request, no `watchPosition`, no background interval. Explanation is visible before activation. |
| P2 | Minimal third-party transmission | Reverse geocoding sends only **rounded** coordinates (3 decimal places, ~110 m) to the provider, not raw geolocation precision. Nearby distance filtering happens locally over the registered-ground API response; exact coordinates are not sent to the geocoding provider or added to API query strings. |
| P3 | No persistence/logging | Raw coordinates live only in React component state for the active page. No `localStorage`/`sessionStorage`/cookie persistence, no console logging, no backend/user-profile association. Selecting a manual city or clearing location discards coordinates from state. |
| P4 | Location is not authentication | Location data is never used for auth/session/authorization decisions. Existing Cognito/backend authorization remains unchanged. |
| P5 | Secure context / HTTPS | Location requests check for unsupported/insecure context and show a safe message; production deployment remains HTTPS-only. |
| P6 | No fabricated data | Missing/invalid coordinates exclude a ground from nearby results; no zero distances, no invented cities, no fabricated grounds. Reverse-geocode failure leaves detected city unavailable and requires manual city selection. Existing observed/forecast separation and unavailable-never-zero rules remain intact. |

### 2.4 Existing behavior and tests to preserve

| ID | Guardrail | Evidence |
| --- | --- | --- |
| R1 | Search/filter/sort by name/city/availability; compare failure isolation; accessible stretched ground-card link and Compare link; live result count; empty/error states. | `frontend/src/test/groundsPage.test.tsx` (9 tests). |
| R2 | Observed CPCB AQI separate from modelled forecast; stale/unavailable explicit; confidence visible; no fabricated score/zero fallback. | `groundsPage.test.tsx`, `groundDetailPage.test.tsx`, `dashboardPage.test.tsx`, `airQualityPage.test.tsx`. |
| R3 | Existing auth/session protections, protected routes, logout/back blocking, local mode no fake account. | `authSession.test.tsx`, `appShell.test.tsx`. |
| R4 | Phase 6.1/6.2/6.3 workflows, IST slot alignment, practice-session replan flows, no backend/infra/dependency diffs. | Existing frontend test suite; `PHASE_6_3_1_CODE_REVIEW.md`. |

---

## 3. Planned implementation

1. **Geo utilities** (`frontend/src/utils/geo.ts`)
   - `isValidCoordinates` (finite, lat/lon range).
   - `haversineKm` using mean Earth radius 6371.0088 km.
   - `roundCoordinateForGeocoding` (3 decimals) and `formatDistanceKm`.
   - Radius constants `[5, 10, 25, 50]` km.

2. **Location service** (`frontend/src/services/locationDiscovery.ts`)
   - `requestCurrentLocation`: browser Geolocation API wrapper with `getCurrentPosition`, 10 s timeout, high accuracy off, maximumAge 0; checks support/secure context; validates returned coords; maps denied/timeout/unavailable to explicit typed errors.
   - `reverseGeocode`: HTTPS reverse-geocoding provider call (BigDataCloud client reverse-geocode endpoint, no API key) using rounded coordinates; timeout via `AbortController`; validates city/locality; throws explicit `ReverseGeocodeError` on network/HTTP/invalid/empty response. No coordinate fallback or assumed city.

3. **Grounds page integration** (`frontend/src/pages/GroundsPage.tsx`)
   - Location discovery panel with explanation, user-initiated locate/refresh, requesting/error/ready states, detected city/locality, reverse-geocode failure warning, radius filter, clear-location action, and manual city selection (from real registered cities). Selecting manual city clears location mode/coordinates and filters actual grounds.
   - Batch comparison over all loaded grounds (max 10 per request, avoiding single-item remainder) so nearby cards retain scores wherever they appear in the list; partial batch failure remains a visible warning.
   - Distance calculation/filtering/sorting; exclude invalid-coordinate grounds and show count note.
   - Nearby mode fetches practice windows for obtained grounds and displays recommended best window or explicit unavailable/failure; cards show distance, score, observed AQI + observed timestamp/status, modelled forecast + freshness/fetched timestamp/source, confidence, and practice window.
   - Radius empty state with "Expand to N km" action; preserve existing no-grounds/no-filter-matches states and all filters/search/compare links.

4. **Tests**
   - Geo utility unit tests: known Haversine distance, invalid/missing coordinates, rounding/formatting.
   - Location service tests: success; permission denied; timeout; unavailable/unsupported/insecure; invalid returned coordinates; reverse-geocode success using rounded coords; HTTP/network/invalid/empty reverse-geocode failure; no city assumption.
   - Grounds page location tests: explanation and no auto-request; grant + detected city + sorted nearby distances + practice window/freshness/confidence; denied/timeout; reverse-geocode failure without assumed city; radius 5/10/25/50 filtering/expansion; grounds without coordinates excluded; no nearby grounds; manual city selection clears location; refresh location; no coordinate persistence in browser storage.
   - Existing `groundsPage.test.tsx` regression tests preserved (mock gains practice-windows export if import requires it).

5. **Documentation / verification**
   - Write `LOCATION_DISCOVERY_IMPLEMENTATION_REPORT.md` and `LOCATION_DISCOVERY_CODE_REVIEW.md`.
   - Run frontend `npm run test:run`, `npm run lint`, `npm run build`.
   - Run backend pytest (all tests except the known pre-existing uncollectable Phase 6.1 module, unchanged) and report honestly.
   - Confirm no backend production/infrastructure/dependency diffs and no staging/commit.

---

## 4. Acceptance criteria mapping

| Requirement | Audit finding | Planned evidence |
| --- | --- | --- |
| Explain location before permission; request only when needed; no tracking | F1, P1 | Panel copy, no geolocation call on render, only on click, no `watchPosition`. |
| Handle granted/denied/timeout/unavailable; refresh | F1 | Service error mapping + page tests + refresh test. |
| Reverse geocode city/locality; no assumption on failure; no precise coords in UI | F2, P2 | Service tests + page granted/failure tests + rounded URL assertion. |
| Actual registered grounds; Haversine; 5/10/25/50 km; sort; distance; empty/expand | F3, F7 | `geo.test.ts`, page radius/sort/no-nearby tests; no fabricate. |
| Backend no scan / preserve city search | B1–B4 | No backend code change; records/city endpoint untouched. |
| Score, observed AQI, forecast, practice windows, freshness, confidence per nearby ground | B5, F5, F6 | Batch compare + practice-window fetch + card assertions. |
| Manual city fallback; preserve existing discovery | F4, R1 | Manual city test + all existing grounds tests. |
| Privacy: no persistence, no logging, no auth coupling | P1–P6 | Storage assertion, no writes/logs, auth untouched. |
| Tests/lint/build/docs/no stage/no commit | Section 3 | Verification commands + docs + `git status` boundary checks. |

---

## 5. Risks and limitations acknowledged before implementation

1. **Third-party reverse-geocoding dependency:** BigDataCloud availability/rate limits can fail. The UI must degrade to coordinates-only nearby results with explicit "City could not be detected" and manual city selection; never assume Bengaluru or another city.
2. **Client-side registry filtering:** appropriate for current no-pagination `GET /grounds` and avoids backend/infrastructure changes; not a scalable geospatial index.
3. **Browser API availability:** jsdom tests mock `navigator.geolocation`; real browser permission prompts cannot be exercised in automated tests. Manual browser QA remains recommended.
4. **Environment HTTPS:** browser geolocation requires a secure context; tests verify the guard where possible, and deployment must remain HTTPS.
5. **Known pre-existing backend test:** `backend/tests/test_dynamodb_history_filter_pagination.py` remains uncollectable from Phase 6.1 and will not be modified; backend test runs will document its exclusion.

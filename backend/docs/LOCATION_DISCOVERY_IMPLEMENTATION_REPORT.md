# Phase 6.3.2 — Location-Based Ground Discovery Implementation Report

**Project:** VAYORA (Clear Air Window)  
**Date:** 2026-12-18  
**Scope:** Frontend location permission UX, reverse geocoding, client-side nearby ground discovery, radius filtering/sorting, nearby environmental intelligence, privacy controls, tests, and verification.  
**Constraint status:** No AWS deployment, no infrastructure change, no DynamoDB schema/GSI change, no backend production code/API contract change, no Cognito/auth change, no dependency changes, no fabricated ground data, no staging/commit, and Phase 6.4 untouched.

---

## 1. Implementation summary

Implemented automatic/opt-in location-based ground discovery on the existing **Grounds** page using the existing registered-ground API and intelligence endpoints. Browser geolocation and city detection are activated only by an explicit **Use my location** action after an on-page privacy explanation; no location call occurs on render, no background tracking exists, and coordinates are never persisted.

### Source changes

| File | Change |
| --- | --- |
| `frontend/src/utils/geo.ts` | **New.** Coordinate validation (`isValidCoordinates`, `requireValidCoordinates`), Haversine distance (`haversineKm`, Earth radius 6371.0088 km), 3-decimal coordinate rounding for reverse geocoding, distance formatting, and search radii `[5, 10, 25, 50]` km. |
| `frontend/src/services/locationDiscovery.ts` | **New.** `requestCurrentLocation` wraps `navigator.geolocation.getCurrentPosition` with support/secure-context checks, one-shot fix, no `watchPosition`, validation, and typed errors for denied/timeout/unavailable/invalid/unsupported/insecure. `reverseGeocode` calls BigDataCloud client reverse-geocode over HTTPS with rounded coordinates, `AbortController` timeout, response validation, and explicit `ReverseGeocodeError` on failure; never assumes a city. |
| `frontend/src/pages/GroundsPage.tsx` | **Modified.** Added location discovery panel (explanation, locate/refresh/clear, requesting/error/ready states, detected city/locality/region, city-detection failure warning, radius control, manual city search, privacy note); distance calculation/filter/sort; invalid-coordinate exclusion note; radius empty state with expand action; batch comparison over all grounds; nearby practice-window loading per ground; nearby card distance, full score label, observed/forecast freshness + source/timestamps, next forecast-slot conditions, practice window, confidence. Existing search/filter/sort/card/compare behavior preserved. |
| `frontend/src/test/geo.test.ts` | **New.** Coordinate validation, Haversine known distances, invalid input rejection, rounding, formatting, radii. |
| `frontend/src/test/locationDiscovery.test.ts` | **New.** Granted/denied/timeout/unavailable/unsupported/insecure/invalid geolocation; rounded reverse-geocode request, locality fallback, HTTP/network/empty response/invalid-coordinate failures; no city assumption. |
| `frontend/src/test/groundsLocation.test.tsx` | **New.** Grounds-page location panel tests: no auto permission request, granted flow + detected city + distance sort + enrichment, denied + manual fallback, timeout, reverse-geocode failure, 5/10/25/50 km filtering + direction sort, no-nearby + radius expansion + invalid coordinates, manual city clearing location, refresh location, privacy storage assertions. |
| `frontend/src/test/groundsPage.test.tsx` | **Updated.** Added `fetchPracticeWindows` mock export for the new page import and a regression test for batched comparisons on 11 grounds. Existing 9 discovery tests preserved. |

### Backend/API decision and contract

**No backend production or API contract change was made.**

- Existing `GET /grounds` already returns all registered grounds with validated `latitude`/`longitude` (no pagination) and preserves `?city=...` filtering.
- `GET /grounds/compare`, `GET /air-quality/{ground_id}`, and `GET /practice-windows/{ground_id}` are reused unchanged for environmental intelligence.
- No DynamoDB `Scan` was introduced; existing DynamoDB repository remains Query-only on `city-index` / `all-grounds-index`.
- No geographic GSI/schema/infrastructure was added. Client-side filtering is documented as appropriate at current registry scale; a future backend nearby endpoint would require a geographic index design outside this phase's constraints.

---

## 2. Detailed behavior and privacy

### 2.1 Browser geolocation

- **User-initiated only:** `requestCurrentLocation` is called only from **Use my location**, **Try location again**, or **Refresh location**. There is no mount-time request, interval, or `watchPosition`.
- **Explanation before permission:** the location panel states that access is requested only on choice, used to find registered grounds in the selected radius and detect city, not tracked or stored in the browser, and that city detection uses rounded coordinates.
- **Options:** `getCurrentPosition` with `enableHighAccuracy: false`, `timeout: 10000 ms`, `maximumAge: 0`.
- **Errors:** permission denied (`code 1`), timeout (`code 3`), unavailable (`code 2`/other), unsupported browser, insecure context (`window.isSecureContext === false`), and invalid device coordinates all render explicit messages with retry and manual city fallback.
- **Refresh:** re-requests one fresh fix, invalidates stale in-flight request results using a request id, recalculates distances/sort, re-detects city, and refetches nearby practice windows as needed.
- **No tracking/logging:** no `watchPosition`, no console logging of coordinates/errors, no analytics.

### 2.2 Reverse geocoding / city detection

- Provider: BigDataCloud client reverse-geocode endpoint (`https://api.bigdatacloud.net/data/reverse-geocode-client`) over HTTPS, no API key, `Accept: application/json`, `referrerPolicy: "no-referrer"`, 8 s abort timeout.
- **Coordinate minimization:** transmits only `latitude`/`longitude` rounded to 3 decimal places (~110 m), not raw geolocation precision. Tests assert raw coordinates do not appear in the request URL.
- **Response validation:** prefers `city`, falls back to provider-returned `locality` only; records locality/region/country separately. Blank/missing city/locality, non-OK HTTP, network failure, and invalid payload throw explicit errors.
- **No assumed city:** on failure, UI shows **City not detected** with an explanation, keeps nearby results based on coordinates, and offers manual city selection. It never defaults to Bengaluru or a ground's city as the detected city.
- **Display:** shows `Detected city: <city> · <locality>, <region>` when available. Precise coordinates are never rendered in the UI.

### 2.3 Nearby search, distance, radii, and sorting

- All registered grounds come from `fetchGrounds()`; no records/coordinates are invented.
- Each ground is defensively checked with `isValidCoordinates` (finite and within lat/lon ranges). Invalid/missing-coordinate grounds are excluded from nearby results and an explicit warning reports the count.
- Distances use Haversine (`R = 6371.0088 km`) from the user's current coordinates to the ground's registered coordinates.
- Radius options: **5, 10, 25, 50 km**; default 10 km. Radius control updates the nearby set and result count immediately.
- In location mode, default sort is **distance ascending**, with an added `Sort: distance` option; sort direction toggle still works. Existing name/city/score sorts and unavailable-last behavior are preserved.
- Cards show distance (`X.X km away`) only when location mode has valid coordinates.
- Empty states:
  - no grounds within current radius → **No registered grounds within N km** (with invalid-coordinate count when applicable) and **Expand to N km** action until 50 km;
  - no filter match → existing **No grounds match your filters** and clear action;
  - no registered grounds at all → existing **No grounds registered yet**.
- Manual city search selects from actual registered cities; choosing a city clears location mode/coordinates/detected place, resets sort to name, and filters actual grounds. Acquiring location again resets the city filter to `All` so previous manual filtering does not hide nearby grounds.

### 2.4 Nearby environmental intelligence

For each ground card in location mode:

| Data | Display/handling |
| --- | --- |
| Ground Intelligence Score | Visible **Ground Intelligence Score** label; value through existing compare response; missing/unavailable shown as **Unavailable** (never zero). Comparison now batches all grounds (max 10/request, avoiding a trailing 1-ground request) and merges partial successes; compare failure warning remains explicit. |
| Observed CPCB AQI | Value/status, observed timestamp, source; separate labeled **Observed CPCB AQI** row; unavailable remains **Unavailable**. Never mixed with forecast. |
| Modelled forecast | Slot count/freshness, next usable forecast slot PM2.5/PM10 values (with timestamp), fetched timestamp, and source; unavailable remains **Unavailable**. |
| Recommended practice window | `fetchPracticeWindows` per ground within radius; shows best window, score, confidence; loading shows **Loading...**; API failure shows **Unavailable (load failed)**; no window shows **Unavailable**. |
| Confidence | Ground score confidence level, or `unavailable` with missing score. |
| Data freshness | Observed status/timestamp/source; forecast stale/fresh status/fetched timestamp/source. |

Out-of-range/unavailable values remain explicit and never rendered as zero. Observed AQI and modelled forecast remain separate rows.

### 2.5 Privacy and security controls

- Raw coordinates are held only in component state for the active page; no `localStorage`/`sessionStorage`/cookie writes. Tests assert storage remains empty after location flow.
- No precise coordinates in UI, URL, logs, or API requests (nearby filtering is local).
- Reverse-geocoding provider receives only rounded coordinates.
- Selecting a manual city, clearing location, or unmounting discards coordinates/detected place state and invalidates in-flight request ids.
- Geolocation is not used for authentication/authorization; Cognito/backend auth unchanged.
- Insecure-context check blocks geolocation outside secure contexts; reverse-geocode endpoint is HTTPS.

---

## 3. Tests and verification

### Added/updated automated coverage

- `geo.test.ts`: coordinate validity/bounds/type, Haversine known distances (~111.195 km per equatorial degree; Bengaluru–Chennai range), invalid-coordinate throws, rounding, distance formatting, radii.
- `locationDiscovery.test.ts`: permission granted one-shot (no watchPosition), denied, timeout, unavailable, unsupported, insecure, invalid returned coordinates; reverse-geocode rounded URL/no raw precision, locality fallback, HTTP failure, network failure, empty response, invalid coordinates; all failure paths reject without returning a city.
- `groundsLocation.test.tsx`: 9 tests covering the required UX/error/privacy flows listed above.
- `groundsPage.test.tsx`: existing 9 discovery/regression tests preserved plus 11-ground compare batching test.

### Verification results

| Check | Command | Result |
| --- | --- | --- |
| Frontend tests | `npm run test:run` in `frontend/` | **21 test files / 153 tests passed** (baseline before phase: 18 files / 125 tests) |
| Frontend lint | `npm run lint` in `frontend/` | **Clean** (oxlint) |
| Frontend production build | `npm run build` in `frontend/` | **Passed** (`tsc -b && vite build`, 2868 modules transformed) |
| Backend tests | `..\.venv\Scripts\python.exe -m pytest --ignore=tests/test_dynamodb_history_filter_pagination.py -q` in `backend/` | **358 passed, 1 warning** (Starlette/httpx deprecation warning) |
| Backend/API/infrastructure diff | `git diff --stat -- backend/infrastructure/template.yaml backend/app backend/tests` | **Empty** |
| Dependency diff | `git diff --stat -- frontend/package.json frontend/package-lock.json` | **Empty** |

**Backend environment note:** `backend/.venv` lacks the test-only `moto` package (collection errors for `test_dynamodb_repository.py` and `test_practice_sessions_dynamodb.py`). The existing workspace root `.venv` already contains `moto 5.2.7` and ran the suite successfully; no packages were installed or dependency files changed. The known pre-existing uncollectable Phase 6.1 module `backend/tests/test_dynamodb_history_filter_pagination.py` was excluded unchanged.

---

## 4. Requirement traceability

| Requirement | Implementation evidence |
| --- | --- |
| Browser Geolocation API; permission only when needed; explanation; denied/timeout/unavailable; refresh; no silent tracking | `services/locationDiscovery.ts`, `pages/GroundsPage.tsx` panel, `locationDiscovery.test.ts`, `groundsLocation.test.tsx`. |
| City detection via reliable reverse-geocoding provider; display city; manual city; no assumed city on failure; no precise coordinates UI | `reverseGeocode` + panel copy/error states + tests; 3-decimal rounding assertion; no coordinate render test. |
| Nearby search with actual registered grounds; Haversine; distance sort; 5/10/25/50 km; distance on cards; manual city; no-nearby + expand; no fabrication | `utils/geo.ts`, `GroundsPage.tsx`, `geo.test.ts`, `groundsLocation.test.tsx`; backend unchanged. |
| Backend inspection; only modify if required; no Scan; preserve city search | Audit documents no change required; existing `/grounds` untouched; backend tests pass; empty backend diff. |
| Ground score, observed AQI, forecast conditions, practice windows, freshness, confidence; separation; missing never zero | Card rows + batch compare + practice-window fetch + tests; no zero fallback. |
| UX: detected city/nearby grounds, explanation, manual selection, refresh, distance sort/radius filters, mobile responsiveness, preserve discovery/compare | Responsive flex-wrap/grid panel/cards; existing tests pass + new tests. |
| Privacy/security: permission-based; minimal third-party transmission; no logs; no persistence; no auth coupling; HTTPS; manual fallback | Rounding + state-only coords + no storage/logging + secure-context check + unchanged auth + manual city fallback; storage assertion test. |
| Testing list | All 10 requested test categories mapped to unit/component tests; frontend/backend/lint/build run. |
| Constraints and deliverables | No backend/infra/dependency edits; docs created; no stage/commit; Phase 6.4 untouched. |

---

## 5. Residual limitations

1. **Third-party reverse geocoding:** BigDataCloud is called directly from the browser over HTTPS. Provider outages, rate limits, or empty results show **City not detected** and require manual city selection; no backend proxy or API-key configuration was added. The provider receives rounded coordinates and the user's network request metadata.
2. **Client-side registry filtering:** all registered grounds are fetched via existing `GET /grounds` and filtered in the browser. Suitable for current no-pagination/small registry scale; not a scalable geospatial index. A future backend nearby endpoint would need a geographic index/schema decision outside this phase's no-infrastructure-change constraint.
3. **Per-nearby practice-window requests:** each nearby ground triggers one practice-window request (in parallel) to satisfy per-ground recommended windows. Larger registries/radii would need backend aggregation/batching in a future phase.
4. **Automated browser verification:** geolocation/reverse-geocode/API calls are mocked in jsdom; real browser permission prompts, real device GPS, real provider latency, and screen-reader/mobile usability were not manually exercised. Manual browser QA on HTTPS remains recommended before deployment.
5. **User-initiated permission:** to honor "request only when needed" and explain before prompting, geolocation is not auto-triggered on page render; the page prominently offers **Use my location**. This is a deliberate privacy/UX interpretation.
6. **Known pre-existing backend test:** `backend/tests/test_dynamodb_history_filter_pagination.py` remains uncollectable from Phase 6.1 and untouched; backend test run excluded it.

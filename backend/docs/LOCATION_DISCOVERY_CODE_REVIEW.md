# Phase 6.3.2 — Location-Based Ground Discovery Code Review & Closure

**Project:** VAYORA (Clear Air Window)  
**Date:** 2026-12-18  
**Scope reviewed:** New frontend geo utilities, location/reverse-geocoding service, Grounds page changes, new/updated frontend tests, and `backend/docs/LOCATION_DISCOVERY_AUDIT.md` plus implementation report.  
**Review mode:** Implementation self-review and local verification (not a separate external-agent review). Changes remain uncommitted/unstaged.

---

## 1. Review summary

- **Disposition:** **APPROVED WITH REMAINING LIMITATIONS**.
- **Backend:** intentionally unchanged; existing `GET /grounds` and repository already provide validated registered coordinates via Query-only access, preserving city search and avoiding DynamoDB `Scan`/infrastructure changes.
- **Privacy:** geolocation is explicitly user-initiated, one-shot, never watched/logged/persisted, not used for auth; reverse geocoding uses 3-decimal rounded coordinates; precise coordinates are not rendered or sent to the registered-ground API.
- **Correctness:** Haversine distances, 5/10/25/50 km radii, distance sorting, invalid-coordinate exclusion, detected city/locality, manual city fallback, refresh, nearby practice-window enrichment, and batched compare coverage verified by tests.
- **Verification after final edits:** frontend **21 files / 153 tests passed**; `npm run lint` clean; `npm run build` passed (2868 modules); backend **358 passed** excluding the known pre-existing uncollectable Phase 6.1 module.
- **Findings found during self-review and fixed:** two product improvements (reset manual city filter when locating; show explicit next forecast-slot conditions) and two test/coverage fixes (nested detected-city matcher; >10-ground compare batching coverage). No unresolved correctness/privacy defects found.

---

## 2. Requirement closure matrix

| Requirement | Status | Evidence / notes |
| --- | --- | --- |
| Browser Geolocation API; permission only when needed | **Closed** | `requestCurrentLocation` uses one `getCurrentPosition`; only called on explicit Use/Try/Refresh actions; no mount request or `watchPosition`. |
| Explain why location is requested | **Closed** | Location panel explains radius discovery, city detection, no tracking/storage, rounded coordinates before the button. Test verifies explanation/no auto call. |
| Handle denied, timeout, unavailable | **Closed** | Typed error mapping with explicit copy + retry + manual city fallback; tested in service and page tests. |
| Refresh-location action | **Closed** | Refresh re-requests location, invalidates stale responses, updates city/distances/results; page test verifies second call and Mumbai result. |
| Never silently track; no precise persistence | **Closed** | No watch/interval/log; raw coords only in component state; clear/manual selection discards; storage emptiness asserted. |
| Resolve coords to city/locality via reliable provider | **Closed** | HTTPS BigDataCloud reverse-geocode integration with timeout/validation; city/locality/region displayed. |
| Manual city selection; no assumed city on geocode failure | **Closed** | Manual city select from actual registered cities; failure shows **City not detected** and keeps coordinate-based nearby results; no fallback city; tests cover. |
| Do not expose precise coords in UI | **Closed** | No coordinate render; tests assert raw coords absent. |
| Actual registered grounds/coordinates; no fabrication | **Closed** | Uses `fetchGrounds`; all values from registered records/API; invalid coords excluded with count note. |
| Haversine calculation; distance sorting | **Closed** | Pure `haversineKm` unit-tested; location mode defaults to distance ascending; sort direction toggles; tests verify ordering. |
| Radii 5/10/25/50 km; radius filters; expand option | **Closed** | Select control and empty-state next-radius expansion; page test covers 5/10/25/50 and 10→25→50 expansion. |
| Ground cards show distance | **Closed** | `X.X km away` rendered only in location mode with finite distance; tested. |
| Empty state when no nearby grounds | **Closed** | Radius-specific empty state with invalid-coordinate count and expand action; tested with far/invalid grounds. |
| Grounds without coordinates handled | **Closed** | Non-finite/out-of-range excluded from nearby base and warning count shown; service/geo/page tests cover. |
| Backend inspect/optional change; no Scan; preserve city search | **Closed** | No backend code change; audit documents existing Query-only repository and no geo index; backend suite passes; empty backend diff. API contract unchanged. |
| Ground Intelligence Score per nearby ground | **Closed** | Visible score label/badge from compare; unavailable rendered as **Unavailable**; all-ground batch compare merges scores. 11-ground batching test passes. |
| Latest observed AQI separate from forecast | **Closed** | Separate rows with value/status/observed timestamp/source; missing remains **Unavailable**, never zero. |
| Forecast conditions + freshness | **Closed** | Shows slot count/freshness, next usable PM2.5/PM10 slot with timestamp, fetched timestamp/source; stale/unavailable explicit. |
| Recommended practice windows + freshness/confidence | **Closed** | Nearby grounds fetch practice windows; best window/score/confidence; loading/failure/no-window explicit; card also shows observed/forecast freshness and score confidence. |
| Detected city and nearby grounds UX; manual location; refresh; filters/sort; mobile | **Closed** | Responsive panel/cards, flex-wrap controls, grid breakpoints; existing discovery/filter/sort/compare preserved. |
| No auth coupling; HTTPS; privacy | **Closed** | Auth code untouched; secure-context guard; HTTPS provider; rounded third-party coords; no logging/persistence. |
| Tests for all listed scenarios + existing regression | **Closed** | `geo.test.ts`, `locationDiscovery.test.ts`, `groundsLocation.test.tsx`, `groundsPage.test.tsx` cover all listed categories and existing 9 Grounds tests still pass. |
| No AWS deploy/infra redesign/fake data/weakened tests | **Closed** | No deploy/AWS access; no infra/schema changes; no fabricated records; existing tests preserved; new assertions added. |
| No staging/commit; Phase 6.4 untouched | **Closed** | Working tree only; no git add/commit; no Phase 6.4 files touched. |

---

## 3. Self-review findings and resolutions

| ID | Severity | Location | Finding | Resolution | Status |
| --- | --- | --- | --- | --- | --- |
| R-1 | Medium | `frontend/src/pages/GroundsPage.tsx` | After a user manually selected a city and then clicked **Use my location**, the retained city filter could hide grounds near the new location and show an unexpected empty nearby result. | On successful location acquisition, reset city filter to `All` before rendering nearby results. Extended manual-city test to locate again and verify city filter `All` + nearby grounds. | **Fixed / verified** |
| R-2 | Low | `frontend/src/pages/GroundsPage.tsx` | Nearby forecast row showed slot count/freshness/source but not concrete forecast pollutant conditions as requested. | Added next usable forecast slot PM2.5/PM10 values with timestamp and source; missing values use existing `—` formatter, not zero. Added card assertion. | **Fixed / verified** |
| R-3 | Low | `frontend/src/test/groundsPage.test.tsx` | Compare batching over >10 registered grounds (new behavior needed for nearby score coverage) was unverified. | Added 11-ground test asserting max-10 chunking produces `[9, 2]` (no trailing single id) and merged scores render. | **Fixed / verified** |
| R-4 | Low | `frontend/src/test/groundsLocation.test.tsx` | Detected-city text is split across a nested label span and text node, so initial test matcher selected only the label and failed spuriously. | Updated tests to assert the containing paragraph’s full text; product markup unchanged. | **Fixed / verified** |

No High/Critical privacy, correctness, or data-authenticity defects remained after review.

---

## 4. Verification results

| Check | Method | Result |
| --- | --- | --- |
| Frontend tests | `npm run test:run` in `frontend/` | **21 files / 153 tests passed** (prior baseline 18/125; 28 added tests) |
| Frontend lint | `npm run lint` in `frontend/` | **Clean** |
| Frontend build | `npm run build` in `frontend/` | **Passed** (`tsc -b && vite build`, 2868 modules) |
| Backend tests | `..\.venv\Scripts\python.exe -m pytest --ignore=tests/test_dynamodb_history_filter_pagination.py -q` in `backend/` | **358 passed, 1 warning** |
| Backend/infra/test diff | `git diff --stat -- backend/infrastructure/template.yaml backend/app backend/tests` | **Empty** |
| Dependency diff | `git diff --stat -- frontend/package.json frontend/package-lock.json` | **Empty** |
| Working tree | `git status --short` | Frontend source/tests and docs only; all uncommitted/unstaged |
| Reverse-geocode raw precision check | Unit test inspects fetch URL/init | Raw `12.971649,77.594612` absent; rounded `12.972,77.595` used; `no-referrer`; HTTPS endpoint |
| Storage privacy check | Page test after location flow | `localStorage`/`sessionStorage` each length 0 |

**Backend environment note:** first backend pytest attempt with `backend/.venv` failed collection because that venv lacks test-only `moto`; reran with existing workspace root `.venv` (contains `moto 5.2.7`) with no dependency changes/installations. Warning is a Starlette/httpx deprecation warning unrelated to phase changes.

---

## 5. Constraint compliance confirmation

- **No backend production/API change:** `routes.py`, services, repository, models, and tests untouched; API contract for `/grounds`, `/grounds/compare`, `/air-quality`, `/practice-windows` unchanged.
- **No infrastructure/schema change:** `backend/infrastructure/template.yaml` untouched; no GSI/attribute changes; no DynamoDB Scan.
- **No AWS access/deployment:** no AWS calls/live data used; no deployment performed.
- **No dependency changes:** `package.json`/lockfile and backend requirements unchanged.
- **No fabricated data:** nearby/discovery values derive from existing registered grounds and existing endpoints; invalid/missing coordinates/data excluded or shown unavailable, never zero or invented; detected city only from provider response, otherwise explicit failure.
- **Auth preserved:** Cognito/protected-route behavior and backend authorization unchanged.
- **Existing behavior preserved:** search/filter/sort, compare links/failure isolation, observed/forecast separation, stale/unavailable/confidence metadata, practice-session/auth tests remain green.
- **No staging/commit; Phase 6.4 untouched:** working tree only; no `git add`/commit; no Phase 6.4 work.
- **Deliverables:** `LOCATION_DISCOVERY_AUDIT.md` (pre-implementation), `LOCATION_DISCOVERY_IMPLEMENTATION_REPORT.md`, `LOCATION_DISCOVERY_CODE_REVIEW.md`.

---

## 6. Residual limitations

1. **No live browser/device/provider verification:** geolocation and reverse geocoding are mocked in jsdom; real browser permission prompts/GPS, BigDataCloud availability/latency/rate limits, and mobile/screen-reader behavior require manual QA over HTTPS before deployment.
2. **Third-party provider exposure:** BigDataCloud receives rounded coordinates (~110 m) and network request metadata directly from the browser. No backend proxy/API key was introduced; provider failure degrades to coordinates-only nearby results with manual city search and no assumed city.
3. **Client-side registry filtering:** `GET /grounds` is unpaginated and all grounds are filtered in-browser. Appropriate at current registry size; not a scalable geospatial index. Future large-scale support needs a backend nearby contract + geographic index decision outside this phase's infrastructure constraint.
4. **Per-ground practice-window requests:** each in-radius nearby ground triggers one practice-window request (parallel `Promise.allSettled`). Works at current scale; larger result sets would benefit from backend aggregation/batching in a future phase.
5. **Permission prompt timing:** geolocation is user-initiated via **Use my location** rather than automatically prompting on page render, to satisfy "request only when needed" and explain before prompting. This is a deliberate privacy/UX interpretation; pending manual browser QA.
6. **Known pre-existing backend test:** `backend/tests/test_dynamodb_history_filter_pagination.py` remains uncollectable from Phase 6.1 and untouched; backend test run excluded it and documented the exclusion.

---

**Final verdict:** **APPROVED WITH REMAINING LIMITATIONS** — Phase 6.3.2 is implemented and locally verified; remaining limitations are the documented provider/browser-manual-QA and client-side-scale constraints. All changes remain uncommitted/unstaged for user review.

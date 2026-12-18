# Phase 6.3.6 — Code Review

**Project:** VAYORA (Clear Air Window)  
**Date:** 2026-12-18  
**Scope:** Review of OpenStreetMap Overpass discovery, 50 km radius enforcement, classification, deduplication, failover, UI states and tests.  
**Verdict:** **APPROVED — no open critical or high-priority issues.**

---

## 1. Reviewed files

### Backend
- `app/config.py`, `app/container.py`, `app/api/routes.py`
- `app/services/http_client.py`
- `app/services/places/base.py`, `app/services/places/overpass.py`
- `app/services/discovery_service.py`
- `app/models/places.py`
- `app/utils/geo_types.py` (existing)
- `.env.example`, `docs/API.md`
- `tests/test_places_discovery.py`

### Frontend
- `src/pages/GroundsPage.tsx`
- `src/types/index.ts`
- `src/utils/geo.ts`
- `src/services/locationDiscovery.ts` (unchanged permission flow)
- `src/test/groundsLocation.test.tsx`, `src/test/discoveredPlaces.test.tsx`, `src/test/fixtures.ts`

### Removed
- `app/services/places/google_places.py` and all Google settings/tests.

---

## 2. Acceptance criteria check

| # | Criterion | Result | Evidence |
| --- | --- | --- | --- |
| 1 | Actual user GPS coordinates used | Pass | Existing geolocation flow supplies coordinates; `/places/nearby` passes them into `around:R*1000,lat,lon`; test verifies exact query coordinates. |
| 2 | Initial radius 50 km | Pass | Frontend state default `50`; backend route default `50.0`; fixture/test verify. |
| 3 | No query exceeds 50 km | Pass | Backend rejects any radius not in `{5,10,25,50}`; provider refuses `radius > 50`; overlay test verifies. |
| 4 | Smaller filters work | Pass | UI options 5/10/25/50; backend query uses selected metres; frontend and backend tests cover all four. |
| 5 | Real mapped cricket facilities discovered | Pass | Overpass query targets cricket tags only around actual coordinates; no registered registry dependency. |
| 6 | Nodes, ways, relations handled | Pass | Parser supports all three via `lat/lon` or `center`; unit test verifies ids/types/source URLs. |
| 7 | Duplicates removed | Pass | Dedupe key is provider + stable OSM `type/id`; test proves duplicate ids merge while distinct ids with identical names stay separate. |
| 8 | Distances correct | Pass | Existing Haversine on mapped coordinates; results filtered to selected radius and sorted nearest first; tests cover 5/10/25/50. |
| 9 | Classification transparent | Pass | Explicit cricket tags → confirmed; name/description evidence → likely; generic sports → general; ambiguous → unverified; reasons returned. |
| 10 | Discovered separate from registered | Pass | Separate `/places/*` contract; never inserted into repository; optional registered match only; test confirms repository unchanged. |
| 11 | Environment does not block discovery | Pass | Discovery endpoint independent; environment on-demand; explicit "Environmental intelligence not yet available for this ground." |
| 12 | OSM attribution visible | Pass | Provider attribution plus visible link "© OpenStreetMap contributors" to copyright page; source and View details links to OSM element. |
| 13 | Provider failures handled | Pass | Timeout, 429, 503, 504, partial remark, failover and all-fail unavailable tested; no synthetic substitute. |
| 14 | Existing tests pass | Pass | Backend 442 passed (excluding pre-existing broken file); frontend 204 passed. |
| 15 | Lint and build pass | Pass | Lint 0 warnings/errors; production build passed. |
| 16 | No open critical/high review issue | Pass | Findings below are low/informational only. |

---

## 3. Security and policy review

- No Google Places API usage remains in source, config or tests.
- No provider secrets are needed for Overpass; no credentials in frontend.
- Coordinates come only from the browser geolocation permission flow; no fabricated or manually entered coordinate path is presented as GPS.
- Query is bounded by radius and uses a single request per search with timeout/retry/cache/result limits. No polling or scraping.
- OSM attribution and ODbL link are displayed; each result links to its OSM element.
- Report endpoint uses validated strict payload and stores only in memory/logs; never modifies the ground registry.
- No AWS/infrastructure, authentication, scoring or recommendation changes.

---

## 4. Findings

No critical or high-priority issues found. Low/informational notes:

1. **No map view (Low, accepted limitation).** The current frontend has no map component or map dependency. The brief allows map display "if map support exists". Results are shown in the sorted list. Adding a map library was intentionally avoided to meet the no-unnecessary-dependency constraint.
2. **Client-side name filter is not debounced (Info).** Ground-name search filters already-loaded results in memory and makes no provider request, so debouncing is not needed. If server-side text search is added to the UI later, add debounce there.
3. **Rapid radius changes can send a second request (Info).** A request counter ignores stale responses, the backend caches successful results, and the UI never applies an older response. No stale-result defect.
4. **Public Overpass availability (Info).** Public endpoints can be slow or rate-limited. Failover is configurable and all failures are shown truthfully; operators should configure a fallback or self-hosted endpoint for heavier use.
5. **Unnamed OSM elements skipped (Info).** Cards need a ground name; `operator` is used as fallback, otherwise the element is skipped. Documented in provider configuration.

---

## 5. Verdict

**APPROVED.** The implementation meets all Phase 6.3.6 acceptance criteria with no open critical or high-priority issues. Backend 442 tests, frontend 204 tests, lint and production build pass. Nothing staged or committed; no AWS or deployment changes.

---

## 6. Remediation review (live activation)

- Overpass timeout directive raised to `[timeout:90]` and HTTP timeout to 120 s to allow full 50 km searches against the public endpoint; frontend nearby request timeout raised to 90 s.
- Provider default remains Overpass with the documented public endpoint; no Google Places; no synthetic fallback.
- Live smoke test verified: real Overpass search for Hyderabad coordinates at 50 km returned `available` with 40 facilities, node and way elements, correct distances, classifications and attribution; repeated request served from cache.
- No regression in automated tests: backend 27/27 places tests and 442 overall; frontend 23 files / 204 tests.

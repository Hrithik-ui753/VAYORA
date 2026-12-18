# Phase 6.3.6 — Live Cricket Ground Discovery Audit (OpenStreetMap / Overpass)

**Project:** VAYORA (Clear Air Window)  
**Date:** 2026-12-18  
**Scope:** Pre-implementation audit of the location-permission flow, nearby discovery, radius handling, provider abstraction, classification, deduplication, environmental intelligence and tests for OpenStreetMap Overpass discovery.  
**Companion documents:** `PHASE_6_3_6_IMPLEMENTATION_REPORT.md`, `PHASE_6_3_6_CODE_REVIEW.md`, `PHASE_6_3_6_PROVIDER_CONFIGURATION.md`, `PHASE_6_3_6_VALIDATION_REPORT.md`.

---

## 1. Why registered-ground search cannot find nearby unregistered grounds

| Layer | Current behavior | Consequence |
| --- | --- | --- |
| `frontend/src/pages/GroundsPage.tsx` | On load calls `GET /grounds`, which lists only registered VAYORA grounds. Location detection filters that fixed array browser-side with Haversine. | A user in Hyderabad sees zero nearby registered grounds when the registry contains only demo Bengaluru grounds. |
| `frontend/src/services/locationDiscovery.ts` | Uses `navigator.geolocation.getCurrentPosition` once on user action. Denied/timeout/invalid errors are explicit; no watch or storage. | Correct flow, preserved in this phase. |
| `frontend/src/utils/geo.ts` | `SEARCH_RADII_KM = [5, 10, 25, 50]`, Haversine helper and coordinate validation exist. | Reused for distance and radius validation. |
| `GET /grounds` and repository | Only returns registered ground records; there is no external provider used by default. | Unregistered real cricket facilities are invisible. |

Phase 6.3.5 added `/places/nearby`, classification and an environment endpoint, but it used Google Places as the primary provider, defaulted to a 10 km radius, left Overpass disabled unless explicitly configured, used broad Overpass queries, and merged results by similar names.

---

## 2. Findings to correct in Phase 6.3.6

| # | Finding | Required change |
| --- | --- | --- |
| 1 | Google Places is the primary provider and is still selectable. | Remove Google Places usage. OpenStreetMap Overpass is the primary and only external provider. |
| 2 | Overpass endpoint is disabled by default (`OVERPASS_BASE_URL` empty). | Default primary endpoint `https://overpass-api.de/api/interpreter`; configurable endpoint plus configurable fallback endpoint for failover. |
| 3 | Frontend default radius is 10 km. | Default and initial search radius must be 50 km. Optional smaller filters: 5, 10, 25 km. |
| 4 | Backend `/places/nearby` default radius is 10 km and error text allows only exact values. | Default 50 km; reject any radius outside `{5, 10, 25, 50}`; never exceed 50 km. Provider clamps/refuses > 50 km. |
| 5 | Overpass query includes all `leisure=pitch` and all `leisure/amenity=sports_centre` without cricket evidence. | Query cricket evidence only: `sport` containing cricket, cricket-specific pitch/stadium, sports centres/clubs with cricket sport tags, and named cricket facilities with facility tags. |
| 6 | Overpass parser does not expose OSM element type/id separately and ignores relation center/type consistently. | Handle `node`, `way`, `relation` with `lat/lon` or `center`; skip missing/invalid coordinates; record OSM type/id. |
| 7 | Classification treats any text containing "cricket" as confirmed. | Confirmed only with explicit cricket tags (`sport=cricket`, `cricket=yes`, cricket pitch/stadium sport tags). Name/description cricket evidence is `likely_cricket`. Generic sports tags stay `general_sports`. Ambiguous stays `unverified`. |
| 8 | Deduplication merges different providers with similar names within 150 m. | Deduplicate only by stable OSM identifier (`node/id`, `way/id`, `relation/id`); never merge distinct grounds because names are similar. |
| 9 | No endpoint failover. | Try primary endpoint, then configured fallback on timeout/429/5xx/network failure; report explicit unavailable if all fail. |
| 10 | Empty-state text does not match required message; attribution link to copyright page is absent. | Show "No mapped cricket grounds found within 50 km. OpenStreetMap coverage may be incomplete." and visible link "© OpenStreetMap contributors" to https://www.openstreetmap.org/copyright. |
| 11 | Environmental unavailable text is generic. | Show "Environmental intelligence not yet available for this ground." without blocking discovery. |
| 12 | Backend tests cover Google; no tests for Overpass failover, 429/504, node/way/relation extraction, radius rejection > 50 km or stable-id-only dedupe. | Replace Google tests with Overpass-focused tests using mocked HTTP responses. |
| 13 | No map component exists in the current frontend. | Requirement says map if map support exists. No map library is present; no new dependency is added. List view is provided. Document limitation. |

---

## 3. Data and privacy constraints

- Search uses only browser-provided GPS coordinates after explicit user action.
- No fabricated or manually entered coordinates are presented as GPS results.
- Coordinates are sent only to the backend `/places/nearby` endpoint; the backend forwards coordinates in the Overpass query.
- Results are cached briefly in memory only; they are never inserted into the registered-ground repository.
- Mock providers and demo grounds remain local-development only and are still forbidden in deployed environments.

---

## 4. OpenStreetMap / Overpass policy notes

- Public Overpass endpoints have usage limits. The implementation uses one bounded query per search, request timeouts, existing bounded retry policy, in-memory result caching, duplicate-request guards and result limits. No polling or scraping is used.
- A configurable fallback endpoint is supported. Operators should confirm the chosen endpoint's usage policy.
- Attribution "© OpenStreetMap contributors" with a link to https://www.openstreetmap.org/copyright is displayed. OSM data is under the Open Database License (ODbL).
- Coverage is community-maintained and incomplete. Zero results never prove there are no cricket facilities nearby.

---

## 5. Files to change

### Backend
- `app/config.py`, `app/container.py`, `.env.example`, `docs/API.md`
- `app/services/places/overpass.py` (rewrite query, parsing, failover)
- Remove `app/services/places/google_places.py` and Google configuration/selection
- `app/services/discovery_service.py` (classification, stable-id dedupe, OSM fields, cache rules)
- `app/models/places.py` (OSM type/id fields)
- `app/api/routes.py` (default radius 50)
- `tests/test_places_discovery.py` (rewrite for Overpass requirements)

### Frontend
- `src/types/index.ts` (provider name, OSM fields, nullable station distance)
- `src/pages/GroundsPage.tsx` (50 km default, search message, exact empty state, attribution link, environment unavailable message)
- `src/test/groundsLocation.test.tsx`, `src/test/discoveredPlaces.test.tsx` (default radius, messages, attribution)
- No recommendation, scoring, authentication or AWS changes.

---

## 6. Acceptance mapping

| Criterion | Plan |
| --- | --- |
| Actual GPS coordinates used | Existing geolocation flow unchanged; `/places/nearby` receives granted coordinates and Overpass query uses them. |
| Initial radius 50 km, never > 50 km | Frontend default 50; backend default 50; reject values outside allowed set; provider refuses > 50. |
| Smaller filters 5/10/25 km | Radius select and backend validation. |
| Real mapped facilities discovered | Overpass query against `sport=cricket`, cricket pitch/stadium, cricket sports centres/clubs, named cricket facilities. |
| Nodes, ways, relations | Parser accepts all three with `lat/lon` or `center`; invalid/missing skipped. |
| Deduplication | Stable OSM `type/id` key only. |
| Distances and sorting | Existing Haversine on actual coordinates; nearest first. |
| Transparent classification | Tag-based confirmed/likely/general/unverified with reasons. |
| Separated from registered | Separate `/places/*` contract; never auto-registered; optional registered match link only. |
| Environment does not block discovery | Discovery API independent; environment checked on demand; explicit unavailable text. |
| OSM attribution | Visible attribution and copyright link. |
| Failures handled | Timeouts, 429, 504, failover, unavailable, partial remark handling, empty state without false absence claim. |
| Regression/lint/build | Full suites, lint, production build. |

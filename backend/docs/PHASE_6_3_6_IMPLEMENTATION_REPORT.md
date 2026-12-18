# Phase 6.3.6 — Live Cricket Ground Discovery (OpenStreetMap / Overpass) Implementation Report

**Project:** VAYORA (Clear Air Window)  
**Date:** 2026-12-18  
**Scope:** Replace Google Places discovery with OpenStreetMap Overpass discovery, enforce a 50 km maximum radius, improve tag-based classification and stable-id deduplication, add endpoint failover and update tests/docs.  
**Companion documents:** `PHASE_6_3_6_GROUND_DISCOVERY_AUDIT.md`, `PHASE_6_3_6_CODE_REVIEW.md`, `PHASE_6_3_6_PROVIDER_CONFIGURATION.md`, `PHASE_6_3_6_VALIDATION_REPORT.md`.

---

## 1. Summary

- OpenStreetMap Overpass is now the primary (and only) external discovery provider. Google Places code, configuration and tests were removed.
- Primary endpoint defaults to `https://overpass-api.de/api/interpreter`. The base URL is configurable and an optional fallback endpoint is used only when the primary fails.
- Maximum search radius is fixed at 50 km on both frontend and backend. The default and initial search radius is 50 km. Smaller filters are 5, 10, 25 and 50 km. Any other radius is rejected.
- The Overpass query searches only cricket evidence: `sport` containing cricket, cricket-specific pitch/stadium, sports centres/clubs with cricket sport tags, `cricket=yes`, and named cricket facilities with facility tags.
- Nodes, ways and relations are supported through `lat/lon` or `center`. Missing, invalid and null-island coordinates are excluded.
- Classification is tag-based: confirmed cricket requires explicit cricket tags; name/description evidence is likely cricket; generic sports tags stay general sports; ambiguous tags are unverified.
- Deduplication uses only stable OSM identifiers (`provider` + `type/id`). Distinct grounds are not merged by similar names.
- Facilities outside the selected radius are excluded, results are sorted nearest first with the existing Haversine helper.
- Discovered facilities remain separate from registered VAYORA grounds and are never auto-registered. Environmental intelligence remains on-demand and does not block discovery.
- Frontend shows the required 50 km searching status, exact empty state, OpenStreetMap copyright attribution link, concise ground cards with a View details action, and the required unavailable-environment message.
- Verification: backend **442 tests passed**; frontend **23 files / 204 tests passed**; lint clean; production build passed.
- No AWS/infrastructure changes, deployment, staging, commit or new dependency.

---

## 2. Backend changes

| File | Change |
| --- | --- |
| `app/config.py` | `places_provider` default `overpass` (only `none`/`overpass`); removed all Google Places settings; added `overpass_fallback_base_url`; primary endpoint default `https://overpass-api.de/api/interpreter`; timeout 25 s. |
| `app/container.py` | Removed Google provider branch; `overpass` creates `OverpassPlacesProvider`. |
| `app/services/places/google_places.py` | **Deleted**. No Google Places API usage remains. |
| `app/services/places/overpass.py` | Rewritten: bounded cricket-only query, 50 km hard limit, node/way/relation parsing, invalid/missing coordinate exclusion, configurable endpoint failover, partial `remark` handling, attribution, response validation. |
| `app/services/places/base.py` | Added optional `osm_type` and `osm_id` to candidates. |
| `app/models/places.py` | Added optional `osm_type`/`osm_id` to `DiscoveredPlace`; station distance stays nullable. |
| `app/services/discovery_service.py` | Tag-based classification, stable-id-only deduplication, radius filtering of results, max-results cap, cache only successful/partial/empty results, null station distance preserved, radius rejected outside `{5,10,25,50}`. |
| `app/api/routes.py` | `/places/nearby` default radius 50 km (maximum 50, invalid values rejected by service). |
| `app/services/http_client.py` | Removed Google-specific docstring reference. |
| `.env.example`, `docs/API.md` | Updated provider configuration, radius defaults and endpoint description. |
| `tests/test_places_discovery.py` | Rewritten: **27 tests** covering configuration, radius enforcement, query tags/coordinates, node/way/relation parsing, missing/invalid coordinates, classification, stable-id dedupe, radius filtering/sorting, empty/partial, timeout/429/504/503, failover, provider guard, no auto-registration, caching, max results, environment and demo guard. |

### 2.1 Query behavior

For radius `R` km (metres `R*1000`) around validated coordinates, one GET request sends a single Overpass `data` query with `around:R*1000,lat,lon` clauses for:

- any tag `sport` containing `cricket` (case-insensitive),
- `leisure=pitch`, `leisure=stadium`, `leisure=sports_centre`, `amenity=sports_centre`, `leisure=sports_club`, `club=sport` where `sport` contains cricket,
- `cricket` tag values `yes|true|1`,
- `name` containing cricket with leisure pitch/stadium/sports_centre/sports_club.

No generic parks or football-only pitches are requested. `out center tags;` returns node coordinates and way/relation centres.

### 2.2 Failover and errors

- Endpoint order: primary `OVERPASS_BASE_URL`, then `OVERPASS_FALLBACK_BASE_URL` when set and different.
- Timeout, HTTP 429, 5xx/504, network and HTTP errors are normalized by `JsonHttpClient` (timeout, bounded retry, backoff). After the primary fails, the fallback is tried once. A successful fallback sets a provider note; complete failure returns `provider.status = unavailable` with no places and a warning.
- Overpass `remark` responses with elements are `partial` with warning; with no elements they are `unavailable`.
- Empty successful response is `no_results`, never a fabricated ground.

---

## 3. Frontend changes

| File | Change |
| --- | --- |
| `src/pages/GroundsPage.tsx` | Default/initial radius 50 km; persistent "Searching for cricket facilities within {radius} km of your location." status; loading message; exact empty state "No mapped cricket grounds found within {radius} km. OpenStreetMap coverage may be incomplete."; visible **© OpenStreetMap contributors** link to copyright page; "Environmental intelligence not yet available for this ground."; View details link on cards; OpenStreetMap-only provider label; removed Google label. |
| `src/types/index.ts` | Provider names limited to `none`/`overpass`/`overpass_osm`; optional OSM type/id on discovered places; nullable station distance. |
| `src/utils/geo.ts` | `formatDistanceKm` accepts null/undefined and returns "Distance unavailable". |
| `src/test/fixtures.ts` | Discovery fixture uses 50 km and `overpass_osm`. |
| `src/test/groundsLocation.test.tsx` | Updated for 50 km default, radius option order (5/10/25/50), expansion flow and larger nearby result set. |
| `src/test/discoveredPlaces.test.tsx` | Updated radius/query assertions, added smaller-radius refetch checks, exact empty state, attribution copyright link, View details link and environment-unavailable message. |

Existing location-permission flow, registered-ground enrichment, scoring, ranking, practice windows, recommendations, notifications, authentication and all other pages are unchanged.

---

## 4. Constraints preserved

- No Google Places API usage.
- No search above 50 km; no silent expansion.
- No hardcoded, synthetic or fabricated grounds in production.
- Discovered places are never written to the registered-ground repository.
- Recommendation weights, Ground Intelligence Score, authentication and AWS infrastructure are unchanged.
- No new dependency; no deployment; no staging or commit.
- Existing mock providers remain local-development only and are still blocked in deployed environments by Phase 6.3.5 configuration validation.

---

## 5. Verification

| Command | Result |
| --- | --- |
| Backend: `python -m pytest --ignore=tests/test_dynamodb_history_filter_pagination.py -q` | **442 passed**, 1 existing warning |
| Frontend: `npm run test:run` | **23 files / 204 tests passed** |
| Frontend: `npm run lint` | **0 warnings, 0 errors** |
| Frontend: `npm run build` | **Passed** |

Pre-existing broken `backend/tests/test_dynamodb_history_filter_pagination.py` remains untouched and excluded.

---

## 6. Remediation addendum (live activation)

- Overpass HTTP timeout increased from 25 s to **120 s** and the Overpass query directive from `[timeout:25]` to `[timeout:90]` so a full 50 km multi-filter search can complete against the public endpoint.
- Frontend `fetchNearbyPlaces` now uses a 90 s client timeout; other requests keep the 15 s default.
- Provider is configured by default (`PLACES_PROVIDER=overpass`, primary `https://overpass-api.de/api/interpreter`); no Google Places; no synthetic production substitution.
- A live backend smoke test executed a real Overpass search for Hyderabad coordinates (17.385044, 78.486671) at radius 50 km and returned **40 facilities** with `provider.status = available`, zero warnings, node and way elements, correct Haversine distances (e.g. 2.57 km, 3.49 km, 3.79 km), classifications `confirmed_cricket` and `likely_cricket`, and OpenStreetMap attribution on every place.
- Tests remain green: backend 27/27 places tests and 442 overall (excluding the pre-existing broken file); frontend 23 files / 204 tests.

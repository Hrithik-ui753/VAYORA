# Phase 6.3.6 — Validation Report

**Project:** VAYORA (Clear Air Window)  
**Date:** 2026-12-18  
**Scope:** Automated tests, lint, production build and browser smoke check for OpenStreetMap Overpass discovery.

---

## 1. Checks run

| Check | Command | Result |
| --- | --- | --- |
| Backend full suite (excluding pre-existing broken file) | `cd backend && python -m pytest --ignore=tests/test_dynamodb_history_filter_pagination.py -q` | **442 passed**, 1 existing deprecation warning |
| Frontend full suite | `cd frontend && npm run test:run` | **23 files / 204 tests passed** |
| Frontend lint | `cd frontend && npm run lint` | **0 warnings, 0 errors** |
| Frontend production build | `cd frontend && npm run build` | **Passed** (`tsc -b && vite build`) |

`backend/tests/test_dynamodb_history_filter_pagination.py` has a pre-existing `IndentationError`; it was intentionally left untouched and excluded.

No live public Overpass request was made by automated tests. All provider tests use `httpx.MockTransport`; frontend tests mock the VAYORA API.

---

## 2. Backend test coverage (`tests/test_places_discovery.py`, 27 tests)

- Default provider is Overpass with primary endpoint `https://overpass-api.de/api/interpreter`; Google settings absent.
- `places_provider=none` returns `not_configured`, zero places and explicit no-synthetic note.
- Default radius is 50 km; invalid radii (`0`, `1`, `12`, `51`, `100`) return 400 `INVALID_RADIUS`.
- Actual GPS coordinates and radius metres appear in the Overpass query; cricket-specific tags are present; attribution returned.
- Node, way and relation results parse with OSM type/id, source URL and stable `place_id`.
- Radius filters 5/10/25/50 change the `around` metres in the query.
- Missing way centre, missing longitude, invalid latitude, null-island coordinates and missing names are excluded.
- Classification: `sport=cricket` and `cricket=yes` → confirmed; name-only cricket with facility tag → likely; sports complex and football pitch → general sports; no signal → unverified; generic football ground is not cricket kind.
- Stable-id dedupe: same `node/id` merges; distinct node/way ids with identical names and close coordinates stay separate.
- Radius filtering excludes facilities beyond the selected radius; results sorted nearest first for 5/10/25/50 km.
- Empty response → `no_results` with no synthetic places and coverage note.
- Overpass `remark` with elements → `partial` with warning; remark without elements → `unavailable`.
- HTTP 429, 503, 504 and timeout → `unavailable`, no places, warning/reason.
- Configured fallback endpoint is used after primary 504; both endpoints failing → `unavailable`.
- Provider refuses radius > 50 km; empty base URL → `not_configured`.
- Discovery never writes to registered grounds; matching nearby registered ground is linked read-only.
- Cache returns identical response and only one provider call.
- Result limit applied.
- Environment endpoint uses discovered coordinates, separates observed AQI from modelled forecast, preserves null station distance, and returns explicit unavailable without providers.
- Demo seed guard still rejects demo-marked seed files.

### Other backend suites
- All existing tests pass unchanged (442 total with new file).

---

## 3. Frontend test coverage

### `src/test/groundsLocation.test.tsx` (9 tests)
- Default 50 km nearby search and nearest-first sort with 4 registered grounds.
- Radius options exactly `5, 10, 25, 50`; each filter shows correct subset.
- Empty registered-radius state at 50 km, maximum-radius message, and step-wise expansion from 5 → 10 → 25 → 50.
- Permission denied, timeout, reverse-geocode failure, manual city selection, refresh location.
- No coordinates persisted to local/session storage; no raw coordinate display.

### `src/test/discoveredPlaces.test.tsx` (21 tests)
- Discovery uses granted coordinates with default `radiusKm: 50`; refetches on 10/5/25 selections.
- Persistent status "Searching for cricket facilities within 50 km of your location." and loading indicator.
- Search terms, type filters, name filter, distance sort recomputed from coordinates.
- Provider unavailable/not-configured, request error, partial results, exact no-mapped-grounds message:
  "No mapped cricket grounds found within 50 km. OpenStreetMap coverage may be incomplete."
- Generic-sports-only and unverified classification messaging.
- Classification badges/kinds, discovered vs registered separation, source links, visible **© OpenStreetMap contributors** link to `https://www.openstreetmap.org/copyright`, View details link.
- On-demand environment check: observed vs modelled separation, unavailable reason, required "Environmental intelligence not yet available for this ground." text, request error.
- Issue report submission; discovered ids never sent to compare/AQI/practice-window endpoints.
- Clear location/manual city clears discovered results; stale response after radius change ignored; discovery works with empty registered registry.

### Other frontend tests
- All 23 test files / 204 tests pass, including auth, notifications, dashboard, landing, charts, historical conditions and practice windows.

---

## 4. Browser smoke check

- Started local backend (mock mode, `PLACES_PROVIDER=none` to avoid public Overpass calls) and frontend dev server.
- Opened `http://127.0.0.1:5173/grounds`.
- Confirmed the page loads with the new discovery copy: "find mapped cricket facilities from OpenStreetMap within your selected radius (maximum 50 km)".
- Confirmed no horizontal overflow at the observed desktop viewport (`scrollWidth === clientWidth`).
- Geolocation override/click in the automated browser profile did not reliably trigger the location UI, so the full nearby-results rendering and phone-width layout were **not** manually verified in the browser. Component tests cover the behavior.

Not verified manually: live public Overpass response in a real browser, real browser GPS permission prompt, map markers (no map support exists in the current frontend), and multi-device responsive layout.

---

## 5. Conclusion

All automated checks required for Phase 6.3.6 pass. The pre-existing broken backend test file remains untouched. No AWS, infrastructure, deployment, staging or commit action was taken.

---

## 6. Remediation live smoke test (real Overpass)

- Backend started locally with `PLACES_PROVIDER=overpass` (default) and `OVERPASS_BASE_URL=https://overpass-api.de/api/interpreter`.
- Request: `GET /places/nearby?latitude=17.385044&longitude=78.486671&radius_km=50` (Hyderabad GPS coordinates, 50 km).
- Result: **HTTP 200**, `provider.name = overpass_osm`, `provider.status = available`, `count = 40`, `radius_km = 50`, zero warnings, `reason = null`.
- Returned node and way elements (e.g. `way/229848422`), Haversine distances (2.57 km, 3.49 km, 3.79 km), classifications `confirmed_cricket` and `likely_cricket`, and OpenStreetMap attribution on every place.
- Overpass endpoint received the exact coordinates and `around:50000` radius; query completed in ~90 s after increasing the Overpass timeout directive to 90 s and the HTTP timeout to 120 s.
- A second identical request returned the same payload from cache in 0.02 s (no duplicate provider call).
- Provider error handling remains covered by mocked tests (timeout, 429, 503, 504, failover).

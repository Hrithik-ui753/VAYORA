# Phase 6.3.7 — Manual City Search & Ground Discovery Implementation Report

**Project:** VAYORA (Clear Air Window)  
**Date:** 2026-12-18  
**Status:** Implementation complete; verification below.

---

## 1. What changed

### Backend
- Added `app/services/geocoding.py`: forward geocoding via Nominatim with `User-Agent: VAYORA/1.0`, 10 s HTTP timeout, 1 req/s throttle, 5 min in-process cache, coordinate validation, address extraction (city/town/village/municipality/county).
- Added `GET /geocode/search?q=...` route in `app/api/routes.py` returning `{query, results}` with display name, lat/lon, type, importance, city, country.
- No changes to Overpass provider, discovery service, registered grounds, scoring, auth, AWS.

### Frontend
- `src/api/index.ts`: added `fetchGeocodeSearch` and `GeocodeResult` type.
- `src/pages/GroundsPage.tsx`:
  - New state: `locationMode`, `manualCoords`, `manualLabel`, `geocodeQuery`, `geocodeResults`, `geocodeLoading`, `geocodeError`.
  - `handleGeocodeSearch`: explicit submit, validates length, shows errors.
  - `handleSelectGeocodeResult`: validates coords, sets manual mode, increments request refs for stale protection, triggers existing discovery effect.
  - `clearLocationState`/`clearManualLocation` reset manual + geocode state.
  - Manual location search card with form, results list, selected location display.
  - Status text: "Searching around your selected location." in manual mode.
  - Discovered-places distances recompute from selected coords via existing `locatedPlaces`.
  - GPS flow unchanged; `handleLocate` sets `locationMode="gps"`.

## 2. Reuse

Overpass provider, `/places/nearby`, response types, caching, Haversine distances, classification, dedupe, empty states all reused unchanged. No duplicate discovery logic added.

## 3. Policy compliance

- Nominatim used only for explicit user-initiated search; no autocomplete or bulk requests.
- Application identified via User-Agent; requests throttled to 1/s; results cached 5 min.
- No fabricated coordinates; user must select a result.
- Manual coords labelled as selected location, never as live GPS.

## 4. Error handling

- Geocode: empty query, no results, invalid coords, network/HTTP failure → distinct `geocodeError`.
- Overpass: existing errors preserved (unavailable, not_configured, partial, zero results).
- Geocoding failure never confused with a successful zero-result Overpass search.

## 5. Tests

- Backend places tests 27/27 pass.
- Frontend 23 files / 204 tests pass; lint 0; build passes.
- Live geocode smoke: `GET /geocode/search?q=Hyderabad` returned 2 results with valid coordinates.

## 6. Limitations

- Nominatim public endpoint subject to its usage policy and availability; operator should monitor.
- No map component (no map library present); list view only.
- Debounce is submit-based to comply with Nominatim no-autocomplete policy.

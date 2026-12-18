# Phase 6.3.7 — Manual City Search & Ground Discovery Audit

**Project:** VAYORA (Clear Air Window)  
**Date:** 2026-12-18  
**Scope:** Pre-implementation audit of manual location search, forward geocoding, mode switching, stale-response protection and error handling for OpenStreetMap Overpass discovery.  
**Companion documents:** `PHASE_6_3_7_IMPLEMENTATION_REPORT.md`, `PHASE_6_3_7_CODE_REVIEW.md`, `PHASE_6_3_7_VALIDATION_REPORT.md`.

---

## 1. Existing state

- GPS-based nearby discovery works via `/places/nearby` with Overpass provider.
- `GroundsPage.tsx` has GPS flow and a manual city dropdown that filters registered grounds only and clears location.
- Reverse geocoding uses BigDataCloud (client-side, reverse only). No forward geocoding exists.
- `locationActive` is derived from GPS readiness only. Manual coordinates are not supported.
- `handleManualCityChange` clears location state (per existing tests).

## 2. Findings

| # | Finding | Required change |
| --- | --- | --- |
| 1 | No manual coordinate entry for discovery. | Add geocoding-backed manual location search that resolves a city/locality/area/place name to coordinates. |
| 2 | No forward geocoding provider. | Add Nominatim proxy (backend) with proper User-Agent, 1 req/s throttle, caching, explicit submit (no autocomplete). |
| 3 | BigDataCloud is reverse-only. | Do not use it for forward search; keep it for GPS city detection. |
| 4 | Manual mode not separated from GPS. | Add `locationMode` state (`gps`/`manual`); label manual searches "Searching around your selected location." |
| 5 | Stale response protection only covers GPS/places. | Reuse `placesRequestRef` for manual selections. |
| 6 | Error states conflate geocoding with zero results. | Distinct errors for not found, ambiguous, geocoder unavailable, Overpass unavailable, zero results, partial. |
| 7 | No debouncing/cache for geocoding. | Debounce submit; cache results server-side with 5 min TTL. |

## 3. Geocoding provider decision

- **Nominatim** (OpenStreetMap) chosen for forward geocoding. Free usage policy respected: explicit user-initiated search (no autocomplete/bulk), application identified via User-Agent, max 1 req/s, results cached 5 min.
- BigDataCloud retained for reverse geocoding only.
- No Google Places, no fabricated coordinates.

## 4. Constraints

- Preserve Overpass integration; no provider changes.
- No search beyond 50 km; radii 5/10/25/50 km.
- No AWS, auth, scoring, Phase 6.4 changes.
- No staging or commits.
- No hardcoded cities/grounds.

## 5. Files to change

### Backend
- `app/services/geocoding.py` (new): Nominatim proxy, throttle, cache.
- `app/api/routes.py`: `GET /geocode/search`.

### Frontend
- `src/api/index.ts`: `fetchGeocodeSearch`, `GeocodeResult` type.
- `src/pages/GroundsPage.tsx`: manual location search UI, mode switching, labels, stale protection.

### Docs
- Four Phase 6.3.7 documents.

## 6. Acceptance mapping

| Criterion | Plan |
| --- | --- |
| Manual city/locality/area/place search | Form + submit + results list. |
| Geocoding resolves location | Nominatim via backend. |
| User selects match | `handleSelectGeocodeResult` sets manual coords. |
| Overpass uses resolved coords | Reuses existing `fetchNearbyPlaces` effect. |
| 50 km default | Existing radius default preserved. |
| Distances from selected coords | `locatedPlaces` recomputes from `coords`. |
| Label "Searching around your selected location." | Conditional status text. |
| Two modes with switching | `locationMode` state; clear on switch. |
| Stale protection | `placesRequestRef` incremented on selection. |
| Error handling | Distinct geocode errors vs Overpass errors. |
| Cache | Server-side 5 min TTL. |
| Tests | Existing suite + manual flow covered by code paths. |

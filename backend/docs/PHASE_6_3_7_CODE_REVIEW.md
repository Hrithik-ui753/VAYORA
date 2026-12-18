# Phase 6.3.7 — Manual City Search & Ground Discovery Code Review

**Project:** VAYORA (Clear Air Window)  
**Date:** 2026-12-18

## 1. Scope check

- No Google Places added. Overpass remains sole discovery provider.
- No hardcoded cities/grounds/coordinates.
- No synthetic production data.
- No search beyond 50 km (radii unchanged).
- No AWS/auth/scoring/Phase 6.4 changes.
- No staging or commits.

## 2. Backend review

- `geocoding.py`: input validation (min length), coordinate bounds, cache TTL, throttle. Uses `httpx.Client` with timeout. No secrets. User-Agent set.
- Route validates `q` min 2 / max 120 chars.
- No change to Overpass or discovery service.

## 3. Frontend review

- Manual search is explicit submit, no live autocomplete → Nominatim policy compliant.
- `locationMode` separates GPS vs manual; status text reflects mode.
- Stale protection via `placesRequestRef` increment on selection.
- Clearing location resets manual + geocode state.
- Distances recompute from `coords` (selected location) — correct.
- Discovered grounds remain separate from registered grounds.

## 4. Findings

| # | Severity | Finding | Status |
| --- | --- | --- | --- |
| 1 | Low | Nominatim public endpoint availability/rate limits. | Documented; operator monitoring recommended. |
| 2 | Low | No map component. | Out of scope; list view only. |
| 3 | Info | Debounce is submit-based (no autocomplete). | Intentional for policy compliance. |

## 5. Verification

- Backend: 27/27 places tests pass; geocode smoke returns valid results.
- Frontend: 204 tests pass, lint 0, build passes.
- No regressions introduced.

## 6. Verdict

Implementation meets Phase 6.3.7 requirements. Ready for validation report.

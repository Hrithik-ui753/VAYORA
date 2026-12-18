# Phase 6.3.9 Independent Code Review

## Review scope

Reviewed:

- `frontend/src/pages/GroundsPage.tsx`
- `frontend/src/test/manualLocationSearch.test.tsx`
- `backend/app/config.py`
- `backend/.env.example`
- `backend/tests/test_auth_security.py`
- Existing Overpass and geocoding behavior.

## Findings

### Critical

None.

### High

None.

### Medium

1. File: `frontend/src/pages/GroundsPage.tsx`, function `handleSelectGeocodeResult`.
   - Evidence: GPS city state is cleared, but the request ID guard for reverse geocoding is not needed because selection is synchronous.
   - Impact: Low-to-medium risk of stale label if a future async city lookup is added.
   - Recommended fix: Keep city state reset on every manual selection.
   - Fixed: Yes.

2. File: `frontend/src/pages/GroundsPage.tsx`, function `handleLocate`.
   - Evidence: `geocodeRequestRef` was not incremented before this change.
   - Impact: A delayed geocode result could appear after switching to GPS.
   - Recommended fix: Increment `geocodeRequestRef` when starting GPS.
   - Fixed: Yes.

### Low

1. File: `backend/.env.example`.
   - Evidence: `http://127.0.0.1:5173` was missing from the documented local origins.
   - Impact: Developers using the 127.0.0.1 URL saw CORS failures.
   - Recommended fix: Add the origin to the example and default config.
   - Fixed: Yes.

2. File: `frontend/src/pages/GroundsPage.tsx`.
   - Evidence: Overpass timeout can take up to the configured timeout before showing an error.
   - Impact: The UI stays in a loading state during a slow or failed provider call.
   - Recommended fix: Keep the existing timeout and error mapping. Do not increase timeouts without evidence.
   - Fixed: Not applicable; documented as expected behavior.

## Production safety

- No wildcard CORS origin was added.
- Deployed validation still rejects empty and wildcard CORS origins.
- Mock mode remains fail-closed in deployed environments.
- No synthetic production data was introduced.
- No authentication, scoring, or AWS changes were made.

## Conclusion

The remediation is approved with the documented limitation that public Overpass requests can still time out. That behavior is represented as provider unavailable, not as zero facilities.
# Phase 6.3.5 — Validation Report

**Project:** VAYORA (Clear Air Window)  
**Date:** 2026-12-18  
**Scope:** Automated verification of production data authenticity, external discovery, discovered/registered separation, environmental intelligence for discovered coordinates, UX remediation and regressions.

---

## 1. Commands and results

| Check | Command | Result |
| --- | --- | --- |
| Backend full suite (excluding known-broken file) | `cd backend && python -m pytest --ignore=tests/test_dynamodb_history_filter_pagination.py -q` | **428 passed**, 1 existing deprecation warning |
| Frontend full suite | `cd frontend && npm run test:run` | **23 files / 204 tests passed** |
| ESLint / oxlint | `cd frontend && npm run lint` | **0 warnings, 0 errors** |
| Production build | `cd frontend && npm run build` | **Passed** (`tsc -b && vite build`) |

`backend/tests/test_dynamodb_history_filter_pagination.py` has a pre-existing `IndentationError`; it was intentionally left untouched and excluded, as in previous phases.

No paid or live external provider API was called during validation.

---

## 2. Coverage of required test scenarios

### Backend — `tests/test_places_discovery.py` (13 tests)
- No provider configured returns `not_configured`, zero places, and explicit "no synthetic grounds substituted" note.
- Radius (`5/10/25/50`) and coordinate validation (400 / 422).
- Report receipt and strict payload validation.
- Google adapter: field mask on every request, server-side key header not leaked in response, one Nearby + eight Text terms, circle radius from request coordinates, supported `includedTypes`.
- Classification: confirmed cricket stadium/academy, generic sports complex stays `general_sports`, unverified stays `unverified`.
- Partial results labelled `partial` with warning; total failure labelled `unavailable` with no invented places.
- Missing API key returns `not_configured`.
- Overpass uses configured endpoint, no public default, ODbL attribution, `sport=cricket` query.
- Deduplication across providers with alias provenance; registered match requires proximity and name similarity; discovered places expose no score/forecast.
- Cache returns identical response for identical evidence.
- `/places/environment` uses discovered coordinates, keeps observed and forecast separate, includes station distance, labels limitations.
- Environment with no providers returns explicit `unavailable`.
- Demo seed detection guard for live seeding.

### Backend — other suites
- `tests/test_auth_security.py`: deployed settings reject `MOCK_MODE=true` and `AUTO_SEED_MOCK=true`; local mock mode remains available.
- `tests/test_api.py`: OpenAPI includes `/places/nearby`, `/places/environment`, `/places/reports`.
- All prior backend suites pass unchanged.

### Frontend — `src/test/discoveredPlaces.test.tsx` (21 tests)
- Discovery uses granted coordinates; refetches on radius change 5/10/25/50.
- Multiple search terms shown from provider response.
- Filters by cricket/academies/nets/general/unverified and by name query.
- Distance recomputed from actual coordinates, sorted by distance.
- Explicit errors for request failure, provider unavailable, provider not configured, partial coverage and provider `no_results` — never claiming no grounds exist.
- Returned places with no cricket classification get a clear message.
- Classification badges and facility kinds render.
- Discovered vs registered separation, source links, attribution.
- On-demand environment check separates observed AQI from modelled forecast; missing data and request errors shown honestly.
- Issue report submission includes provider, place, type and details; acknowledgement shown.
- Discovered ids are never sent to compare, AQI or practice-window endpoints.
- Clearing location or choosing a manual city clears discovered results.
- Stale nearby response after rapid radius change is ignored.
- **Empty registered registry still offers external discovery** (added during review).

### Frontend — notification review sync (`src/test/notificationsPage.test.tsx`, 17 tests)
- Invalid email validation with visible alert and `aria-invalid`.
- Required/autocomplete attributes.
- Review email updates immediately while typing.
- Autofill-style DOM population reconciled on blur.
- Empty email shows explicit em dash.
- Confirmed result email shown after successful submit.
- **Editing the draft after a submit updates the review immediately** (added during review).
- Long email wrapping without overflow.

### Frontend — other UX
- Dashboard: best practice opportunity is the labelled primary focus; KPIs are secondary; chart unit `/100`; demo-name stripping removed from live labels.
- Landing: concise copy, synthetic preview explicitly labelled as illustration only.
- Air quality charts: units and sr-only values; accessible labels preserved.
- Existing historical conditions, practice windows, location discovery and auth tests pass unchanged.

---

## 3. Accessibility and responsive checks

- Interactive controls are native buttons/selects/links with accessible names and visible focus outlines.
- Status and error regions use `role="status"` / `role="alert"` and `aria-live`.
- Cards use `min-w-0` and `break-anywhere`; tables/lists wrap; timelines scroll horizontally inside a contained `overflow-x-auto` region to prevent page-level horizontal overflow.
- Tests verify DOM classes/labels for wrapping and accessible names. **No manual browser pass at desktop, tablet and phone widths was performed.** This remains a manual verification step before release.

---

## 4. Limitation of this validation

- All provider tests use controlled `httpx.MockTransport` and frontend API mocks; no live provider call was made.
- UI was validated by component tests and production build, not by a live browser session against a running backend.
- Incomplete provider coverage and external API availability cannot be proven by tests.

---

## 5. Conclusion

All automated checks required for Phase 6.3.5 pass. The pre-existing broken backend test file remains untouched. No AWS, infrastructure, deployment, staging or commit action was taken.

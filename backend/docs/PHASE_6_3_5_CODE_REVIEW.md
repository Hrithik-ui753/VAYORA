# Phase 6.3.5 — Independent Code Review

**Project:** VAYORA (Clear Air Window)  
**Date:** 2026-12-18  
**Scope:** Review of production data authenticity, external facility discovery, discovered/registered separation, environmental intelligence for discovered coordinates, UX remediation, and tests.  
**Verdict:** **APPROVED with minor remediation applied during review.**

---

## 1. Files reviewed

### Backend
- `app/config.py` — deployment fail-closed validation, places settings and credential flags.
- `app/container.py` — provider wiring, deployed demo-seed block.
- `app/api/routes.py` — `/places/nearby`, `/places/environment`, `/places/reports`.
- `app/models/places.py` — discovery, environment and report models.
- `app/services/http_client.py` — `post_json()` parity with `get_json()`.
- `app/services/places/base.py`, `google_places.py`, `overpass.py` — provider abstraction and adapters.
- `app/services/discovery_service.py` — classification, deduplication, registered matching, cache, environment, reports.
- `app/utils/geo_types.py` — immutable coordinate value.
- `scripts/seed_grounds.py` — demo-seed guard.
- `tests/test_places_discovery.py`, `tests/test_auth_security.py`, `tests/test_api.py`.

### Frontend
- `src/api/index.ts`, `src/types/index.ts` — discovery contract.
- `src/pages/GroundsPage.tsx` — location flow, nearby discovery section, environment checks, reports.
- `src/pages/NotificationsPage.tsx` — email review sync and validation.
- `src/pages/DashboardPage.tsx` — primary focus on best practice opportunity.
- `src/pages/LandingPage.tsx` — concise copy and labelled synthetic preview.
- `src/pages/AirQualityPage.tsx` — chart units.
- `src/test/discoveredPlaces.test.tsx` and updated page tests.

---

## 2. Requirement verification

| Requirement | Result | Evidence |
| --- | --- | --- |
| No synthetic production fallback | Pass | Deployed `Settings` rejects `MOCK_MODE=true` / `AUTO_SEED_MOCK=true`; container seed is blocked when deployed; no provider returns `not_configured` with zero places; mock providers already fail when `mock_mode=False`. |
| No hardcoded/fabricated grounds | Pass | Discovery never writes to the ground repository; `SAMPLE_GROUNDS` are local-only and guarded by demo detection. |
| External provider search on actual coordinates | Pass | Google adapter sends `locationRestriction.circle` (Nearby) and `locationBias.circle` (Text) from request coordinates for radii 5/10/25/50 km. |
| Multiple categories/terms | Pass | One Nearby request with supported generic types plus eight cricket/sports Text Search terms; optional `query` replaces text terms. |
| Field masks and key security | Pass | `X-Goog-FieldMask` on every request; key resolved server-side from env/Secrets Manager/SSM; key absent from responses, logs and error messages. |
| Timeout, retry, limits, caching | Pass | Reuses `JsonHttpClient` timeout/retry/backoff; `maxResultCount` and `places_max_results`; bounded TTL cache; per-request failure isolation. |
| Optional Overpass | Pass | Disabled unless `OVERPASS_BASE_URL` is configured; ODbL attribution; no public Nominatim search; no scraping. |
| Classification transparency | Pass | `confirmed_cricket`, `likely_cricket`, `general_sports`, `unverified` with reasons and limitations. |
| Deduplication | Pass | Same provider id or normalized name within ≤150 m; provider priority; alias provenance preserved. |
| Discovered vs registered | Pass | Distinct `provider:source_id` ids, registration states, optional `matched_ground_id`; never passed to scoring, AQI, comparison or practice windows. |
| Environmental intelligence for discovered grounds | Pass | `/places/environment` uses the place's own coordinates; observed CPCB and modelled forecast kept separate; explicit unavailable states; no copied values. |
| UX: notification email review | Pass | Live draft reconciliation (typing, input event, blur), auth email sync, validation, and post-submit draft edit behaviour fixed and tested. |
| UX: dashboard/landing/charts/responsive | Pass | Primary focus card, subdued KPIs, concise landing copy with labelled preview, chart units, wrapping/overflow guards. |
| Tests | Pass | Controlled `MockTransport` provider tests; no paid API calls in tests. |
| Constraints | Pass | No AWS/infrastructure/deploy changes, no new dependencies, no staging/commit. |

---

## 3. Findings raised and resolved in this review

1. **Registry-empty UI blocked discovery (High).** `GroundsPage` returned an early "No grounds registered yet" screen when `/grounds` returned zero items, hiding location discovery and discovered facilities — the exact Hyderabad scenario. **Fixed:** discovery renders on empty registry; registered section shows an informative empty state. Added regression test.
2. **Generic stadium mislabelled as cricket kind (Medium).** The classifier mapped the generic word `stadium` to facility kind `cricket_stadium` while classifying it `general_sports`. **Fixed:** generic `stadium` now maps to kind `other`.
3. **Provider detail completeness presented as verified (Medium).** Unmatched provider results with an address were labelled `ground_details_verified`. **Fixed:** unmatched results are always `discovered_externally`; only a real registered-ground match leaves that state.
4. **Unknown station distance became `0.0` km (Medium).** `/places/environment` substituted `0.0` when station distance was `None`. **Fixed:** distance is preserved as `null`; UI formats it as unavailable.
5. **Overpass provider name not mapped (Low).** Frontend label map missed `overpass_osm`. **Fixed.**
6. **Notification review could show stale confirmed email after editing (Low).** **Fixed:** the review row switches back to the live draft immediately when the email changes after submit. Added test.
7. **Flaky-looking practice-window test (Info).** One parallel-run failure did not reproduce in isolation or in the final full run; final suite was green. No code defect found.

---

## 4. Security review

- Provider API key stays server-side; secret cache TTL 300 s; no key in structured logs or responses.
- No shell execution, no scraping, no arbitrary URL proxying; provider base URLs are configuration values fixed by the operator.
- Discovery reports are validated with `extra="forbid"`, length limits and stored only in memory/logs; never written to the ground registry.
- Frontend never receives provider credentials and calls only the VAYORA API.
- Existing authentication, subscription ownership rules and scoring logic are unchanged.

---

## 5. Remaining limitations (accepted and documented)

- External provider coverage is inherently incomplete; zero results never prove absence of facilities.
- Google Places Search is billable; default configuration disables it until an operator enables it with a key.
- Google results are cached briefly in memory; operator must confirm the cache TTL against current Google Maps Platform terms before production use.
- Manual city selection still filters registered grounds only; external discovery requires device coordinates.
- No map view exists in the current frontend architecture.
- Discovered facilities do not receive scores, rankings or practice windows until registered with full configuration.
- UI verification used automated component tests and production build; no manual multi-device browser review or live paid-provider call was performed.

---

## 6. Final verdict

**APPROVED.** Implementation meets the Phase 6.3.5 acceptance criteria. All review findings were fixed and re-verified. Backend 428 tests pass, frontend 204 tests pass, lint clean, production build passes. No staging, commit, deployment or AWS changes.

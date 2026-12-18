# Phase 6.3.5 — Production Data Authenticity, Live Discovery & UX Remediation Implementation Report

**Project:** VAYORA (Clear Air Window)  
**Date:** 2026-12-18  
**Scope:** Fail-closed production data configuration, external cricket-facility discovery, discovered/registered separation, UX remediation, tests and documentation.  
**Companion documents:** `PHASE_6_3_5_DISCOVERY_AUDIT.md`, `PHASE_6_3_5_CODE_REVIEW.md`, `PHASE_6_3_5_PROVIDER_CONFIGURATION.md`, `PHASE_6_3_5_VALIDATION_REPORT.md`.

---

## 1. Result summary

- Nearby discovery now uses the user's **actual coordinates** and a configurable external places provider; it is no longer limited to the registered-ground registry.
- A discovered facility is never automatically registered. Scores, AQI, forecasts, confidence and practice windows are not invented for it.
- Production startup now **fails closed** if mock mode or mock seeding is enabled in a deployed environment. Demo-marked seed files are refused in deployed environments.
- Notification review, dashboard hierarchy, landing messaging, chart units and responsive overflow issues were remediated without weakening existing behavior.
- Verification: backend **428 tests passed**; frontend **23 files / 204 tests passed**; `npm run lint` clean; `npm run build` passed.
- No AWS/infrastructure changes, deployment, staging, commit, or new dependency.

---

## 2. Backend changes

| File | Change |
| --- | --- |
| `app/config.py` | Added `places_provider`, Google Places and Overpass settings, cache/result/report limits, and `places_credentials_configured`. Deployed settings now reject `mock_mode=True` and `auto_seed_mock=True` at startup. |
| `app/services/http_client.py` | Added `post_json()` with the same timeout, retry, backoff, rate-limit and error normalization policy as `get_json()`. Required for Google Places (New) search endpoints. |
| `app/models/places.py` | New `DiscoveredPlace`, `NearbyPlacesResult`, `DiscoveredEnvironment`, and report request/receipt models with explicit classification and registration states. |
| `app/utils/geo_types.py` | Shared immutable `Coordinates` value used by provider adapters. |
| `app/services/places/base.py` | Provider-neutral `PlacesProvider` protocol, `PlaceCandidate` and `PlacesSearchResult`. |
| `app/services/places/google_places.py` | Google Places (New) adapter: one Nearby Search with supported generic types plus eight Text Searches, field mask, server-side key resolver (env/Secrets Manager/SSM), per-request failure isolation, attribution. |
| `app/services/places/overpass.py` | Optional Overpass adapter for mapped sports facilities; disabled unless a contracted/self-hosted endpoint is configured; OSM attribution included. |
| `app/services/discovery_service.py` | Classification, careful deduplication, registered-ground matching, TTL cache, report storage, and coordinate-scoped environment retrieval. |
| `app/container.py` | Wires the selected places provider and `DiscoveryService`; blocks mock seeding in deployed mode. |
| `app/api/routes.py` | Adds `GET /places/nearby`, `GET /places/environment`, `POST /places/reports`. `GET /grounds` and all registered-ground endpoints are unchanged. |
| `scripts/seed_grounds.py` | Detects demo-marked seed files and refuses them in deployed environments unless `--allow-demo` is explicit. |
| `docs/API.md`, `.env.example` | Documented new endpoints, statuses, error codes, configuration and fail-closed rules. |

### 2.1 Authenticity and configuration

- `Settings` now rejects `mock_mode=True` or `auto_seed_mock=True` whenever `deployed` is true (AWS target or non-local app env), after Cognito/CORS validation so existing fail-closed errors remain specific.
- `Container.seed_mock_if_needed()` also returns immediately when deployed.
- `seed_grounds.is_demo_seed()` detects the shipped demo file and demo markers in names/addresses; deployed seeding without `--allow-demo` returns a refusal before any write.
- No runtime live→mock fallback was added. If a provider is absent, `/places/nearby` returns `provider.status = "not_configured"` with zero places and an explicit note that no local/synthetic grounds were substituted.

### 2.2 Discovery and provider abstraction

- Google adapter sends `places:searchNearby` with `includedTypes` and a `locationRestriction.circle`, then `places:searchText` for eight cricket/practice terms with `locationBias.circle`. Every request carries `X-Goog-FieldMask` and a backend-only `X-Goog-Api-Key`.
- Failures are isolated per request: partial success is labelled `partial`; total failure is `unavailable`; no key/configuration is `not_configured`. Warnings never include the key.
- The Overpass adapter uses a configurable endpoint and an ODbL attribution. It is inactive by default; no public Nominatim nearby search is used.
- Results are deduplicated by stable provider id or normalized name plus ≤150 m validated proximity, preserving `also_reported_by` provenance.

### 2.3 Classification and registration separation

- `confirmed_cricket` requires explicit cricket ground/stadium/academy/nets/training text; generic sports complexes remain `general_sports`; `unverified` is used when no signal exists. Every result carries `classification_reasons` and limitation text.
- Registered matching requires ≤250 m coordinate proximity plus name similarity; matched places expose `matched_ground_id` and `registered_in_vayora`. Unmatched places remain `discovered_externally`; provider detail completeness is never presented as VAYORA verification, and `ground_details_verified` is reserved for a future explicit verification flow.
- Discovered places have their own `provider:source_id` ids. They are never written to the ground repository and are never passed to `fetchCompare`, `fetchAirQuality`, `fetchPracticeWindows`, or `/grounds/{id}`.

### 2.4 Environmental intelligence for discovered coordinates

- `GET /places/environment` builds a transient, unregistered `Ground` from the supplied coordinates and calls the configured forecast/observed providers directly.
- Observed AQI comes only from official station rows with published coordinates; `station.distance_km` is computed with the existing Haversine helper. Forecast fields are labelled provider-grid model output and carry source/fetch metadata.
- Missing providers produce explicit `status = "unavailable"` sections with reasons; no score, zero, or copied value is returned.

---

## 3. Frontend changes

| File | Change |
| --- | --- |
| `src/types/index.ts` | Added discovery contract types with distinct place ids, classifications, registration states, environment sections and report types. |
| `src/api/index.ts` | Added `fetchNearbyPlaces`, `fetchPlaceEnvironment`, `reportDiscoveryIssue`. |
| `src/pages/GroundsPage.tsx` | Added a race-guarded nearby fetch on location readiness/radius change; a separate "Nearby cricket facilities" section with filters, distance sorting, attribution/source links, truthful empty/error states, on-demand environment checks, and issue reporting. Registered-ground enrichment remains unchanged. |
| `src/pages/NotificationsPage.tsx` | Live review sync (including autofill-on-blur), boolean `emailInvalid`, visible validation, confirmed-email review after submit, and narrow-screen wrapping. |
| `src/pages/DashboardPage.tsx` | Best practice opportunity is the labelled primary focus; KPIs are secondary; demo-name stripping removed from live chart labels; `/100` axis/tooltip units added. |
| `src/pages/LandingPage.tsx` | Condensed introductory/disclaimer text; synthetic preview explicitly labelled as an illustration, not live results. |
| `src/pages/AirQualityPage.tsx` | Pollutant axis/tooltip units (`µg/m³`), unit caption and sr-only values; verbatim chart aria-label preserved. |
| Test fixtures/tests | Added discovery fixtures and 20 new discovery tests; extended notification, dashboard, landing and AQI tests. Existing assertions were extended, not removed. |

---

## 4. Tests added

- **Backend** `tests/test_places_discovery.py` (13 tests): no-provider/no-synthetic fallback, radius/coordinate validation, report receipt/validation, Google field mask/multi-term/request limits/classification, partial vs unavailable results, missing key, Overpass endpoint/attribution, deduplication, registered matching, identical-evidence cache behavior, coordinate-scoped environment, explicit unavailable environment, and demo-seed guard.
- **Backend** `tests/test_auth_security.py`: deployed configs reject mock mode/seeding; local mock remains available.
- **Backend** `tests/test_api.py`: OpenAPI path assertions include all three new endpoints.
- **Frontend** `src/test/discoveredPlaces.test.tsx` (21 tests) plus extensions to existing page tests (204 frontend tests total). Review remediation also fixed: discovery visible when the registered registry is empty, generic stadium kind no longer labelled cricket, unknown station distance stays null, post-submit email edits update the review summary.

---

## 5. Verification

Commands run locally:

| Command | Result |
| --- | --- |
| `..\.venv\Scripts\python.exe -m pytest --ignore=tests/test_dynamodb_history_filter_pagination.py -q` | **428 passed** |
| `npm run test:run` | **23 files / 204 tests passed** |
| `npm run lint` | **Clean** |
| `npm run build` | **Passed** (`tsc -b && vite build`, 2874 modules transformed) |

The pre-existing uncollectable `backend/tests/test_dynamodb_history_filter_pagination.py` remains untouched and excluded.

---

## 6. Phase discipline

- No AWS, Cognito, DynamoDB, SNS, infrastructure template, or deployment changes.
- No new dependency; `httpx` and existing UI components were reused.
- No live/paid provider call was made during development or testing; provider tests use controlled `MockTransport` responses.
- No staging, commit, or push. All changes remain in the working tree for review.
- Existing recommendation/scoring logic, authentication rules, and location-permission flow were preserved.

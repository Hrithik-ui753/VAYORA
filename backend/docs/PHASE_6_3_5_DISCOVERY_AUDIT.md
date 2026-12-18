# Phase 6.3.5 — Production Data Authenticity & Live Ground Discovery Audit

**Project:** VAYORA (Clear Air Window)  
**Date:** 2026-12-18  
**Scope:** Pre-implementation audit of production data authenticity, nearby ground discovery, external places-provider options, and the UX defects listed in the Phase 6.3.5 brief.  
**Companion documents:** `PHASE_6_3_5_IMPLEMENTATION_REPORT.md`, `PHASE_6_3_5_CODE_REVIEW.md`, `PHASE_6_3_5_PROVIDER_CONFIGURATION.md`, `PHASE_6_3_5_VALIDATION_REPORT.md`.

---

## 1. Result summary

- The location-permission flow was already correct, but nearby discovery searched **only the registered-ground registry**.
- No live→mock fallback existed at runtime, yet configuration defaults could still serve synthetic data and demo grounds in a deployed process if environment variables were incomplete.
- Google Places API (New) was selected as the primary external provider; OpenStreetMap/Overpass was retained as an optional, explicitly configured secondary provider.
- Discovered facilities had to be kept in a separate namespace from registered grounds so that scores, AQI, forecasts and practice windows are never invented or reused.
- Notification review, dashboard hierarchy, landing messaging, chart labelling and responsive overflow issues were confirmed as described in the brief.

---

## 2. Current discovery flow (before implementation)

| Step | Evidence | Behavior |
| --- | --- | --- |
| Initial load | `frontend/src/pages/GroundsPage.tsx:74-106` | `fetchGrounds()` → `GET /grounds`; compare/AQI enrichment over that fixed array. No permission prompt. |
| User location | `GroundsPage.tsx:280-320`, `frontend/src/services/locationDiscovery.ts:65-107` | Single `navigator.geolocation.getCurrentPosition`; denied/timeout/unsupported errors are explicitly reported; no watch, polling, logging or browser storage. |
| City context | `locationDiscovery.ts:121-175`, `frontend/src/utils/geo.ts:52-55` | BigDataCloud reverse geocode with coordinates rounded to 3 decimals; failure is explicit, no fallback city. |
| "Nearby" list | `GroundsPage.tsx:137-162` | Browser-side Haversine over registered grounds only; radii `[5, 10, 25, 50]` km (`geo.ts:6-7`). |
| Backend | `backend/app/api/routes.py:101-118`, `backend/app/services/ground_service.py:46-47` | `GET /grounds` accepts only `city`; repository has no geo index or external-place concept. |

**Root cause:** there is no places endpoint and no external-place model. Reverse geocoding returns a city name only; it never returns facilities. A user in Hyderabad therefore sees zero nearby results because the three seeded sample grounds are all in Bengaluru.

---

## 3. Data authenticity findings

| Finding | Evidence | Risk |
| --- | --- | --- |
| Mock providers and sample grounds exist and are marked synthetic | `backend/app/services/mock_providers.py:50-265`, `backend/app/sample_data.py:12-40` | Acceptable for local development only. |
| Auto-seeding runs on `mock_mode && auto_seed_mock && empty registry` | `backend/app/container.py:146-165`, `backend/app/main.py:41-43` | A deployed process missing `MOCK_MODE`/`AUTO_SEED_MOCK` could serve demo grounds and synthetic readings. Configuration validation did not reject this. |
| `data_mode` derives from `settings.mock_mode`, not actual provider objects | `backend/app/utils/response.py:25-31`, `backend/app/api/routes.py:60-98` | An injected mock provider under `mock_mode=False` can coexist with a `"live"` label. |
| Seed script defaults to a demo file | `backend/scripts/seed_grounds.py:76`, `backend/scripts/grounds.seed.json` | Demo grounds could be written into a live table if the default file were used. |
| Positive controls | `mock_providers.py:64-71,222-229`, `ingestion_service.py:181-212`, `cpcb_provider.py:98-106` | Mock providers hard-fail when `mock_mode=False`; observed unavailability degrades to forecast-only; no live→mock retry path existed. |
| Frontend demo fixtures | `frontend/src/data/demo.ts`, landing page labels | Not imported by operational pages; landing preview is explicitly labelled synthetic. |

**Decision:** fail startup closed in deployed environments when `mock_mode` or `auto_seed_mock` remains true, guard demo seeding, and make external discovery fail closed when no provider is configured.

---

## 4. Provider evaluation

### Google Places API (New) — primary

- **Nearby Search (New):** broad sweep using supported generic types (`sports_club`, `athletic_field`, `sports_complex`, `stadium`, `park`) around the user's actual coordinates.
- **Text Search (New):** cricket ground, stadium, academy, practice nets, training facility, sports complex, athletic field, sports club.
- **Field masks:** only `id`, `displayName`, `formattedAddress`, `location`, `types`, `googleMapsUri`, `businessStatus`, `editorialSummary` are requested.
- **Cost:** Nearby/Text Search are billable Google Maps Platform requests. Cost scales with the number of terms (one Nearby + eight Text per uncached discovery) and must be confirmed against current Google pricing before enabling. Caching and a configurable result limit bound spend; no requests occur while `PLACES_PROVIDER=none`.
- **Terms:** attribution and Google Maps Platform usage restrictions apply; results are not stored as VAYORA grounds.

### OpenStreetMap / Overpass — optional secondary

- Mapped sports facilities via a configurable Overpass endpoint; no public Nominatim nearby-place search.
- Attribution to OpenStreetMap contributors (ODbL) is mandatory.
- Incomplete OSM coverage is never interpreted as absence of cricket grounds.
- Disabled unless `OVERPASS_BASE_URL` points to a contracted or self-hosted service.

No new SDK dependency was justified: the existing `httpx`-based `JsonHttpClient` already provides timeouts, retries, backoff and `MockTransport` test seams.

---

## 5. Required architecture changes

1. Provider-neutral `PlacesProvider` contract with Google and Overpass adapters.
2. `DiscoveryService` for classification, deduplication, registered-ground matching, caching and reporting.
3. Distinct `DiscoveredPlace` model and `/places/*` routes; never reuse `GroundCreate` or `/grounds`.
4. On-demand `/places/environment` using a transient ground object built from the discovered coordinate, so no reading is copied from another ground.
5. User-visible separation between discovered and registered facilities, with truthful unavailable states.
6. UX fixes for notification review sync, dashboard focus, landing copy, chart units, and responsive overflow.

---

## 6. Constraints carried into implementation

- No synthetic production fallback; local fixtures only in tests/clearly labelled preview.
- No scraped websites, no exposed API keys, no fake AQI/forecast/confidence/practice windows.
- No AWS/infrastructure change, deployment, staging, or commit.
- Preserve existing scoring, recommendation, auth, and location-permission behavior.

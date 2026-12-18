# Phase 6.3.5 — Provider Configuration & Operational Status

**Project:** VAYORA (Clear Air Window)  
**Date:** 2026-12-18  
**Scope:** Data providers, secret handling, costs, field masks, attribution, and the actual configured status of each provider in this repository.

---

## 1. Provider inventory and actual status

| Provider | Used for | Default in repository | Production status | Cost model |
| --- | --- | --- | --- | --- |
| Google Places API (New) | External cricket-facility discovery | **Disabled** (`PLACES_PROVIDER=none`, no key) | Must be explicitly enabled with a server-side key; otherwise `/places/nearby` reports `not_configured` | Billable per Nearby/Text Search request under Google Maps Platform; confirm current rates before enabling |
| Overpass / OpenStreetMap | Optional mapped sports facilities | **Disabled** (`OVERPASS_BASE_URL` empty) | Only enabled with a contracted/self-hosted endpoint | Self-hosting/contract cost; no public Nominatim nearby search |
| Open-Meteo Air Quality API | Modelled pollutant forecast | Configured URL; selected when `MOCK_MODE=false` | Live, keyless; failures are explicit | Free tier subject to provider terms |
| Open-Meteo Forecast API | Modelled regional weather | Separate URL; selected when `MOCK_MODE=false` | Live, keyless; weather failure never discards pollutant forecast | Free tier subject to provider terms |
| CPCB / data.gov.in OGD | Official observed AQI | Disabled (`CPCB_ENABLED=false`, no key) | Enable only with a valid key; otherwise forecast-only with explicit unavailability | Free API key required |
| BigDataCloud reverse geocode | Coarse city/locality label | Client-side HTTPS call after user consent | Keyless third-party call with ~110 m coordinate rounding; failure is explicit | Verify provider usage limits |
| Mock forecast / mock CPCB | Local development only | Enabled by `MOCK_MODE=true`, `AUTO_SEED_MOCK=true` | **Forbidden in deployed environments** (`Settings` now fails startup) | None |
| Sample demo grounds | Local development only | Auto-seeded only in local mock mode | Demo-marked seed files refused in deployed environments | None |

No live paid provider call was made during implementation or automated testing.

---

## 2. Google Places API (New)

### 2.1 Configuration (`backend/.env.example`)

```
PLACES_PROVIDER=google
GOOGLE_PLACES_BASE_URL=https://places.googleapis.com/v1/places
GOOGLE_PLACES_API_KEY=                 # or GOOGLE_PLACES_SECRET_NAME for a secret manager
GOOGLE_PLACES_SECRET_PROVIDER=env      # env | secretsmanager | ssm
GOOGLE_PLACES_API_KEY_SECRET_NAME=
GOOGLE_PLACES_FIELD_MASK=places.id,places.displayName,places.formattedAddress,places.location,places.types,places.googleMapsUri,places.businessStatus,places.editorialSummary
GOOGLE_PLACES_MAX_RESULT_COUNT=20
GOOGLE_PLACES_TIMEOUT_SECONDS=10
PLACES_CACHE_TTL_SECONDS=300
PLACES_MAX_RESULTS=40
```

### 2.2 Requests

- `POST {base}:searchNearby` with `includedTypes` = `sports_club`, `athletic_field`, `sports_complex`, `stadium`, `park`; `locationRestriction.circle` built from the **user's actual coordinates** and the chosen radius (5/10/25/50 km).
- `POST {base}:searchText` for eight terms: cricket ground, cricket stadium, cricket academy, cricket practice nets, cricket training facility, sports complex cricket, athletic field cricket, sports club cricket. The optional `query` parameter replaces the eight terms with a single explicit text query.
- Headers: `Content-Type: application/json`, `X-Goog-Api-Key`, `X-Goog-FieldMask`. Only the fields in §2.1 are requested.
- One uncached discovery therefore issues at most **nine billable requests**. Results are cached in memory for `PLACES_CACHE_TTL_SECONDS` (default 300 s); `PLACES_MAX_RESULTS` caps returned facilities. No request is made while the provider is `none`.

### 2.3 Key handling

- The key is read server-side from `GOOGLE_PLACES_API_KEY` or Secrets Manager/SSM and cached in memory with a short TTL.
- Keys are never logged, returned in API responses, or sent to the frontend. Error normalization in `JsonHttpClient` excludes request headers.
- Google Maps Platform terms apply. Place data is held only in the in-memory TTL cache; it is never written to DynamoDB or the ground registry.

### 2.4 Attribution and limitations

Attribution string returned with every Google place:

> Place data © Google. Displayed results must follow Google Maps Platform terms; coverage is incomplete and does not guarantee that a facility exists or is open.

Cricket-specific place types are not assumed. Generic sports results are classified transparently; a generic sports complex is never presented as a confirmed cricket ground.

---

## 3. OpenStreetMap / Overpass (optional)

```
PLACES_PROVIDER=overpass
OVERPASS_BASE_URL=https://your-contracted-or-self-hosted-overpass.example/api/interpreter
OVERPASS_TIMEOUT_SECONDS=20
```

- Query uses `[out:json]` with `around:<radius_m>,<lat>,<lon>` over `sport=cricket`, cricket name matches, pitches, sports centres and stadiums.
- Attribution: © OpenStreetMap contributors (ODbL). Coverage gaps never produce an "no cricket grounds exist" claim.
- Public Nominatim is not used as a nearby-place search API. No website scraping is performed.

---

## 4. Data provenance rules

1. Every discovered item carries `provider`, `source_id`, stable `place_id`, `source_url`, `attribution`, `classification_reasons` and `limitations`.
2. `registration_status` distinguishes external discovery, provider-detail completeness, and actual VAYORA registration.
3. Environmental intelligence is fetched with the discovered place's own coordinates; observed CPCB AQI and modelled forecasts are always separate and labelled.
4. Missing data yields explicit `unavailable` sections. No synthetic value, copied reading, or fabricated score is substituted.
5. Identical cached evidence produces identical responses within the cache TTL.

---

## 5. Deployment note

This phase did **not** change `backend/infrastructure/template.yaml`. Enabling a places provider in a deployed environment requires an explicit, separately reviewed configuration change (parameter + Lambda environment variable + secret wiring). Until then, deployed discovery fails closed with `not_configured`, which is the intended safe default. Deployed settings also require `MOCK_MODE=false` and `AUTO_SEED_MOCK=false`; otherwise startup validation fails.

# Phase 6.3.6 — Provider Configuration (OpenStreetMap / Overpass)

**Project:** VAYORA (Clear Air Window)  
**Date:** 2026-12-18  
**Scope:** Configuration, operational status, search tags, radius rules, caching, licensing and limitations for OpenStreetMap Overpass discovery.

---

## 1. Provider inventory and status

| Provider | Used for | Default in repository | Status / cost |
| --- | --- | --- | --- |
| OpenStreetMap / Overpass API | Live nearby cricket-facility discovery | **Enabled by default**: `PLACES_PROVIDER=overpass`, `OVERPASS_BASE_URL=https://overpass-api.de/api/interpreter` | Public community service with usage limits; free, subject to Overpass/public-instance policies. Configurable primary and fallback endpoints. |
| Google Places API (New) | Removed in Phase 6.3.6 | **Not present** in settings, container, adapters or tests | Not used. |
| Open-Meteo Air Quality / Forecast | Modelled regional pollutant/weather forecast | Configured; selected when `MOCK_MODE=false` | Live, keyless; failures explicit. Not a discovery provider. |
| CPCB / data.gov.in OGD | Observed AQI | Disabled (`CPCB_ENABLED=false`) until a key is set | Observed data only where configured. Not a discovery provider. |
| BigDataCloud reverse geocode | Coarse city/locality label | Client-side HTTPS call after consent | Rounded coordinates (~110 m). Not a discovery provider. |
| Mock forecast / mock CPCB / sample grounds | Local development only | Local mock mode only | Forbidden in deployed environments by startup validation. |

Discovery radius is independent of the weather/AQI provider grid coverage. Environmental intelligence is checked on demand and never determines whether a discovered facility is listed.

---

## 2. Environment variables

```dotenv
# Discovery provider: overpass (default) or none (explicit not_configured).
PLACES_PROVIDER=overpass

# Primary Overpass endpoint (configurable).
OVERPASS_BASE_URL=https://overpass-api.de/api/interpreter

# Optional alternate endpoint used only when the primary fails.
# Example: OVERPASS_FALLBACK_BASE_URL=https://overpass.kumi.systems/api/interpreter
OVERPASS_FALLBACK_BASE_URL=

# Request timeout and shared HTTP policy
OVERPASS_TIMEOUT_SECONDS=25
HTTP_MAX_ATTEMPTS=3
HTTP_BACKOFF_BASE_SECONDS=0.5
HTTP_BACKOFF_MAX_SECONDS=8

# Result cache (in memory only) and limits
PLACES_CACHE_TTL_SECONDS=300
PLACES_MAX_RESULTS=40
PLACES_REPORT_MAX_LENGTH=1000
```

No API key is needed for public Overpass. No credentials are stored in frontend code. The frontend calls only the VAYORA backend.

---

## 3. Request behavior

- One HTTP query per uncached search. No polling, no scraping, no Nominatim nearby search.
- The query uses the validated user GPS coordinates and selected radius in metres (`5/10/25/50 km`, never above 50 km).
- Request headers include `Accept: application/json` and an identifying `User-Agent: VAYORA/1.0 (cricket facility discovery)`.
- Overpass `data` query:
  - all elements around the radius with `sport` containing `cricket`,
  - cricket `leisure=pitch`, `leisure=stadium`, `leisure=sports_centre`, `amenity=sports_centre`, `leisure=sports_club`, `club=sport` with cricket sport tags,
  - `cricket=yes|true|1`,
  - `name` containing cricket with mapped pitch/stadium/sports centre/sports club tags.
- `out center tags;` returns nodes (lat/lon) and ways/relations (centre). Elements without usable coordinates are ignored.
- Failover order: primary endpoint, then configured fallback. Failover triggers after normalized provider failure such as timeout, HTTP 429, HTTP 5xx/504 or network error.

---

## 4. Caching and limits

- Successful, partial and empty results are cached in process memory by provider, rounded coordinates (3 decimals), radius and optional text query for `PLACES_CACHE_TTL_SECONDS` (default 300 s).
- Unavailable/not-configured responses are not cached.
- Results are capped at `PLACES_MAX_RESULTS` (default 40) after radius filtering and nearest-first sorting.
- No search result is written to DynamoDB or the registered-ground repository.

---

## 5. Classification rules

| Classification | Evidence |
| --- | --- |
| `confirmed_cricket` | `sport` tag explicitly includes cricket, or explicit `cricket` tag is truthy. |
| `likely_cricket` | Name/description mentions cricket but no explicit cricket sport/cricket tag. |
| `general_sports` | Generic sports facility/pitch/stadium/centre/club tags or generic sports name without cricket evidence (e.g. football ground, sports complex). |
| `unverified` | No clear cricket or sports facility signal. |

Facility kinds (ground, stadium, academy, practice nets, training facility, sports complex, athletic field, sports club, other) are derived from the same OSM tags/name. Classification reasons and limitations are returned with every result. Generic football grounds and playgrounds are never labelled cricket grounds.

---

## 6. Licensing and attribution

- Data © OpenStreetMap contributors, available under the Open Database License (ODbL): https://www.openstreetmap.org/copyright
- API responses include the attribution string.
- The Grounds page displays the attribution text and a visible **© OpenStreetMap contributors** link to https://www.openstreetmap.org/copyright.
- Each discovered card links to its OpenStreetMap element (`https://www.openstreetmap.org/{type}/{id}`).

---

## 7. Coverage and operational limitations

- OpenStreetMap is community-maintained. Coverage is not exhaustive; many real cricket grounds may be unmapped or tagged incompletely.
- Zero results never prove that no cricket grounds exist nearby. The UI states that OSM coverage may be incomplete.
- Unnamed OSM elements are skipped because cards require a usable ground name (fallback to `operator` tag if present).
- Null-island coordinates and missing centres are excluded.
- No map view exists in the current frontend architecture; no map dependency was added. Results are shown in a sorted list.
- Public Overpass instances can be slow or rate-limited. Operators should monitor usage and configure a fallback endpoint or self-hosted/contracted Overpass if load grows.
- Manual city selection still filters registered grounds only; external discovery requires device coordinates.
- Discovered facilities remain unregistered until an administrator registers them through existing workflows.

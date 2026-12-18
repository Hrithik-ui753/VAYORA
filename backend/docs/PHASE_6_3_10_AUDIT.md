# Phase 6.3.10 Audit

## Real-data mode selection

Local real-data mode is selected by:

- `MOCK_MODE=false`
- `AUTO_SEED_MOCK=false`
- `STORAGE_BACKEND=memory` or `dynamodb`

When `MOCK_MODE=true`, `Container` uses:

- `MockForecastProvider`
- `MockObservedProvider`
- `LoggingPublisher`

and seeds three sample grounds when `AUTO_SEED_MOCK=true`.

When `MOCK_MODE=false`, `Container` uses:

- `OpenMeteoProvider`
- `CPCBOGDProvider`
- `SnsPublisher` (or configured publisher)

No automatic registry seeding occurs in real-data mode.

## Frontend connectivity

- Development API base URL default: `http://127.0.0.1:8000` (`frontend/src/api/client.ts`).
- Production builds require `VITE_API_BASE_URL`.
- Verified local backend: `http://127.0.0.1:8000`.

## Data provenance

- Forecast: `source=open_meteo_air_quality_api`, `source_type=modelled_forecast`, `is_mock=false`.
- Observed AQI: `source=cpcb_ogd_realtime_aqi`, `source_type=observed`, `is_mock=false`, but disabled by default because `CPCB_ENABLED=false` and no API key.
- Discovered places: provider `overpass_osm`, `registration_status=discovered_externally`, `is_registered=false`.
- Registered grounds: separate repository records. OSM facilities are never inserted.
- Synthetic mock values cannot appear in real-data mode because mock providers are not selected.

## Environmental data availability

Forecast:

- Live Open-Meteo request succeeded.
- Hayathnagar coordinates returned 48 hourly slots.
- Validation status: valid.
- Weather merge status: available.
- `is_mock=false`.

Observed AQI:

- CPCB/OGD is disabled in local configuration.
- No API key is configured.
- Provider reports `ProviderNotConfigured`.
- No observed value is substituted.

## Overpass reliability audit

Existing behavior:

- HTTP timeout: 120 seconds.
- Query timeout inside Overpass query: 90 seconds.
- Retryable statuses: 429, 500, 502, 503, 504 and 5xx.
- Retry-After is respected when provided.
- Exponential backoff is implemented.
- Optional jitter is configurable with default 0.0.
- Primary and configured fallback endpoints are tried in order.
- In-process cache TTL: 300 seconds.
- Cache key includes provider, rounded latitude, rounded longitude, radius, and query.
- Provider failures return `status=unavailable`; no synthetic fallback.
- Overpass timeout maps to `category=timeout`.
- Partial Overpass remarks are labeled partial or unavailable.
- Radius is limited to 5, 10, 25, 50 km; values above 50 km are rejected.

Observed live behavior:

- Hayathnagar 5 km: provider status `no_results`, count 0.
- Hayathnagar 10 km: request timed out at the client side.
- Hyderabad 5 km: public Overpass returned HTTP 502 after retries.
- Open-Meteo forecast for Hayathnagar succeeded with 48 slots.
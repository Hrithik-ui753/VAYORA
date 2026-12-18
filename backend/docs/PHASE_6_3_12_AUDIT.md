# Phase 6.3.12 Audit: Intelligent Provider Failover & Failure Classification

## Scope

This phase tightens Overpass failover so VAYORA only fails over for failures that are plausibly transient or provider-specific. No providers were added. No Google Places. No Redis, AWS deployment, scoring, auth, or booking changes.

## Inspected architecture

- `backend/app/services/places/base.py` - `PlacesProvider` protocol, `PlacesSearchResult`, `PlaceCandidate`.
- `backend/app/services/places/overpass.py` - `OverpassPlacesProvider`, endpoint list, cooldown, parsing.
- `backend/app/services/http_client.py` - `JsonHttpClient`, `ProviderError`, retry/backoff, status handling.
- `backend/app/services/discovery_service.py` - cache, in-flight deduplication, API mapping.
- `backend/app/config.py` - Overpass endpoint and cooldown settings.

## Provider architecture

- Single provider implementation: `OverpassPlacesProvider` (`overpass_osm`).
- Provider interface is `PlacesProvider` (Protocol). No multi-provider router exists.
- Endpoint selection: primary `overpass_base_url` plus optional `overpass_fallback_base_url`.
- Fallback is user-configured. By default it is unset, so there is no automatic second provider.
- The fallback is another Overpass API endpoint serving the same OpenStreetMap data. It is not an independent provider and must not be treated as independent capacity or used to bypass rate limits.

## Current failover sequence (before changes)

1. `OverpassPlacesProvider.search` builds the Overpass query.
2. It checks process-local cooldown.
3. It loops over configured endpoints.
4. For each endpoint it calls `JsonHttpClient.get_json`.
5. Any `ProviderError` was caught and the loop tried the next endpoint.
6. If all endpoints failed, cooldown may activate and `status=unavailable` is returned.
7. On success, cooldown resets and candidates are parsed.

## Conditions that triggered failover (before changes)

- Every `ProviderError`, including HTTP 400, invalid JSON, timeouts, network errors, rate limits, and server errors.
- This was too broad: permanent request failures and configuration problems were retried against another endpoint.

## Failure classification introduced

Categories:

- Transient transport: `timeout`, `network_error`.
- Retryable HTTP: `rate_limited` (429), `server_error` (5xx, including 502/503/504).
- Permanent request: `http_error` (4xx), `invalid_request`.
- Provider response: `invalid_response` (malformed JSON, missing fields, invalid structures).
- Configuration: `not_configured`, `configuration_error`.
- Valid empty response: successful HTTP 200 with zero matching facilities (not an error).

`ProviderError` now carries `failover_eligible`, derived from the category unless explicitly overridden.

## Failover policy

| Failure class | Retry | Failover | Notes |
|---|---|---|---|
| Transient transport | Yes, bounded | Yes | Timeout/network reset. |
| HTTP 429 | Yes, honors Retry-After | Conditional | Only if alternate is suitable and policy permits. |
| HTTP 502/503/504 and other 5xx | Yes, bounded | Yes | Provider-side. |
| HTTP 400 and other 4xx | No | No | Permanent request failure. |
| Invalid query/coordinates/radius | No (validated before request) | No | No request sent. |
| Missing/invalid configuration | No | No | Fail closed. |
| Valid empty response | No | No | Success with zero results. |
| Malformed provider response | No | No (automatic) | Classified as provider unavailable. |
| Unexpected programming exception | No | No | Surfaced as internal error. |

## Provider independence and usage policy

- Configured fallback is an Overpass API instance, not a separate provider.
- Both endpoints serve the same OpenStreetMap data and share similar public-service load characteristics.
- Automatic rotation to bypass rate limits is not performed.
- Requests to endpoints are sequential, never simultaneous.
- If no suitable alternative is configured, the limitation is reported rather than inventing one.
- Google Places remains excluded.

## Cooldown and cache interaction

- Successful non-empty results may be cached.
- Successful empty results may be cached for the configured TTL.
- Failures are never cached as successful results.
- Cooldown is checked before a provider call; cached successful results can still be returned while cooldown is active. This is normal cache behavior and is not a conversion of failure into `no_results`.
- Cooldown remains visible as `unavailable` on cache misses.

## Process-local limitations (unchanged)

- Deduplication and cooldown remain process-local.
- No cross-process coordination was introduced.
- No caller cancellation was added.

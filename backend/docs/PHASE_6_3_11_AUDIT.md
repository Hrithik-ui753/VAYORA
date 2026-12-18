# Phase 6.3.11 Audit: In-Flight Deduplication, Cache Isolation, and Independent Review

## Scope

This phase challenges the Phase 6.3.10 Overpass reliability controls. No feature work, scoring, authentication, booking, AWS deployment, Redis, or distributed coordination was added.

## Inspected implementation

- `backend/app/services/discovery_service.py`
- `backend/app/services/places/overpass.py`
- `backend/app/services/http_client.py`
- `backend/app/config.py`
- `backend/app/api/routes.py`
- `backend/app/container.py`
- `backend/tests/test_places_discovery.py`

## Concurrency model

- FastAPI routes are synchronous. Uvicorn runs them in its worker thread pool.
- `DiscoveryService.nearby_places` uses a process-local `threading.Lock` named `_inflight_lock`.
- The first caller for a cache key becomes the owner and performs provider search.
- Later callers with the same key register under the same lock, then wait on a `threading.Event`.
- The owner stores either a result or an exception, sets the event, and removes the in-flight entry.
- Provider cooldown uses a separate `threading.Lock` in `OverpassPlacesProvider`.

## Cache model

Cache key:

```python
(
    provider_name,               # getattr(provider, "name", "none")
    round(latitude, 3),          # Python round, 3 decimal places
    round(longitude, 3),         # Python round, 3 decimal places
    radius_km,                   # one of 5.0, 10.0, 25.0, 50.0
    clean_query or "",           # stripped and truncated to 120 characters
)
```

- TTL is `settings.places_cache_ttl_seconds` (default 300 seconds).
- Only `available`, `partial`, and `no_results` results are cached.
- `unavailable` results, including cooldown responses and provider failures, are not cached.
- Cache entries store a deep-copied JSON payload.
- Cache hits return deep copies, so callers cannot mutate shared state.
- Cache reads and writes are guarded by `_cache_lock`.

## Retry and cooldown model

- `JsonHttpClient` performs at most `max_attempts` attempts (default 3, maximum 8).
- Retryable conditions: HTTP 429, 500, 502, 503, 504, other 5xx, timeouts, and network errors.
- HTTP 429 honors `Retry-After`, capped by `backoff_max_seconds`.
- Backoff is exponential: `backoff_base_seconds * 2 ** (attempt - 1)`, capped by `backoff_max_seconds`.
- Optional jitter is uniform in `[0, backoff_jitter_seconds]` and capped by `backoff_max_seconds`.
- Malformed JSON or a non-object JSON body raises immediately without retry.
- Non-retryable HTTP statuses raise immediately.
- Overpass activates cooldown after `overpass_failure_threshold` failed upstream operations.
- During cooldown, Overpass returns `status=unavailable` and sends no traffic.
- Cooldown resets on a successful upstream response.

## Process-local scope

- Deduplication is per `DiscoveryService` instance.
- Cooldown is per `OverpassPlacesProvider` instance.
- Container construction creates one service and one provider per process.
- The protection is not shared across Uvicorn workers, processes, or backend instances.
- No Redis, DynamoDB, or external coordination was introduced.

## Initial findings before changes

1. `DiscoveryService._cache` was read and written without a lock.
2. In-flight cleanup was performed in success and exception branches, but not in a guaranteed `finally` block.
3. Expired cache entries were left in the dictionary.
4. The thread model does not support cancellation of waiting or initiating callers.
5. Cache TTL can mask a newly activated cooldown until the cached entry expires.

## Result of this phase

The first three findings were fixed. The last two are documented limitations. See the implementation, code review, and validation reports.
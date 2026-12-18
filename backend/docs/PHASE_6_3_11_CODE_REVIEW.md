# Phase 6.3.11 Independent Code Review

## Verdict

APPROVED WITH LIMITATIONS

No critical or high defects were found after the Phase 6.3.11 changes. The remaining items are process, cancellation, and cache-cooldown interaction limitations that are accepted for the current single-process architecture.

## Findings

### Critical

None.

### High

None.

### Medium

#### M-1: Deduplication and cooldown are process-local

- File and function: `backend/app/services/discovery_service.py`, `DiscoveryService.nearby_places`; `backend/app/services/places/overpass.py`, `OverpassPlacesProvider.search`.
- Reproduction: run two Uvicorn workers or two backend instances with identical requests.
- Evidence: state is held in instance attributes protected by `threading.Lock`.
- Impact: each process performs its own upstream requests and maintains its own cooldown.
- Fix or accepted limitation: accepted. No Redis or distributed coordination was introduced in this phase.
- Regression test: `test_process_local_instances_do_not_share_deduplication`.

#### M-2: No caller cancellation support

- File and function: `backend/app/services/discovery_service.py`, `DiscoveryService.nearby_places`.
- Reproduction: a waiting caller cannot cancel `threading.Event.wait()` through the current synchronous API.
- Evidence: waiting callers call `entry["event"].wait()` with no timeout and no cancellation token.
- Impact: an HTTP client disconnect does not cancel in-flight discovery work.
- Fix or accepted limitation: accepted for the current synchronous FastAPI route model. Async cancellation is not implemented.
- Regression test: none for cancellation; documented as a limitation.

#### M-3: Cache TTL can mask a newly activated cooldown

- File and function: `backend/app/services/discovery_service.py`, `DiscoveryService.nearby_places`.
- Reproduction: a successful result is cached, then Overpass enters cooldown before the cache TTL expires.
- Evidence: cache lookup occurs before provider search and returns the cached payload.
- Impact: callers may receive a cached result while Overpass is unavailable.
- Fix or accepted limitation: accepted. This is normal cache behavior and is not a conversion of provider failure into `no_results`.
- Regression test: `test_cooldown_does_not_report_no_results`.

#### M-4: Failover is attempted for every ProviderError

- File and function: `backend/app/services/places/overpass.py`, `OverpassPlacesProvider.search`.
- Reproduction: primary endpoint returns a non-retryable HTTP 400.
- Evidence: the loop catches `ProviderError` and tries the configured fallback.
- Impact: a second endpoint may receive a request that cannot succeed.
- Fix or accepted limitation: accepted. Current tests cover failover for timeout and HTTP 504. A future phase may restrict failover to retryable or server-side failures.
- Regression test: `test_endpoint_failover_uses_configured_alternate_when_primary_fails`.

### Low

#### L-1: Expired cache entries were retained

- File and function: `backend/app/services/discovery_service.py`, `DiscoveryService.nearby_places`.
- Reproduction: repeated requests after TTL expiry.
- Evidence before fix: expired entries remained in `_cache`.
- Impact: minor memory growth.
- Fix: expired entries are removed on read.
- Regression test: `test_cache_expiration_and_hits_are_thread_safe`.

#### L-2: Cache dictionary was not lock-protected

- File and function: `backend/app/services/discovery_service.py`, `DiscoveryService.nearby_places`.
- Reproduction: concurrent cache reads and writes.
- Evidence before fix: `_cache.get` and `_cache[cache_key] = ...` were unsynchronized.
- Impact: possible race on cache state.
- Fix: added `_cache_lock`.
- Regression test: `test_cache_expiration_and_hits_are_thread_safe`.

#### L-3: In-flight cleanup was not guaranteed

- File and function: `backend/app/services/discovery_service.py`, `DiscoveryService.nearby_places`.
- Reproduction: an unexpected exception in result construction.
- Evidence before fix: cleanup occurred in explicit branches only.
- Impact: waiters could remain blocked.
- Fix: cleanup now occurs in `finally`.
- Regression test: `test_exception_removes_inflight_entry`.

#### L-4: Coordinate normalization uses Python rounding

- File and function: `backend/app/services/discovery_service.py`, cache key construction.
- Reproduction: coordinates near a 3-decimal boundary.
- Evidence: `round(latitude, 3)` and `round(longitude, 3)` use banker's rounding.
- Impact: two close coordinates can share a key, but the minimum radius is 5 km, so the merge is not meaningful for search areas.
- Fix or accepted limitation: accepted and documented.
- Regression test: `test_normalized_coordinates_use_three_decimal_precision_for_deduplication`.

## Independent review summary

- Deduplication works across 10 concurrent callers with one upstream call.
- Waiting callers receive the same result or the same exception.
- In-flight entries are removed on success, timeout, HTTP failure, malformed response, and unexpected exception.
- Provider failures are not cached as empty results.
- Successful empty results are cached.
- Cache keys are isolated by latitude, longitude, radius, and query.
- Retry and jitter are bounded.
- Cooldown remains visible as `unavailable`.
- Protection is process-local and is not claimed to be distributed.
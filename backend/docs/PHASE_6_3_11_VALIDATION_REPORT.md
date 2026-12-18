# Phase 6.3.11 Validation Report

## Commands run

```text
cd backend && python -m pytest -q tests/test_places_concurrency.py tests/test_http_client.py
cd backend && for run in 1 2 3 4 5; do python -m pytest -q tests/test_places_concurrency.py; done
cd backend && python -m pytest -q --ignore=tests/test_dynamodb_history_filter_pagination.py
cd frontend && npm run test -- --run
cd frontend && npm run lint
cd frontend && npm run build
cd . && git diff --check
```

## Results

- `test_places_concurrency.py` + `test_http_client.py`: 25 passed.
- `test_places_concurrency.py` repeated 5 times: 19 passed each run.
- Full available backend suite: 468 passed, 1 warning.
- Frontend tests: 24 files, 216 tests passed.
- ESLint: 0 warnings, 0 errors.
- Production build: passed.
- `git diff --check`: no whitespace errors.

## Test matrix

| Area | Test | Result |
|---|---|---|
| Identical simultaneous requests | `test_ten_identical_requests_make_one_upstream_call` | Pass |
| Different radii | `test_different_radii_are_independent` | Pass |
| Different coordinates | `test_different_coordinates_do_not_share_results` | Pass |
| Normalized coordinates | `test_normalized_coordinates_use_three_decimal_precision_for_deduplication` | Pass |
| Concurrent failure | `test_concurrent_callers_during_failure_all_receive_failure_and_no_hang` | Pass |
| Retry interaction | `test_retry_happens_once_for_shared_request` | Pass |
| Successful cleanup | `test_successful_completion_removes_inflight_entry` | Pass |
| Exception cleanup | `test_exception_removes_inflight_entry` | Pass |
| Provider failure cleanup | `test_http_429_and_5xx_provider_failures_remove_entry` | Pass |
| Completion race | `test_request_arriving_as_previous_operation_completes_does_not_hang` | Pass |
| Cache expiration | `test_cache_expiration_and_hits_are_thread_safe` | Pass |
| Empty result cache | `test_successful_empty_result_is_cached` | Pass |
| Failure not cached | `test_provider_failures_are_not_cached` | Pass |
| Cache metadata | `test_cache_hits_preserve_coordinate_and_radius_metadata` | Pass |
| Cache isolation | `test_cache_does_not_leak_between_locations` | Pass |
| Query cache key | `test_query_parameter_is_part_of_cache_key` | Pass |
| Cooldown status | `test_cooldown_does_not_report_no_results` | Pass |
| Cooldown expiry | `test_cooldown_expiry_allows_new_upstream_request` | Pass |
| Process-local scope | `test_process_local_instances_do_not_share_deduplication` | Pass |
| HTTP max attempts | `test_max_attempts_are_bounded_and_reported` | Pass |
| HTTP backoff | `test_retries_with_exponential_backoff_and_succeeds` | Pass |
| HTTP non-retryable | `test_non_retryable_status_fails_immediately` | Pass |
| HTTP Retry-After | `test_retry_after_header_is_honored_within_maximum` | Pass |
| HTTP timeout | `test_timeout_is_retryable_and_bounded` | Pass |
| HTTP jitter | `test_jitter_is_added_within_configured_bounds` | Pass |

## Live behavior observed

- 10 identical concurrent discovery requests resulted in 1 upstream provider call.
- Concurrent timeout callers received `TimeoutError` and did not hang.
- Cooldown responses reported `unavailable`, not `no_results`.
- Cooldown expiry allowed a new upstream request.

## Pre-existing limitations not changed

- `backend/tests/test_dynamodb_history_filter_pagination.py` has an IndentationError and was excluded.
- `moto` is not installed, so moto-dependent DynamoDB tests were not run.
- CPCB observed AQI remains unconfigured.
- Public Overpass may still time out or return HTTP 502.

## Final counts

- Backend: 468 passed, excluding the pre-existing broken file.
- Frontend: 24 files, 216 tests passed.
- New backend tests: 25 passed.
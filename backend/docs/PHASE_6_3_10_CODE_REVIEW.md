# Phase 6.3.10 Independent Code Review

## Scope

Reviewed:

- `backend/app/config.py`
- `backend/app/services/http_client.py`
- `backend/app/services/places/overpass.py`
- `backend/app/services/discovery_service.py`
- `backend/.env.example`
- Existing tests for discovery, HTTP retry, Open-Meteo, and CPCB.

## Findings

### Critical

None.

### High

None.

### Medium

1. File: `backend/app/services/discovery_service.py`, method `nearby_places`.
   - Evidence: concurrent requests now share an in-flight entry.
   - Impact: A slow provider call blocks duplicate callers, but this is intended to prevent duplicate upstream requests.
   - Risk: If an owner thread is interrupted unexpectedly, waiters could wait indefinitely.
   - Mitigation: The implementation releases the in-flight entry in both success and exception paths.
   - Status: Accepted.

2. File: `backend/app/services/places/overpass.py`, method `search`.
   - Evidence: cooldown state is process-local.
   - Impact: In a multi-process deployment, each process tracks its own failure count.
   - Risk: Cooldown is not global across instances.
   - Mitigation: This is acceptable for the current single-process local and Lambda-per-instance model. A shared store would be needed for global cooldown.
   - Status: Documented limitation.

### Low

1. File: `backend/app/services/http_client.py`.
   - Evidence: jitter defaults to 0.0.
   - Impact: Existing deterministic backoff behavior is unchanged unless configured.
   - Status: Accepted; documented as configurable.

## Production safety

- No synthetic fallback was introduced.
- No automatic OSM-to-registry insertion was introduced.
- Radius remains limited to 50 km.
- CORS remains exact-origin.
- Real-data mode fails closed in deployed environments.
- No authentication or AWS changes were made.

## Conclusion

The reliability changes are bounded and preserve existing behavior. Provider outages remain visible. No synthetic data is introduced.
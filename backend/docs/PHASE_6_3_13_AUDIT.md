# Phase 6.3.13 Audit: Ground Verification & Registry Enrichment

## Scope

Audit of the existing codebase before implementing ground verification. No implementation performed yet.

## Files inspected

- `backend/app/models/ground.py`
- `backend/app/repositories/base.py`
- `backend/app/repositories/memory_repository.py`
- `backend/app/repositories/dynamodb_repository.py`
- `backend/app/api/auth.py`
- `backend/app/services/auth.py`
- `backend/app/services/discovery_service.py`
- `backend/app/services/places/base.py`
- `backend/app/services/places/overpass.py`
- `backend/app/container.py`
- `backend/app/main.py`
- `backend/app/config.py`
- `frontend/src/pages/GroundsPage.tsx`
- `frontend/src/api/index.ts`
- Existing tests under `backend/tests/` and `frontend/src/test/`.

## Existing reusable components

- `Ground` / `GroundCreate` models and validation.
- `Repository.put_ground(overwrite=False)` for idempotent creation.
- Memory and DynamoDB repositories with conditional writes.
- Cognito JWT verification (`TokenVerifier`, `AuthenticatedUser`).
- Admin authorization (`require_admin_user`, `admin` group).
- Discovery service with OSM classification and provenance.
- Frontend API client and auth handling.

## Missing verification capabilities

- No discovery-record persistence; discovery results are ephemeral.
- No verification lifecycle or admin endpoints.
- No duplicate-detection storage.
- No admin verification UI.
- No separation between discovered and registered grounds in storage.

## Security considerations

- Admin identity must come from verified JWT claims, never request body.
- Public endpoints must not expose verification notes or admin IDs.
- State transitions need server-side validation and conditional writes.

## Duplicate-ground risks

- OSM elements can repeat; stable source ID (type/id) needed.
- Similar names/coordinates require manual review, not automatic merge.
- Concurrent registration needs conditional writes.

## Data-model compatibility

- Registered grounds use `grounds` table; discovery records should reuse the same table with a `record_type` discriminator to avoid new AWS resources.
- Existing `all-grounds-index` can filter by `record_type`.

## Admin role sufficiency

- Existing `admin` group check is sufficient; no new role needed.

## Repository pattern support

- Existing conditional-write patterns support safe enrichment.
- No table scans; Query-based access required.

## Conclusion

Audit complete. Implementation can proceed using existing repository abstractions and auth controls, reusing the grounds table with a record-type discriminator.

# Phase 5.1.4 — SNS Lifecycle Management, Unsubscribe and Automated Testing Report

Date: 2026-12-16

## 1. Executive summary

Phase 5.1.4 closes the SNS subscription lifecycle risks identified in the Phase 5.1.3 audit without deploying or modifying live AWS resources.

Implemented changes:

- Hardened `SnsSubscriptionManager` with paginated topic inspection, endpoint and filter-policy verification, explicit `PendingConfirmation` handling, real ARN validation, normalized AWS errors, and idempotent unsubscribe.
- Added explicit subscription lifecycle states and conditional/CAS lifecycle updates.
- Added stable authenticated ownership using the validated Cognito `sub` claim, with admin override following existing group authorization.
- Added `DELETE /notifications/subscribe/{ground_id}` for secure, idempotent unsubscribe.
- Excluded every non-`ACTIVE` lifecycle state from alert publishing.
- Added SNS manager, lifecycle, ownership, idempotency, concurrency, publishing-eligibility, API and DynamoDB tests.
- Connected unsubscribe and lifecycle messaging to the Notifications page.
- Scoped new SNS IAM permissions to the existing `AlertsTopic` and added the DELETE API event to the SAM template.
- Documented schema, migration, ownership and static-versus-dynamic subscription constraints.

No AWS deployment, live SNS call or live email delivery was performed.

## 2. Existing lifecycle problems

The Phase 5.1.3 audit found:

1. **Inactive preferences still received SNS messages.** Deactivating a DynamoDB preference did not remove or pause its SNS subscription, so SNS could still deliver messages matching another active subscriber on the same ground.
2. **Registration was not idempotent.** Concurrent or retried `Subscribe` calls could create duplicate SNS subscriptions before an ARN was stored.
3. **`PendingConfirmation` could be stored as an ARN.** SNS email subscriptions can return the literal `PendingConfirmation` instead of a real subscription ARN. Treating it as an ARN hid pending state and could skip later registration.
4. **No unsubscribe or cleanup path existed.** Old subscriptions remained after preference changes or deactivation.
5. **No ownership field existed.** The preference key did not identify the authenticated user, and email address alone is not proof of ownership.
6. **Static and dynamic subscriptions could overlap.** A CloudFormation-managed filtered email subscription and a dynamic application subscription for the same recipient and ground could deliver duplicates.
7. **No unit tests covered `SnsSubscriptionManager`.**

## 3. New lifecycle state model

`NotificationSubscription` keeps the existing `active` boolean for API compatibility and adds:

- `owner_sub: str | None` — validated Cognito `sub`, or `None` for legacy records.
- `lifecycle_state: SubscriptionLifecycle` — defaults to `ACTIVE` on read for legacy records.
- `registration_started_at: datetime | None` — timestamp used for the registration claim timeout.

States and meanings:

| State | Meaning | Participates in publishing? |
| --- | --- | --- |
| `PENDING_REGISTRATION` | A request has claimed registration and SNS registration is in progress or was interrupted. `registration_started_at` prevents duplicate work for 120 seconds. | No |
| `PENDING_CONFIRMATION` | SNS reports the email subscription as awaiting recipient confirmation. No real ARN is stored. | No |
| `ACTIVE` | A real SNS subscription ARN is stored and the preference is enabled. | Yes |
| `UNSUBSCRIBING` | Deactivation was requested, `active` is already `false`, and SNS unsubscribe must be completed or retried. | No |
| `INACTIVE` | Unsubscribed or disabled, with no stored real subscription ARN. | No |
| `REGISTRATION_FAILED` | SNS registration failed or returned an unusable response. The preference can be retried by submitting again. | No |
| `CLEANUP_REQUIRED` | An existing SNS subscription conflicts, has an invalid/unavailable ARN, is pending, or cannot be safely removed. Manual reconciliation is required. | No |

Lifecycle changes use optimistic locking through the existing `version` field and conditional DynamoDB writes. `_cas_update` retries conflicts by re-reading the record and applying only the requested fields, so unrelated preference edits are not overwritten. `_claim_registration` uses a conditional CAS update to claim `PENDING_REGISTRATION` and a 120-second timeout to allow safe retry after an interrupted attempt.

`list_subscriptions(active_only=True)` now returns records only when `active` is true **and** `lifecycle_state == "ACTIVE"`. This is enforced in both the in-memory and DynamoDB repositories. Legacy records without a stored lifecycle state validate as `ACTIVE` through the model default, preserving existing behavior while authenticated self-service unsubscribe still fails closed when ownership is absent.

## 4. Idempotent registration implementation

`SnsSubscriptionManager.ensure_email_subscription` now:

1. Normalizes the email with the existing backend convention (`strip().lower()`).
2. Requires configured `SNS_TOPIC_ARN`; otherwise raises a non-retryable `ProviderError` (`not_configured`).
3. Lists all topic subscriptions with `ListSubscriptionsByTopic`, following `NextToken` with a seen-token check and a 1000-page safety limit.
4. Matches only `email` protocol subscriptions whose normalized endpoint equals the normalized recipient.
5. For matching subscriptions:
   - `PendingConfirmation` subscription ARN values are remembered as pending and are not duplicated.
   - Real ARNs are checked with `GetSubscriptionAttributes`.
   - The filter policy must use `MessageAttributes` scope with exactly `{"ground_id": [<ground_id>]}` to reuse the subscription.
   - A policy that overlaps the ground, has a different scope, or is invalid returns `CLEANUP_REQUIRED` instead of creating another duplicate.
   - A subscription for a different ground does not block creating the requested ground subscription.
6. If no exact reusable subscription exists, calls `Subscribe` with an explicit `FilterPolicy` and `FilterPolicyScope`, and `ReturnSubscriptionArn=True`.
7. Handles the response explicitly:
   - Missing, null or malformed `SubscriptionArn` raises a non-retryable `invalid_response` error.
   - The literal `PendingConfirmation` returns `PENDING_CONFIRMATION` with no ARN.
   - A value that is not a real SNS ARN raises `invalid_response`.
   - A real ARN returns `ACTIVE` with the ARN.

At service level, repeated `subscribe` requests for an active preference skip SNS registration. A recent `PENDING_REGISTRATION` claim returns the pending state without calling SNS again. After the claim timeout, a retry can claim registration again. Failed registrations become `REGISTRATION_FAILED` and can be retried safely by submitting the preference again. `CLEANUP_REQUIRED` is returned as HTTP 409 rather than false success.

AWS errors are normalized to safe `ProviderError` categories: throttling (`throttled`, retryable), access denied (`access_denied`, non-retryable), invalid parameter (`invalid_parameter`, non-retryable), not found (`not_found`, non-retryable), botocore network/timeout errors (`network_error` / `timeout`, retryable), and generic AWS service errors (`aws_error`, retryable). Errors are surfaced to the API as 503 with code `SNS_REGISTRATION_FAILED` or 409 cleanup errors; they are never swallowed or reported as success.

## 5. Pending confirmation handling

- `PendingConfirmation` is never stored in `sns_subscription_arn`.
- Pending registrations use `lifecycle_state = PENDING_CONFIRMATION`, `active = false`, and `sns_subscription_arn = null`.
- A repeated subscribe request returns the pending state and does not create another SNS subscription.
- Pending subscriptions are excluded from publishing.
- An unsubscribe request while pending confirmation transitions the preference to `CLEANUP_REQUIRED` with `active = false` and HTTP 409 `SNS_CLEANUP_REQUIRED`, because SNS does not expose a real ARN that can be passed to `Unsubscribe`.
- The Notifications page displays that email confirmation is pending and that no alerts are delivered until confirmation.

## 6. Ownership and authorization model

- In authenticated mode, ownership is the validated Cognito `sub` claim returned by `require_authenticated_user` / `TokenVerifier`. Groups from the verified token determine admin access (`admin` group).
- In local auth-disabled mode, ownership uses the fixed local owner identifier `local-development`. This matches local-only behavior and is not used when Cognito auth is enabled.
- New preferences store `owner_sub`. Existing legacy records with `owner_sub = None` are not automatically assigned ownership from an unverified email.
- `POST /notifications/subscribe`:
  - Requires authentication when auth is enabled.
  - Rejects a non-admin request whose payload email does not match the verified token email (case-insensitive).
  - Rejects updating an existing preference owned by a different `sub` unless the caller is an admin.
  - Preserves a legacy record's missing owner rather than inferring ownership.
- `DELETE /notifications/subscribe/{ground_id}`:
  - Requires authentication when auth is enabled.
  - Resolves the caller's own record through `find_subscription_by_owner(ground_id, owner_sub)`.
  - A fallback lookup by verified token email is used only to distinguish ownership failures: if the record is legacy (`owner_sub = None`) it returns 403 `OWNERSHIP_UNVERIFIED`; if owned by another user it returns 403 `FORBIDDEN`. It is not used to authorize access.
  - Only admins may supply the `email` query parameter to target another recipient.
  - Missing records return 404 `SUBSCRIPTION_NOT_FOUND`.
- `find_subscription_by_owner` prefers an active record, then the newest updated record, and requires no DynamoDB key or GSI change. Both memory and DynamoDB repositories use the same selection rule.
- API responses exclude `owner_sub` and expose only the caller's own subscription (or the admin-targeted subscription during an admin operation). No endpoint lists other users' preferences.

Legacy/admin reconciliation procedure (runbook, not executed):

1. Perform a read-only audit of notification records where `owner_sub` is absent or null. Exclude recipient email values from logs.
2. Verify the owner out of band before changing ownership. Do not infer ownership from an email address alone.
3. For an immediate delivery stop, an admin can call `DELETE /notifications/subscribe/{ground_id}?email=<target>` to trigger the same safe unsubscribe lifecycle. This does not assign ownership.
4. To let a legacy user self-service later, a controlled migration must either backfill `owner_sub` with the verified Cognito `sub` or remove the legacy record after the SNS subscription is confirmed removed, so the user can create a fresh owned preference. Do not auto-backfill from request input.
5. Re-run discovery after reconciliation and verify that no duplicate static/dynamic subscription remains.

## 7. Unsubscribe API contract

Route: `DELETE /notifications/subscribe/{ground_id}`

- Path parameter: `ground_id` matching the existing ground ID pattern.
- Query parameter: `email` (optional; admin only, maximum 254 characters).
- Authentication: required when auth is enabled; enforced by API Gateway Cognito authorizer and backend token verification.
- Success response: HTTP 200 with the standard API envelope and the updated subscription object.
  - Existing subscription fields are preserved.
  - Additive fields: `lifecycle_state` and `can_unsubscribe`.
  - `owner_sub` is not included.
  - Successful unsubscribe returns `active = false`, `lifecycle_state = "INACTIVE"`, and `sns_subscription_arn = null`.
- Idempotency: repeating unsubscribe on an already `INACTIVE` record with no ARN returns the same inactive record without another SNS call.
- Errors:
  - 401 `UNAUTHENTICATED` when authentication is missing or invalid.
  - 403 `FORBIDDEN` for another user's owned preference or a non-admin using the `email` parameter.
  - 403 `OWNERSHIP_UNVERIFIED` for a legacy record without an owner identifier.
  - 404 `SUBSCRIPTION_NOT_FOUND` when no matching preference exists for the caller.
  - 409 `SNS_CLEANUP_REQUIRED` when the record has a pending/invalid ARN or cleanup is required.
  - 503 `SNS_UNSUBSCRIBE_FAILED` when SNS unsubscribe fails; the preference remains retryable in `UNSUBSCRIBING` (or moves to `CLEANUP_REQUIRED` for invalid-parameter/invalid-response failures).
- The Notifications page calls this endpoint only after a confirmation step.

## 8. Partial-failure and retry behavior

SNS and DynamoDB are not atomic. The sequence is designed so that delivery is stopped before SNS removal is attempted and failures remain visible.

Unsubscribe sequence:

1. Verify ownership/authorization.
2. If `INACTIVE` with no ARN, return idempotently.
3. If no real ARN is stored (including `PendingConfirmation`), conditionally set `CLEANUP_REQUIRED`, `active = false`, and return HTTP 409. An invalid ARN is never sent to SNS `Unsubscribe`.
4. Conditionally set `lifecycle_state = UNSUBSCRIBING` and `active = false` before calling SNS. Publishing excludes this state immediately.
5. Call SNS `Unsubscribe` with the real ARN.
6. On success or SNS "not found" (`ALREADY_UNSUBSCRIBED`), conditionally set `INACTIVE`, `active = false`, clear `sns_subscription_arn`, and return success.
7. On AWS failure, keep `UNSUBSCRIBING` (unless the failure is invalid parameter/invalid response, which moves to `CLEANUP_REQUIRED`) and return 503. A repeated request retries from the preserved state.
8. On repeated CAS conflict, re-read and retry up to the existing CAS limit; return 409 `SUBSCRIPTION_CONFLICT` if still unresolved.

Registration failure behavior:

- A failed SNS registration sets `REGISTRATION_FAILED`, `active = false`, clears the claim timestamp, and returns 503. Re-submitting retries safely.
- A concurrent or interrupted registration remains in `PENDING_REGISTRATION` until the 120-second claim timeout allows another attempt.
- `CLEANUP_REQUIRED` requires operator/admin reconciliation; the service does not silently delete unknown or conflicting subscriptions.

## 9. SNS manager test coverage

New test files:

- `backend/tests/test_sns_manager.py` — 19 tests.
- `backend/tests/test_notification_lifecycle.py` — 15 tests.

Additional coverage added to `backend/tests/test_api.py` (5 new API tests), `backend/tests/test_dynamodb_repository.py` (1 new DynamoDB test), and `backend/tests/test_infrastructure.py` (expanded IAM/event assertions).

Coverage includes:

- Registration: new subscription, reuse of existing active subscription, existing pending confirmation, `PendingConfirmation` response, valid ARN response, conflicting filter policy, invalid/filter-less response, invalid ARN, registration failure and retry, throttling/access-denied/invalid-parameter/network-error mapping, missing topic configuration, pagination.
- Concurrency and idempotency: repeated subscribe, recent pending claim not duplicated, interrupted registration retry after timeout, CAS/conditional-write conflict retry, cleanup-required result not reported active.
- Unsubscribe: successful removal, already removed, missing/invalid ARN handling without calling SNS, pending confirmation requiring cleanup, failure and retry, repeated unsubscribe idempotency, publishing exclusion during `UNSUBSCRIBING`.
- Security: unauthenticated request, own preference unsubscribe, cross-user rejection, admin targeted unsubscribe, non-admin target rejection, legacy unowned preference fail-closed, `owner_sub` not exposed.
- Publishing eligibility: only `ACTIVE` lifecycle participates; `PENDING_CONFIRMATION`, `INACTIVE`, `UNSUBSCRIBING`, `CLEANUP_REQUIRED` and `REGISTRATION_FAILED` are excluded.
- DynamoDB: owner lookup, active lifecycle filtering, legacy item without `lifecycle_state` read as `ACTIVE`.

All tests are deterministic and use in-memory repositories, fake SNS clients/registrars, or moto. No real AWS calls or email delivery occur.

## 10. Frontend integration

Updated:

- `frontend/src/types/index.ts`: added `NotificationLifecycleState`, optional `lifecycle_state` and `can_unsubscribe`.
- `frontend/src/api/index.ts`: added `unsubscribeNotifications(groundId)` using `DELETE /notifications/subscribe/{groundId}`.
- `frontend/src/pages/NotificationsPage.tsx`:
  - Shows the lifecycle state when returned by the backend.
  - Explains pending confirmation, cleanup-required, unsubscribing and registration-failed states.
  - Shows an unsubscribe action only when the backend returns `can_unsubscribe` and the state is not `INACTIVE`.
  - Adds a confirmation step before calling the API.
  - Shows loading (`Unsubscribing...`), success and error states, including 401 and 403 messages.
  - Does not fabricate saved preference history or list other users' preferences.
- `frontend/src/test/notificationsPage.test.tsx`: added tests for pending confirmation, cleanup state, confirmation/loading/success unsubscribe, and unsubscribe permission error.

Limitation: no secure endpoint lists a user's existing preferences. The page displays the state returned by the latest subscribe or unsubscribe response only.

## 11. DynamoDB schema and migration implications

- No partition key, sort key or GSI change was made. Notification preferences remain keyed by `ground_id` (partition) and `subscription_id` (sort), where `subscription_id` is the existing hash of the normalized recipient email.
- New optional attributes are persisted on new/updated records: `owner_sub`, `lifecycle_state`, and `registration_started_at`.
- Legacy records missing `lifecycle_state` and `owner_sub` validate with `lifecycle_state = ACTIVE` and `owner_sub = None`, preserving existing publishing behavior.
- `find_subscription_by_owner` queries the existing ground partition with an owner filter; no new index is required. The number of preferences per ground is expected to remain small.
- Required data migration: none for schema correctness. A data reconciliation migration is recommended for legacy records before self-service unsubscribe is expected to work for those records. Ownership must only be backfilled after out-of-band verification; it must not be inferred from an email address.
- Because the key remains per email hash, one owner could have more than one record for the same ground if the recipient email changes. Unsubscribe resolves the active/newest owned record; a dedicated list endpoint or owner-based uniqueness constraint would require a future schema/index change.

## 12. IAM and SAM changes

`backend/infrastructure/template.yaml`:

- API Lambda SNS permissions now include:
  - `sns:Subscribe`
  - `sns:Unsubscribe`
  - `sns:ListSubscriptionsByTopic`
  - `sns:GetSubscriptionAttributes`
- All four actions remain scoped to `!Ref AlertsTopic`. No wildcard resource permission was added.
- Ingest Lambda keeps `sns:Publish` scoped to `!Ref AlertsTopic`.
- Added `UnsubscribeNotifications` API event: `DELETE /notifications/subscribe/{ground_id}` with the existing `VayoraCognitoAuthorizer`.
- CORS `allow_methods` in the FastAPI app now includes `DELETE`; the template has no separate API Gateway CORS method configuration.
- Topic encryption configuration is unchanged.

Static versus dynamic subscription ownership:

- `AlertEmailFilteredSubscription` is an operator-managed CloudFormation resource. It exists only when both notification email and ground filter parameters are configured, and it has no DynamoDB `owner_sub` or preference record.
- Dynamic application subscriptions are created by `SnsSubscriptionManager` and tracked by `NotificationSubscription.sns_subscription_arn` and lifecycle state.
- A comment in the template now states that the static recipient must be dedicated and must not also be used for self-service preferences.
- The dynamic manager may reuse an exact matching confirmed SNS subscription (including one created manually or statically) if endpoint and filter policy match, avoiding a duplicate. If an existing subscription overlaps but does not exactly match the single-ground filter, registration returns `CLEANUP_REQUIRED` instead of creating an overlapping duplicate.
- To avoid unintended overlap, operators should use a dedicated static operations recipient or remove/disable the static subscription through CloudFormation before onboarding that recipient through the dynamic flow. No live stack change was performed.

## 13. Actual build and test results

Verification executed after the final changes:

| Check | Command | Result |
| --- | --- | --- |
| Backend compile | `python -m compileall -q app scripts tests` | PASS (exit 0) |
| Backend tests | `python -m pytest -q` | PASS — 258 passed, 1 warning |
| Frontend tests | `npm run test:run` | PASS — 9 test files, 47 tests passed |
| Frontend build | `npm run build` | PASS — production build completed |
| Frontend lint | `npm run lint` | PASS — 0 warnings, 0 errors |
| SAM validate | `sam validate --lint --region ap-south-1` | PASS — valid SAM template |
| SAM build | `sam build` | PASS — build succeeded |

Baseline before this phase was 218 backend tests and 43 frontend tests. New backend coverage adds 40 tests (19 manager, 15 lifecycle/ownership/publishing, 5 API, 1 DynamoDB) plus expanded infrastructure assertions; frontend adds 4 tests.

No AWS deployment or live AWS verification was run. `sam build` artifacts were generated locally under `backend/infrastructure/.aws-sam/`.

## 14. Remaining limitations

- **No secure preference list endpoint.** Users can manage the preference returned by the latest operation but cannot list all saved preferences yet. The frontend does not invent saved history.
- **No automated SNS reconciliation job.** `CLEANUP_REQUIRED`, orphan subscriptions and pending-confirmation cleanup still require administrator/operator reconciliation.
- **Pending confirmations cannot be unsubscribed through SNS `Unsubscribe`.** SNS does not provide a real ARN for those entries, so the API marks them `CLEANUP_REQUIRED` and stops DynamoDB publishing eligibility.
- **No shared SNS/DynamoDB transaction.** Claim timeouts reduce duplicate registration windows, but external actors or the static CloudFormation resource can still create overlapping subscriptions outside application CAS control.
- **Static subscription overlap is an operational responsibility.** The template comment and report define the ownership boundary, but a dedicated static operator recipient is still required to guarantee no duplicate delivery.
- **Owner lookup scans one ground partition.** No GSI was added; this is acceptable for the current per-ground preference count but should be revisited if preference volume grows or a list endpoint is added.
- **Multiple email records per owner/ground remain possible by schema design.** The primary key is still based on the normalized email hash, not the owner identity.
- **Local auth-disabled mode uses a fixed local owner.** Ownership and admin checks are fully enforced only when Cognito authentication is enabled.
- **No live AWS or email delivery verification.** All SNS behavior was verified with deterministic fakes/mocks and repository tests.

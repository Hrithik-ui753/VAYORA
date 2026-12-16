# Phase 5.2 — Security and Authentication Audit

Date: 2026-12-16

## 1. Executive summary

Phase 5.2 audited VAYORA's Cognito authentication, JWT verification, authorization, notification ownership, endpoint protection, frontend token handling, and AWS IAM/SAM configuration. No AWS deployment, live Cognito operation, live AWS API call, or credential request was made.

Confirmed issues fixed in this phase:

1. **Cognito access-token versus ID-token validation was wrong.** The verifier required an `aud` claim and did not require `token_use == "access"` or validate `client_id`. Real Cognito access tokens could be rejected, while validly signed ID tokens could be accepted.
2. **Deployed environments could silently run with authentication disabled.** Missing or partial Cognito configuration caused `auth_enabled` to become false. Deployed configuration now fails closed.
3. **Signing key ID handling was too loose.** A token without `kid` could select the first trusted JWKS key. JWKS key selection, caching, rotation refresh, and provider failures are now strict and fail closed.
4. **Malformed claims were not rejected consistently.** Malformed group/email/numeric claims could be accepted or cause an unhandled error. Claims are now validated explicitly.
5. **Legacy ownerless preferences could still be updated through subscribe.** Self-service updates now fail closed with `OWNERSHIP_UNVERIFIED`; admin override remains available.
6. **Deployed CORS defaults were weak.** The template defaulted to a localhost origin and did not reject wildcard origins. Deployed stages now require explicit wildcard-free origins.
7. **Frontend protected requests did not guard missing or expired tokens before fetch.** Protected API helpers now require a valid in-memory access token, and access-token expiry is tracked in memory.

All 310 backend tests and 55 frontend tests pass. SAM validation and build pass. No live Cognito or AWS verification was possible.

## 2. Existing authentication architecture

- **Cognito resources:** `UserPool`, `UserPoolClient` (no client secret, user-password and refresh auth flows), and the `admin` `UserPoolGroup` are created by `backend/infrastructure/template.yaml`.
- **Frontend login:** `frontend/src/auth/cognito.ts` calls Cognito `InitiateAuth` with `USER_PASSWORD_AUTH` and stores access, ID, and refresh tokens in a module-level variable only. `AuthContext` exposes sign-in/sign-out state and registers `getAccessToken` with the API client.
- **API request:** `frontend/src/api/client.ts` sends `Authorization: Bearer <access token>` when a token getter returns a token.
- **Gateway protection:** The SAM template attaches `VayoraCognitoAuthorizer` to explicit write events `CreateGround` (`POST /grounds`), `SubscribeNotifications` (`POST /notifications/subscribe`), and `UnsubscribeNotifications` (`DELETE /notifications/subscribe/{ground_id}`). The catch-all `ApiProxy`/`ApiRoot` events remain unauthenticated at API Gateway because public read endpoints use them; application-level checks are authoritative.
- **Backend verification:** `app/api/auth.py` extracts the bearer token; `app/services/auth.py` verifies it and returns `AuthenticatedUser` (`sub`, optional `email`, validated `groups`, claims). `require_admin_user` permits admin access only when the verified `groups` list contains `admin`.
- **Application auth mode:** Local development without Cognito settings runs with authentication disabled. The deployed template sets `DEPLOYMENT_TARGET=aws`; new config validation requires Cognito in deployed or non-local environments.
- **Ownership:** Notification preferences store `owner_sub` from the validated Cognito `sub` (or the fixed local owner in auth-disabled local mode). API responses exclude `owner_sub`. Legacy records with no owner fail closed for self-service subscribe and unsubscribe.
- **Protected and public endpoints:** Public read endpoints remain intentionally public. Writes require authentication, and ground creation requires admin. Full detail is in section 7.

## 3. JWT verification audit

Checked against `backend/app/services/auth.py` and `PyJWT` 2.15.1 behavior:

| Check | Before | After |
| --- | --- | --- |
| Signature against Cognito JWKS | RSA key from JWKS or test static key; no cache/failure normalization | RSA key from trusted JWKS; cache with 300 s TTL; unknown `kid` triggers one forced refresh; provider failure returns 503 `AUTH_PROVIDER_UNAVAILABLE`; never accepts without signature verification |
| Issuer | `issuer=self.issuer`, `iss` required | Preserved; exact configured issuer required |
| Expiration (`exp`) | Required and validated by PyJWT | Preserved; required; numeric type checked |
| Not-before (`nbf`) | Validated by PyJWT when present | Preserved; also rejects future `nbf`; optional when absent |
| Issue time (`iat`) | Required; PyJWT checks integer and not in future | Preserved with explicit non-boolean numeric validation |
| Algorithm | `algorithms=["RS256"]` passed to decode | Header `alg` must equal `RS256` before key lookup; decode also restricts to `RS256` |
| Key ID (`kid`) | Missing `kid` selected the first key; no strict match requirement | JWKS mode requires non-empty `kid` matching a trusted RSA JWKS key; missing/unknown `kid` rejected |
| Missing/malformed claims | `require` covered `exp, iat, iss, aud, sub`; ID-token semantics confused access tokens | Requires `exp, iat, iss, sub, token_use, client_id`; checks claim types, non-blank `sub`, group/email types |
| `sub` identity | Required, string conversion | Required, non-empty string, maximum 256 characters; used as stable user identity |
| Logging | Logged exception type only | Still logs only event and exception type; token, subject, email, password and claims are not logged |

Unverified tokens are never used to fetch keys in a privileged way: `kid` and `alg` come from the unverified header only for key selection, and the token is not trusted until signature and all claim checks succeed. Invalid header/key selection errors return 401 `INVALID_TOKEN`. Provider/JWKS format failures return 503 and fail closed.

## 4. Cognito access-token versus ID-token validation

Cognito access tokens and ID tokens differ:

- Access tokens contain `token_use: "access"`, `client_id`, and normally **no `aud` claim**.
- ID tokens contain `token_use: "id"` and `aud` equal to the App Client ID.

Corrections implemented:

- `TokenVerifier` now requires `token_use == "access"`.
- Validly signed ID tokens are rejected with 401 `INVALID_TOKEN`.
- `client_id` is required and must equal the configured `cognito_app_client_id`.
- `aud` is **not required** for access tokens.
- If an `aud` claim is present, it is validated against the configured App Client ID (string or non-empty string list), so confusion does not silently pass.
- Tests sign access tokens with `token_use: "access"`, `client_id`, no `aud`, and confirm acceptance. Tests sign ID tokens with correct issuer/key and confirm rejection.

Frontend verification:

- `frontend/src/auth/cognito.ts` exposes `getAccessToken()` separately from `getIdToken()`.
- `frontend/src/auth/AuthContext.tsx` registers `getAccessToken` with the API client at module load. Protected requests use the access token.
- `frontend/src/test/cognitoSecurity.test.ts` confirms the access token is sent as the API token and is distinct from the ID token.

## 5. Admin authorization audit

- Admin status is derived only from the verified `cognito:groups` claim after signature, issuer, token type, client ID, expiry, and claim-type validation.
- Request bodies, query parameters, headers, and frontend state are never used to grant admin access.
- Malformed group claims (for example a string, object, empty type, or mixed list) are rejected as invalid claims and never treated as admin.
- `POST /grounds` calls `require_admin_user`; non-admin authenticated users receive 403. Admin users can create grounds.
- Notification admin override is passed only from the verified admin group in route code; non-admin users cannot use the `email` override query parameter.
- Local auth-disabled mode preserves local development bypass only when `deployment_target` is local and the app environment is local/dev/development/test. Deployed environments cannot disable auth.
- Regression tests cover untrusted admin-like headers/body fields, malformed group claims, non-admin ground creation, admin ground creation, non-admin admin override rejection, and admin target-email unsubscribe/subscribe.

## 6. Notification ownership audit

### `POST /notifications/subscribe`

- Authentication required when auth is enabled.
- `owner_sub` is the validated Cognito `sub`; local auth-disabled mode uses the fixed local owner.
- Email equality is **never** used as ownership proof. A verified token email mismatch check exists as an extra guard when the token contains an email claim, but ownership is enforced through `owner_sub`.
- Existing preference owned by another `sub` returns 403 `FORBIDDEN` for non-admin callers.
- Existing legacy preference with `owner_sub = None` now returns 403 `OWNERSHIP_UNVERIFIED` for non-admin callers on both create/update and unsubscribe. Admin can still reconcile or target the email explicitly.
- API responses exclude `owner_sub` and add only `can_unsubscribe`.
- Logs contain ground/subscription IDs and error categories, not emails, `owner_sub`, tokens, or secrets.

### `DELETE /notifications/subscribe/{ground_id}`

- Authentication required when auth is enabled.
- User lookup uses `find_subscription_by_owner(ground_id, owner_sub)`.
- A verified-email fallback is used only to distinguish ownership failure: ownerless legacy records return 403 `OWNERSHIP_UNVERIFIED`; records owned by another user return 403 `FORBIDDEN`.
- Non-admin users cannot pass the `email` query parameter (403 `FORBIDDEN`).
- Admin users can supply `email` to target a recipient; the operation still uses safe lifecycle transitions and does not expose the record to non-admin callers.
- Legacy records fail closed instead of being claimed from an unverified email.

## 7. Endpoint protection matrix

| Method | Route | Expected access | API Gateway authorizer | Backend authorization | Ownership check |
| --- | --- | --- | --- | --- | --- |
| GET | `/` | Public | `ApiRoot` ANY: none | None (service/health pointer only) | N/A |
| GET | `/health` | Public | `ApiProxy` ANY: none | None | N/A |
| GET | `/grounds` | Public read | `ApiProxy` ANY: none | None | N/A |
| GET | `/grounds/compare` | Public read | `ApiProxy` ANY: none | Input validation only | N/A |
| GET | `/grounds/{ground_id}` | Public read | `ApiProxy` ANY: none | Input validation only | N/A |
| GET | `/air-quality/{ground_id}` | Public read | `ApiProxy` ANY: none | Input validation only | N/A |
| GET | `/practice-windows/{ground_id}` | Public read | `ApiProxy` ANY: none | Input validation only | N/A |
| GET | `/recommendations` | Public read | `ApiProxy` ANY: none | Input validation only | N/A |
| POST | `/grounds` | Admin only | `CreateGround`: `VayoraCognitoAuthorizer` | `require_admin_user` (verified `admin` group) | N/A |
| POST | `/notifications/subscribe` | Authenticated user (admin override for another email) | `SubscribeNotifications`: `VayoraCognitoAuthorizer` | `require_authenticated_user`, token-email guard when available, owner check | Verified `owner_sub`; legacy ownerless fail closed |
| DELETE | `/notifications/subscribe/{ground_id}` | Authenticated owner or admin override | `UnsubscribeNotifications`: `VayoraCognitoAuthorizer` | `require_authenticated_user`; admin-only `email` query | Verified `owner_sub`; cross-user 403; legacy ownerless 403 |
| GET | `/docs`, `/redoc`, `/openapi.json` | Local/review only | Not separate API Gateway events | Disabled by default in deployed stages (`EnableApiDocs=false`); local docs enabled | N/A |

Notes:

- Public read endpoints were intentionally left public; no authentication was added without a security requirement.
- The catch-all `ApiProxy`/`ApiRoot` events have no gateway authorizer because they serve public reads. Application-level checks are authoritative and tested for all writes. No alternative route bypass was found; a trailing-slash test confirms `POST /grounds/` still yields 403.
- `/health` exposes non-secret runtime metadata (service version, environment, mock/live mode, storage backend, provider names, observed-provider configured flag). It does not expose credentials, tokens, Cognito IDs, table names, ARNs, or emails. This is recorded as a Low information-disclosure observation; documentation endpoints are disabled by default in deployed stages.
- Error responses use a safe envelope and do not include stack traces, internal exception details, tokens, or secrets. The generic 500 handler logs server-side details but returns only `INTERNAL_ERROR`.

## 8. Fail-closed deployment configuration

Added `deployment_target: Literal["local", "aws"] = "local"` and `DEPLOYMENT_TARGET=aws` in the SAM template. Validation is enforced in `Settings` at startup:

- **Local development can disable auth** by leaving `cognito_user_pool_id` and `cognito_app_client_id` unset with `app_env` in `local/dev/development/test` and `deployment_target=local`. Local docs remain enabled by default.
- **Deployed environments require Cognito.** If `deployment_target == "aws"` or `app_env` is anything outside the local set, missing Cognito settings raise a Pydantic validation error. The API cannot start with authentication silently disabled.
- **Partial configuration always fails**, even locally: pool ID and App Client ID must be set together.
- **Invalid configuration fails:** pool ID, App Client ID and region must match safe character/format patterns; invalid values raise validation errors.
- **Deployed CORS fails closed:** `CorsOrigins` defaults to empty in the template and deployed config requires at least one origin and rejects any origin containing `*`.
- **Docs fail closed in deployed stages:** `api_docs_enabled` is false when deployed unless explicitly enabled; the template default remains `EnableApiDocs=false`.
- **Frontend config:** missing `VITE_COGNITO_USER_POOL_ID` or `VITE_COGNITO_APP_CLIENT_ID` gives a clear setup error; sign-in fails with `Authentication is not configured.` and no fake success is possible.

Tests cover local auth-disabled behavior, partial/invalid config, deployed missing config, deployed wildcard/empty CORS, deployed docs default, and verifier refusal when auth is unconfigured.

## 9. Frontend authentication security

Verified and changed:

- **Access token used:** API client receives the access token through `setTokenGetter(getAccessToken)`, registered at `AuthContext` module load so child effects cannot run before registration. ID tokens are not used for API requests.
- **Memory-only storage:** Tokens remain in the module-level `currentTokens` variable. No token is written to `localStorage` or `sessionStorage`. The only local storage key in the app is the sidebar collapsed preference.
- **No sensitive logging:** Auth and API client code do not log passwords or tokens. Tests spy on console methods and storage during successful and failed login.
- **Expiry guard:** `cognito.ts` records `expiresAt` from Cognito `ExpiresIn`; `getAccessToken()` and `getIdToken()` return `null` after expiry. `apiRequest` supports `requireAuth`; protected API helpers (`subscribeNotifications`, `unsubscribeNotifications`, `createGround`) fail locally with an `ApiClientError` 401 `UNAUTHENTICATED` before `fetch` if no valid token exists.
- **401 and 403 handling:** API client throws `ApiClientError` with HTTP status/code; existing page tests cover 401 and 403 states, including Notifications subscribe/unsubscribe messages.
- **Logout:** `AuthContext.signOut()` calls `clearTokens()`, clears authentication and email state, and the auth test confirms state is cleared. Tokens are also lost on full page reload because they are memory-only.
- **Admin UI:** No admin-only UI currently grants a security boundary. Any admin UI added later must still rely on backend checks. Backend tests verify admin-only creation and overrides.
- **Route protection:** Pages are accessible as routes, but protected API calls require backend authentication and frontend token guards. Frontend route visibility is not treated as authorization.
- **Missing Cognito configuration:** Login page shows a clear setup message; `cognito.signIn` throws a clear error when config is absent. Tests cover the missing-config path.
- **Remaining limitation:** `refreshSession()` exists in memory but is not wired to automatic retry. When the access token expires, protected requests stop before fetch and the user must sign in again or a future change must wire refresh.

## 10. IAM and infrastructure review

Static review of `backend/infrastructure/template.yaml` and `backend/tests/test_infrastructure.py`:

- **API Lambda:** DynamoDB actions are `GetItem`, `PutItem`, `Query` scoped to the five table ARNs and grounds index ARNs. No `BatchWriteItem`, no `Scan`, no wildcard resource. SNS actions (`Subscribe`, `Unsubscribe`, `ListSubscriptionsByTopic`, `GetSubscriptionAttributes`) are scoped to `AlertsTopic`. No `sns:Publish`.
- **Ingestion Lambda:** DynamoDB actions are `GetItem`, `PutItem`, `BatchWriteItem`, `Query` scoped to required tables/index; `sns:Publish` scoped to `AlertsTopic`. Secrets Manager and SSM permissions are conditional and provider-specific; KMS decrypt is conditional on the configured key ARN.
- **Scheduler role:** `lambda:InvokeFunction` scoped to ingestion function ARN/qualified ARN; trust policy only `scheduler.amazonaws.com`.
- **Cognito authorizer:** Attached to `CreateGround`, `SubscribeNotifications`, and `UnsubscribeNotifications`; tests assert all three. Catch-all proxy events remain public for public reads; backend authorization is authoritative.
- **CORS:** Template `CorsOrigins` default is now empty (fail closed); deployed config requires explicit origins and rejects wildcards. FastAPI CORS allows only `GET`, `POST`, `DELETE`, `OPTIONS`, limited headers, and `allow_credentials=False`.
- **Docs:** `EnableApiDocs` defaults to `false` and deployed `api_docs_enabled` defaults to false.
- **Encryption:** All DynamoDB tables keep explicit SSE; SNS topic keeps `alias/aws/sns`.
- **Secrets:** No hardcoded credentials, Cognito IDs, API keys or tokens were added. No `NoEcho` or secret handling was weakened.
- **Known low-risk IAM caveat:** The existing Secrets Manager ARN uses a suffix wildcard for the AWS-generated secret suffix (carried forward from the earlier IAM audit). It remains conditional on the configured secret name. No live IAM policy behavior was tested.

## 11. Findings classified

### Critical

| ID | Finding | Impact | Affected file | Correction | Regression tests |
| --- | --- | --- | --- | --- | --- |
| SEC52-C1 | JWT verifier used ID-token semantics and did not enforce access-token claims. | Real Cognito access tokens were rejected; validly signed ID tokens could be accepted for protected routes (token-type confusion). | `backend/app/services/auth.py` | Require `token_use == "access"`, require/validate `client_id`, do not require `aud`, validate `aud` only when present, strict claim validation. | `test_auth_security.py`, `test_api.py` |

### High

| ID | Finding | Impact | Affected file | Correction | Regression tests |
| --- | --- | --- | --- | --- | --- |
| SEC52-H1 | Deployed environments could silently disable auth when Cognito configuration was missing or partial. | A deployed API could expose write operations without authentication. | `backend/app/config.py`, `template.yaml` | Add `deployment_target=aws` in template; require Cognito in deployed/non-local environments; reject partial/invalid config; fail startup. | `test_auth_security.py` config tests, `test_infrastructure.py` |
| SEC52-H2 | Legacy ownerless preference could be updated through `POST /notifications/subscribe` by a non-admin self-service caller. | Ownership could not be verified; an unverified caller could modify or re-register a legacy preference. | `backend/app/services/notification_service.py` | Return 403 `OWNERSHIP_UNVERIFIED` for non-admin updates of ownerless records; preserve admin reconciliation. | `test_api.py` legacy subscribe test |
| SEC52-H3 | Missing `kid` selected the first JWKS key, and JWKS fetch/format failures were not normalized. | Weak key-ID enforcement and unsafe error behavior during key retrieval/rotation. | `backend/app/services/auth.py` | Require `kid` in JWKS mode, match trusted RSA key, refresh once on unknown `kid`, cache safely, fail closed 503 on provider failure. | `test_auth_security.py` key/caching/provider tests |

### Medium

| ID | Finding | Impact | Affected file | Correction | Regression tests |
| --- | --- | --- | --- | --- | --- |
| SEC52-M1 | Malformed group/email/numeric claims were not rejected consistently. | Malformed signed claims could crash verification or be coerced; malformed group claims must never grant admin. | `backend/app/services/auth.py` | Reject non-list/mixed group claims, invalid email claim types, missing/blank subject, and non-numeric boolean claims; strict `sub`, `token_use`, `client_id`. | `test_auth_security.py`, `test_api.py` untrusted admin tests |
| SEC52-M2 | Deployed CORS default was localhost and wildcard origins were not rejected by config. | Deployed API could allow unintended browser origins or fail to enforce a real frontend origin. | `backend/app/config.py`, `template.yaml`, docs | Template default empty; deployed validation requires non-empty wildcard-free origins. | `test_auth_security.py`, `test_infrastructure.py` |
| SEC52-M3 | Frontend protected requests were sent without a token and did not track access-token expiry. | Protected calls could proceed without credentials and rely only on backend 401; expired token state was not enforced client-side. | `frontend/src/auth/cognito.ts`, `frontend/src/api/client.ts`, `frontend/src/api/index.ts`, `AuthContext.tsx` | Track `expiresAt` in memory; guard protected helpers with `requireAuth` before fetch; register token getter at module load. | `apiClient.test.ts`, `cognitoSecurity.test.ts`, `auth.test.tsx` |

### Low

| ID | Finding | Impact | Affected file | Correction / status | Regression tests |
| --- | --- | --- | --- | --- | --- |
| SEC52-L1 | Public `/health` exposes non-secret runtime metadata (environment, storage backend, provider names, configured flag, version). | Minor reconnaissance aid; no credentials, tokens, identifiers, ARNs or emails exposed. | `backend/app/api/routes.py` | Accepted Low; docs disabled in deployed stages; revisit if health endpoint can be reduced without breaking status UI. | Existing health tests |
| SEC52-L2 | Catch-all `ApiProxy`/`ApiRoot` API Gateway events have no gateway authorizer; they serve public reads. | Gateway-level protection is not applied to arbitrary paths; backend must remain authoritative. | `template.yaml` | Accepted defense-in-depth limitation; backend auth tests cover all write routes and trailing-slash bypass. | `test_api.py`, `test_infrastructure.py` |
| SEC52-L3 | Frontend refresh flow is not wired to automatic retry. | Expired sessions require re-login; no token persistence or unsafe refresh behavior was added. | `frontend/src/auth/cognito.ts`, `AuthContext.tsx` | Documented limitation; expiry guard blocks stale token use. | `cognitoSecurity.test.ts` |
| SEC52-L4 | Standard Cognito access tokens often do not include an `email` claim. | Non-admin payload-email equality cannot be checked when the claim is absent; ownership still uses verified `sub`, and SNS requires recipient confirmation. A user could request alerts to another address under their own owned preference. | `backend/app/api/routes.py`, `backend/app/services/notification_service.py` | Documented as accepted/remaining design risk; fixing requires a verified Cognito custom claim or backend user lookup (live Cognito change). | Existing route/ownership tests; no live verification |

### Informational

| ID | Finding | Status |
| --- | --- | --- |
| SEC52-I1 | Passwords and tokens are not logged; tokens remain memory-only and are not in `localStorage`/`sessionStorage`. | Verified by code inspection and frontend tests. |
| SEC52-I2 | Existing public read endpoints remain public; no unnecessary authentication was added. | Verified by API tests with auth enabled. |
| SEC52-I3 | No hardcoded Cognito IDs, credentials, API keys, or secrets were added; IAM resources remain scoped. | Verified by static template tests and review. |

## 12. Files changed and fixes implemented

Backend:

- `backend/app/services/auth.py` — access-token-only JWT verification, strict algorithm/kid/JWKS handling, safe cache and provider errors, strict claim validation.
- `backend/app/config.py` — `deployment_target`, fail-closed deployed Cognito/CORS validation, invalid/partial config rejection, deployed docs default false.
- `backend/app/services/notification_service.py` — fail-closed legacy ownerless subscribe for self-service callers.
- `backend/infrastructure/template.yaml` — `DEPLOYMENT_TARGET=aws`, empty fail-closed `CorsOrigins` default with wildcard-free deployment requirement.
- `backend/README.md`, `backend/docs/AWS_DEPLOYMENT_GUIDE.md` — document deployed Cognito/CORS/distinction from local development.
- `backend/tests/test_api.py` — access-token-shaped test helper and expanded authorization/ownership/configuration tests.
- `backend/tests/test_auth_security.py` — new JWT, JWKS, claim, and fail-closed configuration regression suite.
- `backend/tests/test_infrastructure.py` — assertions for deployed target, protected events, fail-closed CORS default, and docs default.

Frontend:

- `frontend/src/auth/cognito.ts` — in-memory expiry tracking and expired-token null behavior; no persistence.
- `frontend/src/auth/AuthContext.tsx` — token getter registered at module load; logout continues to clear in-memory state.
- `frontend/src/api/client.ts` — `requireAuth` guard; protected requests do not call `fetch` without a valid token.
- `frontend/src/api/index.ts` — protected notification/ground helpers set `requireAuth: true`.
- `frontend/src/test/apiClient.test.ts` — protected request guard tests.
- `frontend/src/test/cognitoSecurity.test.ts` — new token storage/expiry/logging/config/refresh security tests.

Report:

- `backend/docs/PHASE_5_2_SECURITY_AUTHENTICATION_AUDIT.md` — this report.

## 13. New regression tests

Backend total increased from 258 to **310** (+52 test cases):

- `backend/tests/test_auth_security.py`: 42 collected tests covering:
  - Valid access token, access token without `aud`/email, valid `nbf`, valid matching `aud`.
  - Validly signed ID token rejected, wrong issuer, wrong App Client ID, missing `client_id`, expired token, invalid signature.
  - Unsupported algorithm rejected before JWKS fetch, missing `kid`, unknown `kid`, missing/blank/non-string `sub`, missing/invalid `token_use`, missing `exp`/`iat`, malformed numeric/group/email/audience claims.
  - JWKS cache reuse, forced refresh on unknown `kid`, provider failure and invalid JWKS fail closed, no token/subject logging.
  - Local auth-disabled and explicitly configured auth, deployed missing config, deployed target with local app env, non-local app env, partial config, invalid formats, deployed empty/wildcard CORS, deployed docs default, unconfigured verifier fail closed.
- `backend/tests/test_api.py`: 10 new API tests covering anonymous subscribe/unsubscribe, non-admin override rejection, cross-user update rejection, legacy ownerless subscribe/unsubscribe fail closed, untrusted admin headers/body ignored, ID token rejected, access token without email claim, public reads in auth mode, admin subscribe for another email, trailing-slash bypass check.
- `backend/tests/test_infrastructure.py`: expanded static assertions for protected API events, `DEPLOYMENT_TARGET=aws`, fail-closed CORS default, docs default false.

Frontend total increased from 47 to **55** (+8 test cases):

- `frontend/src/test/cognitoSecurity.test.ts`: 6 tests for memory-only token storage, access-token use distinct from ID token, expiry, logout clearing, missing-config setup error, no password/token logging, and in-memory refresh expiry.
- `frontend/src/test/apiClient.test.ts`: 2 new tests for protected request blocking without a token, including a protected API helper.

Tests are deterministic and use fake SNS/registrars, in-memory repositories, moto, local RSA keys/JWKS providers, and mocked `fetch`. No live Cognito, AWS calls, or email delivery occurred.

## 14. Actual command results and test counts

Verified after the final changes:

| Command | Result |
| --- | --- |
| Backend `python -m compileall -q app scripts tests` | PASS (exit 0) |
| Backend `python -m pytest -q` | PASS — **310 passed, 1 warning** (unrelated Dash plugin warning) |
| Frontend `npm run test:run` | PASS — **10 test files, 55 passed** |
| Frontend `npm run build` | PASS — production build completed |
| Frontend `npm run lint` | PASS — **0 warnings, 0 errors** |
| SAM `validate --lint --region ap-south-1` | PASS — valid SAM template |
| SAM `build` | PASS — build succeeded |

No live AWS operations were performed. `sam build` generated artifacts locally under `backend/infrastructure/.aws-sam/`.

## 15. Remaining risks and live AWS verification requirements

Verified through automated tests:

- Access-token verification rules, ID-token rejection, issuer/client/expiry/nbf/iat/algorithm/kid/claim validation.
- JWKS cache, forced refresh, provider failure fail-closed behavior, and no token logging.
- Admin authorization boundaries, cross-user notification update/unsubscribe rejection, legacy ownerless fail-closed behavior, untrusted request admin-claim rejection, and public read access.
- Configuration fail-closed behavior for deployed missing/partial/invalid Cognito and wildcard/empty CORS, local auth-disabled behavior, and docs defaults.
- Frontend memory-only token handling, expiry guard, protected request blocking, logout clearing, config error, and absence of secret logging.

Verified through static code inspection only:

- SAM template IAM scoping, SNS operation scoping, provider-specific secret permissions, encryption declarations, and lack of wildcard resources.
- No committed credentials or real Cognito identifiers in source/template.
- Backend error envelope behavior and absence of sensitive fields (`owner_sub`, tokens, passwords) from responses/logs.

Not verified because no live Cognito/AWS environment is configured:

- Real Cognito access-token claim shape and presence of `cognito:groups` in the access token for admin users.
- Real JWKS endpoint reachability, key rotation timing, and API Gateway `VayoraCognitoAuthorizer` behavior on a deployed stack.
- Actual deployed Lambda environment startup with `DEPLOYMENT_TARGET=aws` and stack parameter `CorsOrigins`.
- Live IAM policy enforcement and Secrets Manager/SSM/KMS access.
- Live SNS subscription/unsubscribe and email confirmation behavior.
- Browser CORS behavior against the deployed API origin and live 401/403 flows.

Recommended follow-ups requiring a live or separate migration phase:

1. Deploy to a non-production stage with explicit `CorsOrigins`, verify real access-token claims including admin group membership, and verify the API Gateway authorizer.
2. Decide whether to add a verified Cognito custom claim or backend user-info lookup for recipient email validation; do not trust unverified email input as ownership.
3. Wire frontend token refresh or re-authentication on expiry if longer sessions are required; keep tokens memory-only.
4. Revisit public `/health` fields and the catch-all API Gateway event if the deployment posture requires gateway-only enforcement for arbitrary paths.
5. Review the existing Secrets Manager ARN suffix wildcard and operational settings (PITR, deletion protection) during deployment hardening.

Do not deploy these changes without approval.

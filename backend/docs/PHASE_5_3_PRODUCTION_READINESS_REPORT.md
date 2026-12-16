# Phase 5.3 — Production Readiness & Deployment Preparation Report

**Project:** VAYORA (Clear Air Window)  
**Date:** 2026-12-16  
**Scope:** Production-readiness audit, safe infrastructure preparation, deployment/rollback runbook and local validation for the first controlled AWS development deployment.

> **Important:** No AWS resources were deployed, created, modified or deleted. No live AWS API calls were made. No AWS Budget was created. No Cognito users, groups, claims or app-client settings were changed. No AWS credentials were requested or exposed. Phase 5.4 was not started. Nothing in this report claims production readiness from a passing build alone.

---

## 1. Executive summary

Phase 5.3 reviewed the complete VAYORA application, prior Phase 5.1.4 and 5.2 reports, AWS deployment guide, SAM template, backend/frontend configuration, tests and frontend UI. Safe infrastructure improvements were implemented behind explicit parameters and conditions, and local validation was completed.

### What was added or corrected

1. **DynamoDB protection (Phase 2):** Added `EnableDataProtection` (default `false`) and a `DataProtectionEnabled` condition that applies `DeletionProtectionEnabled` and point-in-time recovery (`PointInTimeRecoverySpecification`) to all five tables. Table names, keys, GSIs, TTL, SSE, billing mode and `Retain` deletion/update-replace policies were preserved.
2. **CloudWatch operational monitoring (Phase 3):** Added `EnableOperationalAlarms` (default `false`), threshold parameters, a dedicated KMS-encrypted `OpsAlarmTopic` (not the user `AlertsTopic`), an optional `AlarmNotificationEmail` subscription, 17 stage-aware alarms, two log groups with configurable retention, and three structured-log metric filters for custom operational metrics.
3. **AWS Budget (Phase 4):** Added an optional `AWS::Budgets::Budget` behind `EnableBudget` (default `false`) with configurable monthly amount (`MonthlyBudgetAmount`, default `20` USD), configurable thresholds (defaults 50/80/100%), and optional `BudgetAlertEmail`. No budget is created by default.
4. **Secrets Manager / IAM (Phase 5):** Narrowed the Secrets Manager ARN resource from an open-ended `${CpcbApiKeySecretName}*` wildcard to `${CpcbApiKeySecretName}-??????` (one hyphen plus six characters). CPCB Secrets Manager, SSM and KMS permissions now also require `CpcbEnabled=true` in addition to provider/name conditions. No permissions were broadened.
5. **Recipient verification (Phase 6):** Compared three options and recommended **Option 3** for the first controlled deployment: keep ownership on verified `owner_sub` and require explicit SNS confirmation for the recipient address. No live Cognito change was made. Updated the misleading frontend helper text.
6. **Deployment configuration (Phase 7):** Changed the safe default of `IngestionScheduleEnabled` to `false`, documented every SAM parameter with safe development defaults, added `UserPoolId` and `UserPoolClientId` CloudFormation outputs, and added a parameter warning in `samconfig.toml`.
7. **Frontend readiness (Phase 8):** Made production builds fail closed with a clear configuration error when `VITE_API_BASE_URL` is missing instead of silently calling localhost. Updated `.env.example` guidance and corrected the notification recipient text. Verified no demo data or fake fallback is imported by production pages.
8. **CORS browser compatibility:** Found and fixed a real browser-auth blocker: FastAPI CORS did not allow the `Authorization` header, so authenticated browser preflight requests would fail. `Authorization` is now allowed and covered by an API test.
9. **Automated validation (Phase 10):** Added infrastructure regression tests for protection, alarms, logs/metric filters, budget, IAM/Secrets Manager and safe defaults. All checks pass locally.

### Actual local validation results

| Check | Result | Status |
| --- | --- | --- |
| `python -m compileall -q app scripts tests` | Exit 0 | **PASS** |
| `python -m pytest -q` | **317 passed**, 1 third-party Dash deprecation warning | **PASS** |
| `npm run test:run` | **10 test files, 55 tests passed** | **PASS** |
| `npm run build` | Production build completed | **PASS** |
| `npm run lint` | 0 warnings, 0 errors on 45 files | **PASS** |
| `sam validate --lint --region ap-south-1` | Valid SAM template | **PASS** |
| `sam build` | Build succeeded (`ApiFunction`, `IngestFunction`) | **PASS** |
| `aws --version` / `sam --version` | AWS CLI 2.44.1 / SAM CLI 1.175.0 | **PASS (local tooling)** |
| Live AWS deployment, Cognito, SNS, CloudWatch, Budget, Amplify | Not performed | **NOT TESTED / BLOCKED** |

### Recommendation

**Conditionally ready for a controlled development deployment — not production-ready.**

- No open Critical code or template blocker was found after the local fixes.
- The first controlled development deployment can proceed **only after explicit approval**, an AWS account/profile and region verification, an exact frontend CORS origin, review of the change set, and completion of the manual tasks in section 14.
- Production and shared stages require `EnableDataProtection=true`, `EnableOperationalAlarms=true` with a confirmed ops email, a reviewed budget, production CORS and Amplify configuration, and live verification of Cognito, CORS, SNS confirmation, alarms and recovery.
- **Do not enable** `IngestionScheduleEnabled` until ingestion and external provider behavior are intentionally tested; **do not enable** `CpcbEnabled` until credentials, secret storage and IAM behavior are verified.

---

## 2. Production readiness scorecard

Classification key: **PASS** = verified locally by tests/static inspection; **FAIL** = failing check or unmet requirement; **BLOCKED** = cannot verify/complete without external action (AWS account, live resources, approval); **NOT TESTED** = not exercised in this phase.

| Area | Status | Evidence and limits |
| --- | --- | --- |
| Backend startup and local configuration | **PASS** | Pydantic config tests, compileall and 317 pytest tests pass; deployed fail-closed config covered by Phase 5.2/5.3 tests. Live Lambda cold start **NOT TESTED**. |
| Deployed backend configuration (`DEPLOYMENT_TARGET=aws`, Cognito, CORS, docs) | **PASS (static/test)** | Template sets `DEPLOYMENT_TARGET=aws`, Cognito refs, `CorsOrigins` default empty, `EnableApiDocs=false`; tests assert defaults. Live startup **NOT TESTED / BLOCKED**. |
| JWT verification, admin authorization and ownership | **PASS (local tests)** | Access-token-only RS256/JWKS validation, admin group checks, `owner_sub` enforcement and fail-closed legacy tests pass. Live Cognito token behavior **NOT TESTED / BLOCKED**. |
| DynamoDB schema, encryption, billing, TTL, indexes, retain policy | **PASS (static)** | Existing tests assert keys, GSIs, TTL, SSE, `Retain`; new tests assert protection conditional and preserved settings. Live table creation **NOT TESTED**. |
| DynamoDB PITR and deletion protection | **PASS (static/test)** | `EnableDataProtection` default `false`; all five tables use the condition; operational implications documented. Live PITR/restore **NOT TESTED / BLOCKED** (requires enabled protected stage). |
| SNS subscription and notification lifecycle | **PASS (local/static)** | Phase 5.1.4 lifecycle covered by existing tests; template SNS encryption and separate ops topic asserted. Live SNS email confirmation/delivery **NOT TESTED / BLOCKED**. |
| External providers and failure handling (Open-Meteo, CPCB) | **PASS (mock/local tests)** | Existing provider failure/isolation tests pass; CPCB disabled by default; no live provider calls. Live Open-Meteo/CPCB **NOT TESTED**. |
| API Gateway, CORS and throttling | **PASS (static/test)** | Restricted methods, 50/100 throttling, API Gateway auth on explicit writes; CORS now allows `Authorization`; preflight test passes. Live API Gateway preflight **NOT TESTED / BLOCKED**. |
| Frontend configuration and authentication | **PASS (tests/build/lint)** | 55 tests pass; build and lint pass; production API URL now fails clearly if missing; tokens memory-only. Live Amplify/Cognito sign-in **NOT TESTED / BLOCKED**. |
| Logging, monitoring and operational visibility | **PASS (static/test)** | Log groups, retention, metric filters, 17 alarms, dedicated ops topic and tests pass. Live CloudWatch metrics/alarms/email confirmation **NOT TESTED / BLOCKED**. |
| AWS Budget and cost preparation | **PASS (config/docs)** | Optional budget resource behind `EnableBudget=false`, configurable amount and 50/80/100% thresholds, optional email; cost assumptions documented. Live budget **NOT TESTED / BLOCKED** (not created by design). |
| Secrets Manager / IAM least privilege | **PASS (static/test)** | Wildcard narrowed, CPCB conditions tightened, tests assert actions/resources; no broad wildcard. Live IAM policy evaluation **NOT TESTED / BLOCKED**. |
| Deployment, rollback and recovery readiness | **PASS (runbook)** | Runbook prepared in section 11 with read-only, modifying and approval-required commands. Live rollback/restore **NOT TESTED / BLOCKED**. |
| Secrets committed to repository | **PASS (static)** | Existing template/static checks and review found no real secrets; no credentials requested. |
| Production readiness overall | **NOT READY / BLOCKED** | Not verified live; production protections and monitoring default off; live AWS/Cognito/SNS/Budget/Amplify verification required. Controlled dev deployment is conditionally recommended. |

---

## 3. Critical deployment blockers

### 3.1 Classification of open items

#### Critical blockers

| ID | Status | Item | Impact / required action |
| --- | --- | --- | --- |
| C-0 | **NONE OPEN** | No open Critical code/template blocker found after Phase 5.3 fixes. | Do not interpret this as production readiness; live verification remains BLOCKED. |

#### High priority

| ID | Status | Item | Impact / required action |
| --- | --- | --- | --- |
| H-1 | **BLOCKED** | No live AWS verification in this environment. | Cognito token flows, API Gateway CORS, DynamoDB creation/protection, SNS confirmation/delivery, alarms, budget and Amplify behavior are unverified live. Requires approved AWS deployment and smoke tests. |
| H-2 | **BLOCKED** | Deployment-specific values are intentionally not set/invented. | Need approved AWS profile/account/region, exact frontend CORS origin, Amplify domain/env vars and chosen alert/budget emails. See section 9 and section 14. |
| H-3 | **BLOCKED / approval** | Production protections default off for safe development deployment. | `EnableDataProtection=false`, `EnableOperationalAlarms=false`, `EnableBudget=false`, `IngestionScheduleEnabled=false`, `CpcbEnabled=false` by default. Production/shared stages must explicitly enable protections, alarms and budget after review. |
| H-4 (fixed) | **PASS (fixed)** | CORS preflight did not allow `Authorization`. | Fixed in `backend/app/main.py` and covered by `test_cors_preflight_uses_restricted_methods`. Would have broken authenticated browser API calls before the fix. |

#### Medium priority

| ID | Status | Item | Impact / required action |
| --- | --- | --- | --- |
| M-0 | **DESIGN / accepted for controlled dev** | Standard Cognito access tokens may omit `email`; recipient equality cannot always be checked from token claims. | Ownership still uses verified `owner_sub`; SNS requires recipient confirmation. Recommended Option 3 for controlled dev; future Option 2 (trusted backend lookup) if strict sign-in-email matching is required. See section 8. |
| M-1 | **NOT TESTED / operational** | Static notification recipient (`NotificationEmail` + `NotificationGroundIds`) can overlap with dynamic subscriptions if configured with the same address/ground. | Leave static recipient parameters empty during controlled dev unless intentionally testing static filtered email delivery; document and check overlap before enabling. |
| M-2 | **PASS (static) / residual risk** | Secrets Manager ARN uses a six-character suffix wildcard (`-??????`). | Required because the parameter gives a secret name, not the AWS-generated ARN suffix. Residual risk is limited to matching names in the same account/region with the same prefix; use dedicated secret naming. Live IAM evaluation **NOT TESTED**. |
| M-3 | **PASS (config)** | Frontend production builds require build-time environment variables. | `VITE_API_BASE_URL` now fails clearly if missing in production build instead of using localhost. Amplify env vars must be configured for the branch and rebuilt. Live Amplify **BLOCKED**. |
| M-4 | **LOW / documented** | Frontend refresh token flow is not wired to automatic retry. | Expired sessions require sign-in again; memory-only expiry guard prevents stale tokens from being sent. Future enhancement. |
| M-5 | **PASS (fix)** | Notification helper text implied sign-in email was always enforced. | Updated to explain own-subscription ownership, recipient SNS confirmation and admin override. |

#### Low priority

| ID | Status | Item | Impact / required action |
| --- | --- | --- | --- |
| L-1 | **ACCEPTED** | Public `/health` exposes non-secret runtime metadata. | No credentials, tokens, IDs, ARNs or emails; API docs disabled by default in deployed stages. |
| L-2 | **ACCEPTED** | Catch-all `ApiProxy`/`ApiRoot` API Gateway events have no gateway authorizer because public reads use them. | Backend authorization is authoritative and tested for write routes; retain backend checks. |
| L-3 | **ACCEPTED** | `frontend/src/data/demo.ts` and `DemoBadge.tsx` exist but are not imported by production pages. | Not bundled as fake fallback. Consider deleting dead demo code in a future cleanup. |
| L-4 | **INFORMATIONAL** | Unused static demo preview on LandingPage is labeled demo data. | No live fallback behavior found; no change needed for this phase. |
| L-5 | **ACCEPTED** | CloudWatch custom log-metric alarms depend on structured log events; missing logs produce no custom metric except configured default 0. | `TreatMissingData: notBreaching` and `DefaultValue: 0` avoid noise; additional metrics listed in section 5. |

#### Informational

- Phase 5.2 residual items remain documented in `backend/docs/PHASE_5_2_SECURITY_AUTHENTICATION_AUDIT.md`.
- No AWS credentials were requested; no secrets were printed or added.
- Local `sam build` success is not proof of live deployability; change-set and live smoke tests are required.
- Costs vary by account, region, usage and AWS pricing changes; use AWS Pricing Calculator and Budgets monitoring.
- No Phase 5.4 work was started.

---

## 4. DynamoDB protection review

### 4.1 Current configuration

| Table | Partition key | Sort key | GSIs | TTL | Billing | SSE | Retain | PITR / deletion protection |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `GroundsTable` | `ground_id` | — | `city-index`, `all-grounds-index` | — | `PAY_PER_REQUEST` | Enabled | `DeletionPolicy: Retain`, `UpdateReplacePolicy: Retain` | Conditional on `EnableDataProtection` |
| `ForecastsTable` | `ground_id` | `forecast_at` | — | `expires_at` | `PAY_PER_REQUEST` | Enabled | Retain | Conditional |
| `ObservationsTable` | `ground_id` | `observed_at` | — | — | `PAY_PER_REQUEST` | Enabled | Retain | Conditional |
| `RecommendationsTable` | `recommendation_key` | `computed_at` | — | `expires_at` | `PAY_PER_REQUEST` | Enabled | Retain | Conditional |
| `NotificationPreferencesTable` | `ground_id` | `subscription_id` | — | — | `PAY_PER_REQUEST` | Enabled | Retain | Conditional |

### 4.2 Change implemented

- Added SAM parameter `EnableDataProtection` (`String`, allowed `true`/`false`, default `false`).
- Added condition `DataProtectionEnabled: !Equals [!Ref EnableDataProtection, "true"]`.
- Added to all five tables:
  - `DeletionProtectionEnabled: !If [DataProtectionEnabled, true, false]`
  - `PointInTimeRecoverySpecification: PointInTimeRecoveryEnabled: !If [DataProtectionEnabled, true, false]`
- Preserved all existing table names, schemas, GSIs, TTL, SSE, billing mode, `DeletionPolicy: Retain`, `UpdateReplacePolicy: Retain`, and existing IAM table/index scoping.
- `samconfig.toml` documents reviewing `EnableDataProtection` before deployment; it does not force it globally.
- Tests: `test_dynamodb_protection_is_conditional_and_preserves_settings`, `test_safe_development_parameter_defaults`, `test_dynamodb_keys_ttl_and_gsis`, `test_dynamodb_tables_enable_sse`.

### 4.3 Operational implications

- **Development default (`false`):** avoids PITR backup storage charges; tables are still SSE-encrypted, on-demand and retained on stack deletion. Deletion protection is not active.
- **Production/shared (`true`):**
  - Enables continuous point-in-time recovery (AWS retention window and pricing apply; verify current AWS documentation and region pricing).
  - Enables deletion protection, which blocks accidental table deletion; update operations that would replace a table can also be blocked. Disable protection intentionally before an approved destructive change.
  - PITR restores create a **new table**; application table-name environment variables must be pointed to the restored table after verification.
- **Retain policies:** deleting the CloudFormation stack does not delete retained DynamoDB tables. Retained tables continue to incur storage/request charges and must be cleaned up manually only with explicit approval.
- **Live restore and protection behavior were not tested** because no AWS resources were modified. Status: **PASS (static/test), NOT TESTED (live)**.

---

## 5. CloudWatch monitoring plan

### 5.1 Design

- All alarms are behind condition `OperationalAlarmsEnabled` (`EnableOperationalAlarms=true`; default `false`).
- Alarm names include `${StageName}`; metrics use existing service namespaces and valid dimensions.
- `OpsAlarmTopic` is a dedicated KMS-encrypted (`alias/aws/sns`) SNS topic named `clear-air-window-${StageName}-ops-alarms`. It is **not** the user `AlertsTopic` and is never used for user notification alerts.
- Optional `AlarmNotificationEmail` creates `OpsAlarmEmailSubscription` (email protocol, requires recipient confirmation). If omitted, alarms still exist in CloudWatch without email actions; the ops topic exists with no subscribers.
- All alarms use `TreatMissingData: notBreaching` to avoid noisy alarms from low traffic or expected unavailable environmental data.
- Log groups for both Lambdas are always created with `LogRetentionDays` (default 14, allowed values enumerated in the template).

### 5.2 Alarm inventory

| Alarm group | Count | Namespace | Metric | Dimensions | Statistic | Period | Threshold parameter (default) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| API Gateway 5xx | 1 | `AWS/ApiGateway` | `5XXError` | `ApiName=clear-air-window-${StageName}-api`, `Stage=${StageName}` | Sum | 300 s | `Api5xxAlarmThreshold` (1) |
| API Gateway elevated 4xx | 1 | `AWS/ApiGateway` | `4XXError` | same API dimensions | Sum | 300 s | `Api4xxAlarmThreshold` (100) |
| Lambda errors (API + ingest) | 2 | `AWS/Lambda` | `Errors` | `FunctionName=Ref ApiFunction/IngestFunction` | Sum | 300 s | `LambdaErrorAlarmThreshold` (1) |
| Lambda throttles (API + ingest) | 2 | `AWS/Lambda` | `Throttles` | `FunctionName` | Sum | 300 s | `LambdaThrottleAlarmThreshold` (1) |
| Lambda duration approaching timeout (API + ingest) | 2 | `AWS/Lambda` | `Duration` | `FunctionName` | Maximum | 300 s | `ApiDurationAlarmThresholdMs` (25000; timeout 29000), `IngestDurationAlarmThresholdMs` (100000; timeout 120000, budget 100 s) |
| DynamoDB throttling (all five tables) | 5 | `AWS/DynamoDB` | `ThrottledRequests` | `TableName=Ref each table` | Sum | 300 s | `DynamoThrottleAlarmThreshold` (1) |
| SNS delivery failures | 1 | `AWS/SNS` | `NumberOfNotificationsFailed` | `TopicName=clear-air-window-${StageName}-alerts` | Sum | 300 s | `SnsDeliveryFailureAlarmThreshold` (1) |
| Ingestion request failures | 1 | `Vayora/Operations` | `IngestionRequestFailures` | none | Sum | 300 s | `IngestionFailureAlarmThreshold` (1) |
| Forecast provider ingestion failures | 1 | `Vayora/Operations` | `ForecastIngestionFailures` | none | Sum | 300 s | `IngestionFailureAlarmThreshold` (1) |
| Notification publish failures | 1 | `Vayora/Operations` | `NotificationPublishFailures` | none | Sum | 300 s | `NotificationPublishFailureAlarmThreshold` (1) |

All 17 alarms have `AlarmActions: [!Ref OpsAlarmTopic]`, `ComparisonOperator: GreaterThanOrEqualToThreshold`, `EvaluationPeriods: 1`, and `TreatMissingData: notBreaching`.

### 5.3 Log metric filters and custom metrics

Three metric filters on `IngestFunctionLogGroup` publish to custom namespace `Vayora/Operations` with metric value `"1"` and `DefaultValue: 0`:

| Metric filter | Log pattern | Metric | Alarm |
| --- | --- | --- | --- |
| `IngestionRequestFailureMetricFilter` | `{ $.event = "ingestion_request_failed" }` | `IngestionRequestFailures` | `IngestionRequestFailureAlarm` |
| `ForecastIngestionFailureMetricFilter` | `{ $.event = "forecast_ingestion_failed" }` | `ForecastIngestionFailures` | `ForecastIngestionFailureAlarm` |
| `NotificationPublishFailureMetricFilter` | `{ $.event = "notification_publish_failed" }` | `NotificationPublishFailures` | `NotificationPublishFailureAlarm` |

**Why these are needed:** the ingestion handler catches `AppError` and returns a failed summary instead of raising, so the Lambda `Errors` metric alone misses that path. Per-ground provider failures and notification publish failures are logged events, not automatic Lambda errors. The log metric filters turn those existing events into alarms without adding third-party services or changing application behavior.

**Additional application-level custom metrics to consider later:**

- Per-ground observed ingestion failures (`observed_ingestion_failed`) and per-provider error/latency counters.
- Ingestion run duration, grounds processed/skipped/failed, and deadline-exhausted count.
- Actual SNS confirmation state and end-to-end alert delivery outcomes (SNS delivery success does not prove email inbox delivery).
- Notification evaluation candidate/suppressed counts by reason (baseline, threshold not met, cooldown, duplicate signature).
- External provider availability/rate-limit signals if traffic grows.

### 5.4 Operational notes

- `4XXError` includes expected authentication and validation failures; tune `Api4xxAlarmThreshold` after observing normal traffic.
- Alarms are optional locally and are **not created live** in this phase; status **PASS (static/test), NOT TESTED (live)**.
- Alarm thresholds are configurable parameters and can be changed by stack update after approval.
- The user `AlertsTopic` remains separate; no user notification traffic is sent to the ops topic and no operational alert is sent to user subscribers.

---

## 6. AWS Budget and cost assumptions

### 6.1 Optional budget configuration

- Resource: `MonthlyCostBudget` (`AWS::Budgets::Budget`), condition `BudgetEnabled` (`EnableBudget=true`; default `false`).
- Monthly budget amount: `MonthlyBudgetAmount`, default `20` USD; it is a configurable placeholder for development planning, not a quote or guarantee.
- Thresholds: `BudgetWarningThresholdPercent1/2/3`, defaults `50`, `80`, `100`.
- Notifications: when `BudgetAlertEmail` is non-empty (`BudgetEmailConfigured`), three notifications are created (`ComparisonOperator: GREATER_THAN`, `NotificationType: ACTUAL`, `ThresholdType: PERCENTAGE`) to that email. When empty, `NotificationsWithSubscribers` is omitted via `AWS::NoValue`; the budget is created without email notifications.
- No personal email is hardcoded. No live budget was created.
- **Budgets alerts can be delayed and are not hard spending caps.** AWS may take time to update cost data, and actual spend can exceed the threshold before an alert arrives. Use AWS Cost Explorer, billing alerts and account guardrails in addition to budgets.

### 6.2 Services that may incur AWS charges

Verify current regional prices and free-tier terms with the AWS Pricing Calculator; do not rely on historical prices or this report for a guaranteed total.

| Service | Billing drivers in VAYORA | Planning notes |
| --- | --- | --- |
| Lambda | API requests, ingestion invocations, duration × allocated memory (512 MB template), retries | API timeout 29 s, ingestion timeout 120 s; idle scheduled invocations still incur request/duration charges when schedule enabled |
| API Gateway (REST) | Requests, cache (not enabled), data transfer | Public reads and authenticated writes; throttling 50 rps / burst 100 |
| DynamoDB | On-demand read/write request units, storage, optional PITR backup storage | Five tables; forecast/recommendation TTL limits stale item accumulation; PITR off by default |
| Cognito | Monthly active users and authentication/API operations (verify current pricing) | Direct auth via `USER_PASSWORD_AUTH`; no Hosted UI currently |
| SNS | Topic publish requests, email deliveries, notification attempts/failures | User alerts + optional ops topic; email subscriptions require confirmation |
| CloudWatch | Logs ingestion, log storage, metric filters, alarms, custom metrics | Default log retention 14 days reduces storage; 17 alarms optional; metric filters optional with alarms |
| EventBridge Scheduler | Schedule invocations | Hourly default expression when enabled; disabled by default |
| Amplify Hosting | Build minutes, hosting storage, served data transfer | Frontend not deployed in this phase; configure env vars before any deploy |
| S3 | SAM deployment artifacts/storage; access requests | SAM deployment bucket created by CLI if `resolve_s3=true` |
| Secrets Manager / SSM / KMS | Secret/parameter storage and API calls; KMS decrypt/requests | Only relevant when CPCB enabled with managed secret provider; no secret created in this phase |
| AWS Budgets / CloudFormation / IAM | Budget evaluations (verify free-tier/current terms), CloudFormation stack operations | Budgets optional; no live budget created |

### 6.3 Documented planning assumptions (not guaranteed usage)

For a small development stage, assume: a few registered grounds, low API traffic from one frontend origin, scheduled ingestion hourly only after intentional enablement (about 720 runs/month), forecasts/recommendations expired by TTL, 14-day log retention, and alarms/budget enabled only after review. Under low usage, these services are typically small-cost, but actual cost depends on request volume, duration, payload sizes, retries, storage, log volume, email deliveries, data transfer and current AWS pricing. **No dollar total is guaranteed.** Configure `MonthlyBudgetAmount` from your own estimate and verify billing after deployment.

---

## 7. IAM and Secrets Manager review

### 7.1 Secrets Manager wildcard finding

- **Before:** ingestion function policy for `secretsmanager:GetSecretValue` used:
  `arn:aws:secretsmanager:${AWS::Region}:${AWS::AccountId}:secret:${CpcbApiKeySecretName}*`
- **Why a wildcard was present:** `CpcbApiKeySecretName` is a user-supplied secret **name**, not the full ARN. AWS Secrets Manager appends a hyphen followed by six random characters to secret names in ARNs (for example `name-AbCdEf`). An exact `...:secret:${CpcbApiKeySecretName}` resource would not match the real ARN and would break access.
- **Why not remove it entirely:** the template does not create the secret and does not receive its full ARN, so the generated suffix is unknown at template evaluation. Removing the suffix wildcard would break Secrets Manager access unless the parameter contract changed to a full ARN or the secret were created in-stack with `!GetAtt`.
- **Change implemented (narrowed, not broadened):**
  `arn:aws:secretsmanager:${AWS::Region}:${AWS::AccountId}:secret:${CpcbApiKeySecretName}-??????`
  This restricts the resource to exactly one hyphen plus six characters after the configured name, rather than any suffix. Secret access still requires `CpcbEnabled=true`, a non-empty name and `CpcbSecretProvider=secretsmanager`.
- **Residual risk:** `?` wildcards can match any six characters, so another secret in the same account/region whose name starts with the same configured value plus `-` and six characters could be matched. Mitigation: use a dedicated prefix/name for the CPCB secret, keep the secret in the same account/region, grant read only to the ingestion Lambda, and consider a future explicit full secret ARN parameter if stricter pinning is required.
- **Live IAM policy behavior was not tested.** Status: **PASS (static/test), NOT TESTED (live)**.

### 7.2 Provider-specific condition tightening

New condition `CpcbEnabledCondition` (`CpcbEnabled=true`) is now required for all CPCB secret permissions:

- `HasCpcbSecretsManagerSecret` = `CpcbEnabled` AND non-empty `CpcbApiKeySecretName` AND `CpcbSecretProvider=secretsmanager`.
- `HasCpcbSsmSecret` = `CpcbEnabled` AND non-empty `CpcbApiKeySecretName` AND `CpcbSecretProvider=ssm`.
- `HasCpcbKmsKey` = `CpcbEnabled` AND non-empty `CpcbSecretKmsKeyArn`.

This prevents unused secret/KMS/SSM permissions when CPCB is disabled, even if a secret name parameter is left set.

### 7.3 Least-privilege verification

| Principal / resource | Scope verified |
| --- | --- |
| API Lambda | DynamoDB `GetItem`, `PutItem`, `Query` on the five table ARNs and grounds index ARNs; SNS `Subscribe`, `Unsubscribe`, `ListSubscriptionsByTopic`, `GetSubscriptionAttributes` on `AlertsTopic`; **no** `sns:Publish`, no `BatchWriteItem`, no `Scan`, no wildcard `*` resource |
| Ingestion Lambda | DynamoDB `GetItem`, `PutItem`, `BatchWriteItem`, `Query` on required tables/index; SNS `Publish` only to `AlertsTopic`; CPCB Secrets Manager `GetSecretValue` narrowed and conditional; SSM `GetParameter` exact parameter ARN and conditional; KMS `Decrypt` exact key ARN and conditional |
| Scheduler role | `lambda:InvokeFunction` scoped to ingestion function ARN and qualified ARN; trust policy only `scheduler.amazonaws.com` |
| API Gateway authorizer | Attached to `CreateGround`, `SubscribeNotifications`, `UnsubscribeNotifications`; public read catch-all remains backend-enforced |
| DynamoDB | All tables SSE enabled; retain policies preserved; protection conditional |
| SNS | All topics (alerts and ops) use `KmsMasterKeyId: alias/aws/sns` |
| Secrets in template | No hardcoded credentials/API keys/Cognito IDs; `CpcbApiKey` remains `NoEcho` with empty default |

Tests: `test_iam_scopes`, `test_cpcb_permissions_are_conditional_on_enabled_and_narrowed`, `test_sns_encryption_enabled`, `test_no_hardcoded_secrets_or_credentials`, `test_ops_alarm_topic_is_separate_and_encrypted`.

---

## 8. Recipient verification recommendation

### 8.1 Finding

Standard Cognito **access tokens often omit the `email` claim** (unlike ID tokens). VAYORA verifies access tokens for API authorization. The backend already enforces notification ownership through verified `owner_sub` (the immutable Cognito subject), not email. A token-email equality guard exists only when an `email` claim is present; when absent, a signed-in non-admin can request an owned preference for a recipient email address, but SNS sends a confirmation email that the recipient must accept before delivery. No live Cognito change was made.

### 8.2 Options compared

| Option | Security | Implementation complexity | Operational implications | Fit for VAYORA |
| --- | --- | --- | --- | --- |
| 1. Require a verified Cognito email claim | Strong if the claim is present and verified; relies on token contents | High: standard access tokens may omit email; requires Cognito custom access-token claims/Lambda trigger or different token flow | Would reject or break standard tokens until live Cognito customization is implemented; needs live Cognito changes and testing | Not selected for this phase |
| 2. Trusted backend Cognito user lookup (`AdminGetUser` by `sub`) | Strong: reads verified account email from Cognito server-side; works without email claim | Medium: needs `cognito-idp:AdminGetUser` IAM permission scoped to User Pool ARN, network call/latency/caching/failure handling | Adds IAM permission and dependency on Cognito availability; preserve `owner_sub` ownership; requires live IAM and auth tests | Recommended future hardening if strict sign-in-email matching is required |
| 3. Allow separate recipient address with explicit SNS confirmation | Good for controlled deployment: ownership remains `owner_sub`; recipient must confirm SNS subscription; no arbitrary unconfirmed delivery | Low: already implemented in subscription lifecycle; no Cognito changes | A signed-in user can cause SNS confirmation email to another address (requires authentication, API throttling applies); recipient consent required; admin override remains; ownership controls remain enforced | **Recommended for the first controlled development deployment** |

### 8.3 Recommendation

**Adopt Option 3 for VAYORA's first controlled development deployment**, while preserving all existing `owner_sub` controls:

- Keep preferences owned by verified `sub`; do not use email equality as ownership proof and do not weaken legacy fail-closed behavior.
- Keep SNS recipient confirmation mandatory; never treat subscription creation as proof of delivery.
- Keep admin override restricted to the verified `admin` group.
- Update the Notifications page helper text (done) so users are not told that only their sign-in email is allowed in every token case.
- Plan **Option 2** (backend `AdminGetUser` lookup, scoped IAM permission, caching, failure handling) before broader self-service production if the product requires recipient email to equal the verified Cognito account email. Option 1 remains possible only with live Cognito token customization.

No live Cognito configuration, users or claims were changed. Live recipient verification behavior is **NOT TESTED / BLOCKED** until deployment. Status: **PASS (design/UI), BLOCKED (live verification)**.

---

## 9. Backend deployment configuration

### 9.1 SAM parameter checklist with safe development defaults

| Parameter | Template default | Safe controlled-dev value | Notes |
| --- | --- | --- | --- |
| `StageName` | `dev` | `dev` | Used in API stage, function/table/topic/alarm names |
| `IngestionScheduleExpression` | `rate(1 hour)` | `rate(1 hour)` | Schedule is disabled until `IngestionScheduleEnabled=true` |
| `IngestionScheduleEnabled` | `false` | `false` until ingestion is intentionally tested | **Default changed from true to false in Phase 5.3** |
| `ForecastHours` | `48` | `48` | 6–48 |
| `CpcbEnabled` | `false` | `false` until key/secret/IAM verified | Enables observed provider and CPCB permissions |
| `CpcbApiKey` | `""` (NoEcho) | empty in AWS | Prefer Secrets Manager/SSM; never commit or paste secrets |
| `CpcbResourceId` | official OGD resource id | default | No change |
| `CpcbSecretProvider` | `env` | `env` until CPCB enabled; `secretsmanager` recommended when enabling CPCB | Provider-specific IAM is conditional |
| `CpcbApiKeySecretName` | `""` | empty until secret exists | Name only; do not invent secret |
| `CpcbSecretKmsKeyArn` | `""` | empty unless customer-managed KMS key is configured | Exact key ARN only |
| `NotificationEmail` | `""` | empty for controlled dev (avoid overlap with dynamic subscriptions) | Optional static filtered subscription |
| `NotificationGroundIds` | `""` | empty unless intentionally testing static subscription | Must not overlap dynamic subscribers |
| `CorsOrigins` | `""` | **required:** exact `https://<frontend-domain>` origin; no wildcard, no localhost for production | Backend fails startup in deployed mode if empty/wildcard |
| `EnableApiDocs` | `false` | `false` | Keep Swagger/OpenAPI disabled in deployed stages |
| `EnableDataProtection` | `false` | `false` for dev; `true` for production/shared | Enables PITR and deletion protection on all five tables |
| `EnableOperationalAlarms` | `false` | `false` or `true` after deciding alert recipient | Creates 17 alarms and dedicated ops topic |
| `AlarmNotificationEmail` | `""` | optional confirmed email | Separate from `NotificationEmail`; SNS confirmation required |
| `LogRetentionDays` | `14` | `14` or approved retention | Applied to both Lambda log groups |
| `Api5xxAlarmThreshold` | `1` | `1` or tuned | 5-minute Sum |
| `Api4xxAlarmThreshold` | `100` | tune for traffic | Includes expected auth/validation failures |
| `LambdaErrorAlarmThreshold` | `1` | `1` | 5-minute Sum |
| `LambdaThrottleAlarmThreshold` | `1` | `1` | 5-minute Sum |
| `ApiDurationAlarmThresholdMs` | `25000` | `25000` | API timeout 29000 ms |
| `IngestDurationAlarmThresholdMs` | `100000` | `100000` | Ingestion timeout 120000 ms; budget 100 s |
| `DynamoThrottleAlarmThreshold` | `1` | `1` | All five tables |
| `SnsDeliveryFailureAlarmThreshold` | `1` | `1` | Alerts topic |
| `IngestionFailureAlarmThreshold` | `1` | `1` | Request and forecast failure custom metrics |
| `NotificationPublishFailureAlarmThreshold` | `1` | `1` | Notification publish custom metric |
| `EnableBudget` | `false` | `false` until budget amount/email approved; enable when ready | Creates live budget only if true |
| `MonthlyBudgetAmount` | `20` | review and set your own USD estimate | Not a quote; configurable monthly limit |
| `BudgetAlertEmail` | `""` | optional | If empty, budget has no email notifications |
| `BudgetWarningThresholdPercent1` | `50` | `50` | Actual spend percentage |
| `BudgetWarningThresholdPercent2` | `80` | `80` | Actual spend percentage |
| `BudgetWarningThresholdPercent3` | `100` | `100` | Actual spend percentage |

### 9.2 Runtime environment checks

| Check | Status | Evidence |
| --- | --- | --- |
| `DEPLOYMENT_TARGET=aws` | **PASS** | Template Globals; test asserts value |
| Cognito User Pool ID and App Client ID wired to Lambda | **PASS (static)** | Template refs `UserPool`, `UserPoolClient`; outputs added for frontend/admin setup |
| AWS region is deployment region | **PASS (static)** | SAM/Deploy `region = ap-south-1`; Lambda runtime provides `AWS_REGION` (not manually overridden because it is reserved) |
| Explicit production CORS origins | **PASS (default empty)** | Template default empty; config rejects missing/wildcard origins; `samconfig.toml` warns to add exact origin |
| API docs disabled by default | **PASS** | `EnableApiDocs=false`; config defaults docs off when deployed |
| Ingestion schedule disabled default | **PASS** | `IngestionScheduleEnabled=false`; schedule state conditional |
| CPCB disabled unless configured | **PASS** | `CpcbEnabled=false`; secret conditions require enabled |
| SNS encryption | **PASS** | All SNS topics use `alias/aws/sns` |
| DynamoDB encryption | **PASS** | SSE enabled on all five tables |
| IAM policies scoped | **PASS (static)** | Existing and new tests; no wildcard resource/action for functions |
| Static notification config overlap | **PASS (default empty)** | Template defaults both empty; operator must avoid overlap; documented as M-1 |
| No real secrets committed | **PASS (static)** | `test_no_hardcoded_secrets_or_credentials`; no credentials requested |
| No localhost origins in production CORS | **PASS (default empty)** | Operator must supply exact origin; do not copy local list to prod |

### 9.3 CloudFormation outputs added

The template now also outputs `UserPoolId` and `UserPoolClientId` (alongside existing `ApiUrl`, function names, topic ARNs, schedule name and table names). These outputs let the deployment runbook retrieve values without hardcoding Cognito IDs. `OpsAlarmTopicArn` is output conditionally when alarms are enabled.

---

## 10. Frontend deployment readiness

### 10.1 Review findings

| Item | Status | Evidence / notes |
| --- | --- | --- |
| Production API base URL | **PASS (config)** | `VITE_API_BASE_URL` used; missing value in production build now throws a clear `CONFIGURATION_ERROR` instead of silently calling localhost. Local dev keeps convenience default only in Vite DEV. |
| Cognito User Pool / App Client config | **PASS (tests)** | `VITE_COGNITO_REGION` default `ap-south-1`, pool/client IDs required together; missing config shows clear setup error; no fake success. |
| API error handling | **PASS (tests)** | Typed `ApiClientError`, timeout/network/error envelopes, 401/403 handling on pages; tests pass. |
| Authentication expiry behavior | **PASS (tests)** | In-memory `expiresAt`; expired tokens return null; protected helpers refuse fetch without token. Automatic refresh remains future work (M-4). |
| Loading/error states | **PASS (tests)** | Page tests cover loading, validation and error states; build/lint pass. |
| No demo data/fake fallback in production | **PASS (static)** | Demo files `src/data/demo.ts` and `DemoBadge.tsx` are unused; LandingPage preview is explicitly labeled illustrative/demo; no page imports demo data or falls back to fake success. |
| No secrets in frontend env | **PASS (static)** | `.env.example` contains public values only; Cognito App Client has `GenerateSecret: false`; no secret keys in frontend code. |
| Build output/env-specific config | **PASS (build)** | `npm run build` passes; Vite env values are build-time; Amplify branch needs env vars and rebuild after changes. |
| Browser security/CORS compatibility | **PASS (fix/test)** | Backend CORS now allows `Authorization`, `Content-Type`, `X-Request-ID` with restricted methods and exact origins; preflight test passes. Live preflight **NOT TESTED / BLOCKED**. |
| Tokens storage | **PASS (tests)** | Memory-only; no localStorage/sessionStorage persistence; logout clears tokens. |
| Amplify deployment | **NOT TESTED / BLOCKED** | Not deployed; requires approved Amplify app, domain, env vars and branch build. |

### 10.2 Required Amplify environment variables

Set these in Amplify Hosting for the target branch (public values only). Vite bakes them at build time; changing them requires a new build.

| Variable | Source / value |
| --- | --- |
| `VITE_API_BASE_URL` | CloudFormation output `ApiUrl` (`https://<api-id>.execute-api.<region>.amazonaws.com/<StageName>`) |
| `VITE_COGNITO_REGION` | Deployment region, e.g. `ap-south-1` (match stack/Cognito) |
| `VITE_COGNITO_USER_POOL_ID` | CloudFormation output `UserPoolId` |
| `VITE_COGNITO_APP_CLIENT_ID` | CloudFormation output `UserPoolClientId` |
| `VITE_COGNITO_DOMAIN` | Optional; leave empty for current direct-auth flow (reserved for future Hosted UI) |

Build settings to verify in Amplify (prepare only, do not deploy without approval): repository root, app root/base directory `frontend` (if repository root is VAYORA), build command `npm run build`, output directory `dist`, and an SPA rewrite to `index.html` for client-side routes (`/dashboard`, `/grounds/...`, etc.).

### 10.3 Callback and logout URLs

- **Current flow:** the SPA calls Cognito `InitiateAuth` directly with `USER_PASSWORD_AUTH` and sends the access token to the API. The template App Client defines no OAuth flows, callback URLs, logout URLs or Hosted UI domain. **No callback/logout URL is required for the current application**, and no live Cognito changes are needed.
- **If Hosted UI/OAuth is added later:** configure exact HTTPS callback and logout URLs from the real Amplify domain (do not invent a domain), for example `<FRONTEND_ORIGIN>/login` (or chosen callback route) and `<FRONTEND_ORIGIN>/`, with no wildcards. That is future work requiring live Cognito update and approval.
- Verify the deployed SPA origin matches `CorsOrigins` exactly; no trailing slash mismatch, no wildcard, no localhost in production.

---

## 11. Deployment and rollback runbook

> **Do not run deployment or modifying commands in this phase.** Commands below are written for a future approved deployment. Replace all `<...>` placeholders with real values from your AWS account/profile and frontend domain; never paste credentials or secrets into chat, command history or committed files. All commands assume Git Bash/POSIX syntax on Windows or a shell with AWS CLI v2 and SAM CLI; use `"C:/Program Files/Amazon/AWSSAMCLI/bin/sam.cmd"` in Git Bash if `sam` is not on PATH.

### Command categories

- **[READ-ONLY]** — does not create, modify or delete AWS resources or application data.
- **[MODIFIES AWS]** — creates or changes AWS resources/configuration or deployment artifacts; do not run until prerequisites are met and the change set is reviewed.
- **[APPROVAL REQUIRED]** — explicit user approval required before execution (deployment execution, rollback/delete, budget creation, Cognito users/groups, enabling protections/alarms/budget, Amplify deployment, DynamoDB restore/delete).

### Step 1 — AWS account and region verification

**[READ-ONLY]**

```bash
aws --version
sam --version
python --version
aws sts get-caller-identity --profile <AWS_PROFILE>
aws configure get region --profile <AWS_PROFILE>
```

- Confirm the expected account ID and region (`ap-south-1` or approved region) before any modifying command.
- Do not print credentials or secret keys. If no profile exists, configure one locally without sharing values.

### Step 2 — Cost and budget review

**[READ-ONLY]**

- Review section 6 and current AWS Pricing Calculator estimates.
- Check existing AWS Budgets/Cost Explorer in the target account (requires approved account/profile; use console or `aws budgets describe-budgets --account-id <ACCOUNT_ID> --profile <AWS_PROFILE>`).
- Decide `MonthlyBudgetAmount`, threshold percentages and `BudgetAlertEmail`. Budget alerts are delayed and are not hard caps.

### Step 3 — AWS CLI and SAM CLI checks

**[READ-ONLY]**

```bash
aws --version
sam --version
```

Local environment verified: AWS CLI 2.44.1 and SAM CLI 1.175.0. Re-check in the deployment environment.

### Step 4 — AWS profile selection

**[READ-ONLY]**

```bash
export AWS_PROFILE=<AWS_PROFILE>
aws configure list --profile "$AWS_PROFILE"
aws sts get-caller-identity --profile "$AWS_PROFILE"
```

- Never commit profile names containing sensitive account details or any credentials.
- Confirm region with `aws configure get region --profile "$AWS_PROFILE"`.

### Step 5 — SAM validation and build

**[READ-ONLY]** (local validation/build; writes local build artifacts only)

```bash
cd backend
python -m compileall -q app scripts tests
python -m pytest -q
cd infrastructure
sam validate --lint --region ap-south-1
sam build
cd ../../frontend
npm run test:run
npm run build
npm run lint
```

Expected: all checks pass. Build success is a prerequisite, not proof of live readiness.

### Step 6 — CloudFormation change-set review

**[MODIFIES AWS]** (creates changeset and deployment artifacts; does not update stack resources until execution)

```bash
cd backend/infrastructure
sam deploy \
  --profile "$AWS_PROFILE" \
  --region ap-south-1 \
  --stack-name clear-air-window-backend \
  --capabilities CAPABILITY_IAM \
  --resolve-s3 \
  --no-execute-changeset \
  --parameter-overrides "<parameters from Step 7>"
```

**[READ-ONLY]**

```bash
aws cloudformation list-change-sets \
  --profile "$AWS_PROFILE" --region ap-south-1 \
  --stack-name clear-air-window-backend

aws cloudformation describe-change-set \
  --profile "$AWS_PROFILE" --region ap-south-1 \
  --stack-name clear-air-window-backend \
  --change-set-name <CHANGE_SET_NAME> \
  --query "Changes[].ResourceChange.{Action:Action,LogicalId:LogicalResourceId,Type:ResourceType,Replacement:Replacement}"
```

Review every action (Add/Modify/Remove), replacements, IAM changes, retained tables and new optional resources. Do not execute if any unexpected replacement or deletion appears. Execution is **[APPROVAL REQUIRED]**.

### Step 7 — Required parameters and configuration

Use the safe controlled-development values from section 9, replacing placeholders with real approved values. Never invent Cognito IDs, API URLs, Amplify domains or secrets.

Minimum safe example (placeholders only; `CorsOrigins` and emails must be real):

```text
StageName=dev
IngestionScheduleEnabled=false
CpcbEnabled=false
EnableApiDocs=false
CorsOrigins=https://<FRONTEND_ORIGIN>
EnableDataProtection=false
EnableOperationalAlarms=false
EnableBudget=false
```

For a monitored shared/dev stage after approval, consider:

```text
EnableOperationalAlarms=true
AlarmNotificationEmail=<OPS_ALERT_EMAIL>
EnableDataProtection=true
EnableBudget=true
MonthlyBudgetAmount=<USD_AMOUNT>
BudgetAlertEmail=<BILLING_EMAIL>
```

`samconfig.toml` now warns to add `CorsOrigins` and review optional flags. Bare `sam deploy` without an exact `CorsOrigins` will not start the deployed API correctly because deployed config rejects empty CORS.

### Step 8 — Backend deployment sequence

**[APPROVAL REQUIRED]** (execute the reviewed change set)

- Option A: execute the reviewed change set with `aws cloudformation execute-change-set --stack-name clear-air-window-backend --change-set-name <CHANGE_SET_NAME> --profile "$AWS_PROFILE" --region ap-south-1`.
- Option B: approved `sam deploy` with the exact reviewed parameters and `--confirm-changeset`/guided review.
- Wait for `CREATE_COMPLETE` or `UPDATE_COMPLETE`; do not disable rollback (`--disable-rollback false` / `N`).

**[READ-ONLY]**

```bash
aws cloudformation describe-stacks \
  --profile "$AWS_PROFILE" --region ap-south-1 \
  --stack-name clear-air-window-backend \
  --query "Stacks[0].{Status:StackStatus,Outputs:Outputs}" \
  --output table

sam logs --profile "$AWS_PROFILE" --region ap-south-1 \
  -n clear-air-window-dev-api --tail
sam logs --profile "$AWS_PROFILE" --region ap-south-1 \
  -n clear-air-window-dev-ingest --tail
```

Capture outputs: `ApiUrl`, `UserPoolId`, `UserPoolClientId`, `AlertsTopicArn`, table names, function names, ingestion schedule name and `OpsAlarmTopicArn` (if alarms enabled).

### Step 9 — Cognito admin-group setup

- The `admin` group is created by the stack (`AdminGroup`).
- Create an admin user and add to the group via AWS Console or CLI only with explicit approval (**[APPROVAL REQUIRED]**, modifies Cognito):

```bash
# APPROVAL REQUIRED — creates a Cognito user. Use a temporary password via secure method.
aws cognito-idp admin-create-user \
  --profile "$AWS_PROFILE" --region ap-south-1 \
  --user-pool-id <USER_POOL_ID> \
  --username <ADMIN_EMAIL> \
  --user-attributes Name=email,Value=<ADMIN_EMAIL> Name=email_verified,Value=true

aws cognito-idp admin-add-user-to-group \
  --profile "$AWS_PROFILE" --region ap-south-1 \
  --user-pool-id <USER_POOL_ID> \
  --username <ADMIN_EMAIL> \
  --group-name admin
```

- Do not paste temporary passwords into chat or commit them. Verify group membership via console or **[READ-ONLY]**:

```bash
aws cognito-idp admin-list-groups-for-user \
  --profile "$AWS_PROFILE" --region ap-south-1 \
  --user-pool-id <USER_POOL_ID> --username <ADMIN_EMAIL>
```

- Do not change Cognito claims, app client flows or callback URLs in this phase.

### Step 10 — Live API smoke tests

**[READ-ONLY]** public endpoints:

```bash
export API_URL="$(aws cloudformation describe-stacks \
  --profile "$AWS_PROFILE" --region ap-south-1 \
  --stack-name clear-air-window-backend \
  --query "Stacks[0].Outputs[?OutputKey=='ApiUrl'].OutputValue" --output text)"

curl -sS "$API_URL/health"
curl -sS "$API_URL/grounds"
curl -sS "$API_URL/grounds/compare?ground_ids=<GROUND_ID_1>,<GROUND_ID_2>"
curl -sS "$API_URL/air-quality/<GROUND_ID>?hours=24"
curl -sS "$API_URL/practice-windows/<GROUND_ID>"
curl -sS "$API_URL/recommendations?city=<CITY>"
curl -i "$API_URL/docs"   # expect 404/disabled when EnableApiDocs=false
```

**[MODIFIES DATA / APPROVAL REQUIRED]** authenticated write checks (do not run without approval and a real admin/owner user; creates ground/preferences and optionally SNS subscription):

- Sign in through the deployed frontend or approved Cognito flow; do not echo tokens or passwords.
- Verify protected requests without token return 401 and non-admin ground creation returns 403.
- Admin creates a test ground (`POST /grounds`) with valid data; verify 201 and read-back.
- Owner subscribes (`POST /notifications/subscribe`) and verifies preference saved; unsubscribe (`DELETE /notifications/subscribe/{ground_id}`) and verify lifecycle response.
- Validate CORS in step 13 before relying on browser results.

### Step 11 — SNS email confirmation

- After a user subscription, SNS sends a confirmation email to the recipient. The recipient must click the confirmation link; subscription creation alone is not proof of delivery.
- **[READ-ONLY]** verify subscription state:

```bash
aws sns list-subscriptions-by-topic \
  --profile "$AWS_PROFILE" --region ap-south-1 \
  --topic-arn "$ALERTS_TOPIC_ARN"

aws sns get-subscription-attributes \
  --profile "$AWS_PROFILE" --region ap-south-1 \
  --subscription-arn "<SUBSCRIPTION_ARN>"
```

- Confirm `SubscriptionArn` is not `PendingConfirmation` only after the recipient confirms. Keep `AlertsTopic` for user alerts; do not use it for operational alarms.
- If `AlarmNotificationEmail` is set, confirm the separate ops-topic subscription email as well.

### Step 12 — Frontend Amplify deployment preparation

**[READ-ONLY / console review]** preparation only; **do not deploy** without **[APPROVAL REQUIRED]**.

- Configure Amplify Hosting branch environment variables from section 10.2: `VITE_API_BASE_URL`, `VITE_COGNITO_REGION`, `VITE_COGNITO_USER_POOL_ID`, `VITE_COGNITO_APP_CLIENT_ID`; leave `VITE_COGNITO_DOMAIN` empty unless Hosted UI is intentionally added.
- Verify build command `npm run build`, output directory `dist`, app root/base directory `frontend` (if repo root is VAYORA), and SPA rewrite to `index.html`.
- Do not put secrets in `VITE_*` variables.
- Actual Amplify app creation/deployment/domain setup is **[APPROVAL REQUIRED]**; record frontend origin and update backend `CorsOrigins` only via approved stack update if it differs.

### Step 13 — CORS and Cognito callback verification

**[READ-ONLY]** (against deployed API after approval):

```bash
curl -i -X OPTIONS "$API_URL/grounds" \
  -H "Origin: <FRONTEND_ORIGIN>" \
  -H "Access-Control-Request-Method: GET" \
  -H "Access-Control-Request-Headers: authorization,content-type,x-request-id"

curl -i -X OPTIONS "$API_URL/notifications/subscribe" \
  -H "Origin: <FRONTEND_ORIGIN>" \
  -H "Access-Control-Request-Method: POST" \
  -H "Access-Control-Request-Headers: authorization,content-type"

aws cognito-idp describe-user-pool-client \
  --profile "$AWS_PROFILE" --region ap-south-1 \
  --user-pool-id <USER_POOL_ID> \
  --client-id <USER_POOL_CLIENT_ID>
```

- Expected: `Access-Control-Allow-Origin` equals the exact configured frontend origin (never `*`), `Access-Control-Allow-Headers` includes `authorization` and `content-type`, methods limited to `GET, POST, DELETE, OPTIONS`, credentials disabled.
- Current Cognito app client has no Hosted UI callback/logout URLs; verify configuration matches the current direct-auth flow. If Hosted UI is added later, configure exact HTTPS callback/logout URLs with explicit approval and test login/logout end to end.

### Step 14 — Monitoring and alarms

**[READ-ONLY]**

```bash
aws cloudwatch describe-alarms \
  --profile "$AWS_PROFILE" --region ap-south-1 \
  --alarm-name-prefix "clear-air-window-dev-" \
  --query "MetricAlarms[].{Name:AlarmName,State:StateValue,Metric:MetricName,Namespace:Namespace}"

aws logs describe-log-groups \
  --profile "$AWS_PROFILE" --region ap-south-1 \
  --log-group-name-prefix "/aws/lambda/clear-air-window-dev-" \
  --query "logGroups[].{Name:logGroupName,Retention:retentionInDays}"

aws sns list-subscriptions-by-topic \
  --profile "$AWS_PROFILE" --region ap-south-1 \
  --topic-arn "<OPS_TOPIC_ARN>"
```

- If alarms are disabled, enabling `EnableOperationalAlarms=true` is a **[MODIFIES AWS / APPROVAL REQUIRED]** stack update. Confirm ops email subscription after SNS confirmation.
- Budget creation/update (`EnableBudget=true`, amount, thresholds, email) is **[MODIFIES AWS / APPROVAL REQUIRED]** and requires billing review. Remember alerts can be delayed and are not hard caps.
- Verify CloudWatch logs exist, retain 14 days (or chosen value), and custom metric filters produce alarms only when logs arrive.

### Step 15 — Rollback procedure

- CloudFormation automatically rolls back a failed create/update when rollback is not disabled. Do not use `--disable-rollback`.
- If an update is stuck or a reviewed rollback is needed (**[APPROVAL REQUIRED]**, modifies stack):

```bash
# APPROVAL REQUIRED — cancels an in-progress stack update
aws cloudformation cancel-update-stack \
  --profile "$AWS_PROFILE" --region ap-south-1 \
  --stack-name clear-air-window-backend

# APPROVAL REQUIRED — rolls back the last successful stack operation where supported
aws cloudformation rollback-stack \
  --profile "$AWS_PROFILE" --region ap-south-1 \
  --stack-name clear-air-window-backend
```

- Stack deletion is destructive and **[APPROVAL REQUIRED]**:

```bash
# APPROVAL REQUIRED — deletes stack resources; retained DynamoDB tables remain
aws cloudformation delete-stack \
  --profile "$AWS_PROFILE" --region ap-south-1 \
  --stack-name clear-air-window-backend
aws cloudformation wait stack-delete-complete \
  --profile "$AWS_PROFILE" --region ap-south-1 \
  --stack-name clear-air-window-backend
```

- After rollback/deletion, verify retained DynamoDB tables, S3 deployment bucket and any optional budget/ops topic/alarms manually. Retained tables incur charges until removed; delete only with explicit approval.
- Rollback does not reverse third-party effects: SNS confirmation emails already sent, external provider calls already made, or CloudWatch logs already stored.
- Live rollback and deletion were **NOT TESTED**.

### Step 16 — Data recovery and DynamoDB protection

- Enable `EnableDataProtection=true` for production/shared stages via approved stack update (or initial approved deploy) to activate PITR and deletion protection on all five tables.
- **[READ-ONLY]** verify protection/PITR status:

```bash
aws dynamodb describe-table \
  --profile "$AWS_PROFILE" --region ap-south-1 \
  --table-name <TABLE_NAME> \
  --query "Table.{DeletionProtectionEnabled:DeletionProtectionEnabled,TableStatus:TableStatus}"

aws dynamodb describe-continuous-backups \
  --profile "$AWS_PROFILE" --region ap-south-1 \
  --table-name <TABLE_NAME> \
  --query "ContinuousBackupsDescription.PointInTimeRecoveryDescription"
```

- **[APPROVAL REQUIRED]** PITR restore creates a new table; it does not overwrite the source table:

```bash
# APPROVAL REQUIRED — creates a new restored table
aws dynamodb restore-table-to-point-in-time \
  --profile "$AWS_PROFILE" --region ap-south-1 \
  --source-table-name <SOURCE_TABLE_NAME> \
  --target-table-name <RESTORED_TABLE_NAME> \
  --restore-date-time <ISO_8601_TIME>
```

- After restore, validate data, then point the application/table-name environment variables to the restored table through an approved stack update. Do not delete or disable deletion protection on the source table without a separate explicit approval.
- To intentionally delete a protected table, deletion protection must be disabled first (**[MODIFIES AWS / APPROVAL REQUIRED]**); this is intentionally a two-step guardrail.
- Test restore and recovery procedures only on an approved non-production stage; live restore is **NOT TESTED**.

### Step 17 — Post-deployment security checklist

| Check | Status target | Verification |
| --- | --- | --- |
| `EnableApiDocs=false`; `/docs`, `/redoc`, `/openapi.json` disabled | Required | curl smoke test |
| Exact production `CorsOrigins`; no `*`, no localhost | Required | CORS preflight against API + CloudFormation parameter review |
| Deployed config rejects missing auth; Cognito pool/client wired | Required | Lambda logs/health and protected route checks |
| Admin group membership limited to intended admin | Required | Cognito console/CLI read-only |
| Protected endpoints return 401 without token and 403 for non-admin writes | Required | Live smoke tests (approval for write tests) |
| Notification ownership `owner_sub` enforced; ownerless legacy fails closed | Required | Existing tests + live subscribe/unsubscribe check |
| SNS recipient confirmation completed and verified; ops subscription separate | Required | SNS subscription attributes |
| No static notification recipient overlap with dynamic subscribers | Required | Parameter review |
| DynamoDB SSE + Retain + PITR/deletion protection enabled for shared/prod | Required for shared/prod | `describe-table` / PITR check |
| SNS encryption enabled on both topics | Required | Template + console check |
| CloudWatch alarms configured, thresholds reviewed, ops email confirmed | Required for prod | `describe-alarms` + SNS check |
| Budget reviewed and alert email confirmed (if enabled) | Recommended | Budgets console |
| Logs do not contain secrets/tokens/emails/owner_sub | Required | Log sampling review |
| No credentials/secrets in frontend build env, repo or chat | Required | Amplify env review + static scan |
| Secrets Manager/SSM/KMS IAM remains conditional and least privilege | Required | Template static tests + IAM policy review |
| Rollback path and retained-table cleanup understood | Required | Runbook review |
| No Phase 5.4 work started | Required | Scope check |

---

## 12. Files changed

| File | Change |
| --- | --- |
| `backend/infrastructure/template.yaml` | Added `EnableDataProtection` and conditional DynamoDB deletion protection + PITR on all five tables; added optional dedicated `OpsAlarmTopic`/`OpsAlarmEmailSubscription`; added log groups and three metric filters; added 17 conditional CloudWatch alarms and threshold parameters; added optional `AWS::Budgets::Budget` with configurable amount/thresholds/optional email; tightened CPCB IAM conditions to require `CpcbEnabled`; narrowed Secrets Manager ARN suffix from `*` to `-??????`; changed `IngestionScheduleEnabled` default to `false`; added `UserPoolId`, `UserPoolClientId` and conditional `OpsAlarmTopicArn` outputs |
| `backend/tests/test_infrastructure.py` | Updated subscription/output assertions; added regression tests for DynamoDB protection conditions/preserved settings, safe defaults, ops topic separation/encryption, alarm definitions/conditions/thresholds, log groups/metric filters/custom metrics, optional budget configuration, and CPCB IAM condition/narrowing |
| `backend/tests/test_api.py` | Expanded CORS preflight test to request `Authorization`/`Content-Type` and assert `Authorization` is allowed |
| `backend/app/main.py` | Added `Authorization` to CORS allowed headers (browser auth fix) |
| `backend/samconfig.toml` | Added explicit safe flags (`IngestionScheduleEnabled=false`, `EnableApiDocs=false`) and a warning to supply exact `CorsOrigins` and review optional protections/alarms/budget |
| `frontend/src/api/client.ts` | Added production fail-closed API base URL behavior with clear `CONFIGURATION_ERROR`; localhost convenience default limited to Vite development mode |
| `frontend/src/pages/NotificationsPage.tsx` | Corrected recipient/ownership helper text to match verified-sub ownership + SNS confirmation + admin override behavior |
| `frontend/.env.example` | Documented required production values, build-time behavior, dev-only localhost default and optional Hosted UI domain placeholder |
| `README.md` | Added complete project README with architecture and flow Mermaid diagrams, features, setup, API, security, observability, testing and deployment status |
| `backend/docs/PHASE_5_3_PRODUCTION_READINESS_REPORT.md` | This report |

No existing tests were removed or weakened. No secrets were added. No AWS resources were touched.

---

## 13. Automated test results

Actual local runs from this phase (Windows, Git Bash):

### Backend

```text
python -m compileall -q app scripts tests
exit 0

python -m pytest -q
317 passed, 1 warning in 10.87s
```

Warning: third-party Dash pytest plugin `PytestRemovedIn10Warning` (not introduced by Phase 5.3). A `pytest_asyncio` configuration deprecation warning was also emitted to stderr by the environment; it is non-blocking and unrelated to application logic.

### Frontend

```text
npm run test:run
Test Files  10 passed (10)
Tests       55 passed (55)

npm run build
✓ built in 465ms

npm run lint
Found 0 warnings and 0 errors.
Finished in 82ms on 45 files with 116 rules using 8 threads.
```

### Infrastructure

```text
sam validate --lint --region ap-south-1
template.yaml is a valid SAM Template

sam build
Build Succeeded
Built Artifacts  : .aws-sam\build
Built Template   : .aws-sam\build\template.yaml
Functions built  : ApiFunction, IngestFunction
```

### Tooling check

```text
aws --version
aws-cli/2.44.1 Python/3.14.10 Windows/11 exe/AMD64

sam --version
SAM CLI, version 1.175.0
```

### What was not tested

- No live AWS deployment, stack creation/update, change-set execution or rollback.
- No live Cognito sign-in, token issuance, admin-group or claim verification.
- No live API Gateway CORS preflight or throttling verification.
- No live SNS confirmation, email delivery or publish failure.
- No live CloudWatch alarm/metric filter evaluation or SNS ops email delivery.
- No live AWS Budget creation/alert.
- No live DynamoDB PITR restore or deletion-protection test.
- No live IAM policy evaluation with real Secrets Manager/SSM/KMS resources.
- No live Open-Meteo or CPCB calls.
- No Amplify deployment or browser production-config verification.

---

## 14. Remaining manual tasks

### Required before controlled development deployment

1. **Explicit approval** to proceed with deployment; do not run Phase 11 commands without it.
2. **AWS account/profile verification** and confirmation of region (`ap-south-1` or approved region); confirm no shared/production account surprises.
3. **Review cost/budget** and decide `MonthlyBudgetAmount`, thresholds and optional `BudgetAlertEmail`; understand budget alerts are delayed and not hard caps.
4. **Provide/confirm exact frontend origin** for `CorsOrigins`; do not use wildcard; do not include localhost in production CORS.
5. **Review SAM parameters** using section 9; confirm safe defaults: `IngestionScheduleEnabled=false`, `CpcbEnabled=false`, `EnableApiDocs=false`, `EnableDataProtection=false` (dev) or `true` (shared/prod), `EnableOperationalAlarms` decision, `EnableBudget` decision.
6. **Review CloudFormation change set** for unexpected replacements/removals; note tables have `Retain`, so deletion is blocked by design if protection enabled and retained tables must be cleaned up manually.
7. **Execute approved deployment**, then run live smoke tests.
8. **Retrieve outputs** (`ApiUrl`, `UserPoolId`, `UserPoolClientId`, `AlertsTopicArn`, table names) from CloudFormation; do not invent values.
9. **Create/confirm admin user** in Cognito `admin` group only with explicit approval; do not paste credentials.
10. **Confirm SNS email subscriptions** for user recipient and optional ops alarm email; verify subscription state.
11. **Configure Amplify environment variables** from CloudFormation outputs and review build/rewrite settings; deploy Amplify only with explicit approval.
12. **Verify CORS preflight** and Cognito direct-auth flow end to end.
13. **Enable monitoring/alarms and budget** when approved; confirm CloudWatch alarms and ops email.
14. **Verify DynamoDB protection** (`EnableDataProtection=true`) for production/shared and test restore on a non-production stage.
15. **Confirm no static notification overlap** (`NotificationEmail`/`NotificationGroundIds` vs dynamic subscriptions).

### Required before production / shared deployment (future)

1. Live verification of all **BLOCKED / NOT TESTED** items in section 13.
2. Enable DynamoDB PITR + deletion protection (`EnableDataProtection=true`) and test PITR restore.
3. Enable alarms (`EnableOperationalAlarms=true`) with confirmed ops email and tuned thresholds; review 4xx noise.
4. Review/implement additional application custom metrics listed in section 5.3 if needed.
5. Implement Option 2 trusted backend Cognito lookup if recipient email must match the verified account email; otherwise formally accept Option 3 with confirmation and throttling.
6. Decide whether to add a full secret ARN parameter instead of suffix pattern `-??????`; keep dedicated secret naming.
7. Wire automatic token refresh/re-login flow if desired; verify production Amplify/Cognito behavior.
8. Remove unused `frontend/src/data/demo.ts` and `DemoBadge.tsx` if no longer needed.
9. Confirm production CORS, hosted-ui callback/logout URLs (only if Hosted UI is added), budget hard-cap alternatives/account guardrails, and operational on-call runbook.
10. Update `backend/docs/AWS_DEPLOYMENT_GUIDE.md` or treat this report as the current deployment runbook (this report supersedes its outdated tooling notes).

---

## 15. Explicit confirmation: no AWS resources were deployed or modified

- **No AWS deployment was run.**
- **No CloudFormation stack was created, updated or deleted.**
- **No AWS resources were created, modified or deleted** (including Lambda, API Gateway, DynamoDB, Cognito, SNS topics/subscriptions, EventBridge Scheduler, CloudWatch log groups/alarms/metric filters, IAM roles/policies and S3 deployment buckets).
- **No live AWS Budget was created.**
- **No Cognito users, groups, claims, app clients or callback/logout URLs were changed.**
- **No live AWS API calls were made.**
- **No AWS credentials or secrets were requested, printed or committed.**
- **No Phase 5.4 work was started.**

All results in this report are from local static inspection, local automated tests and local SAM validation/build. They do **not** constitute live AWS verification or a claim of production readiness. Wait for explicit approval before any deployment-related action.

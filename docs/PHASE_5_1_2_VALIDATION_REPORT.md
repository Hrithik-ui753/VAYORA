# Phase 5.1.2 — Infrastructure Validation and Frontend Test Expansion

## 1. Executive summary

SAM CLI is installed in the development environment. SAM validation and build now pass after fixing an invalid conditional IAM policy structure in `template.yaml`. The SNS duplicate email subscription remains removed, and the filtered email subscription now requires both an email and at least one ground id. Frontend tests were expanded from 7 files / 23 tests to 9 files / 43 tests, all passing. Frontend build and lint pass. Backend regression tests pass with 218 tests.

## 2. SAM CLI availability

- SAM CLI is installed outside the normal command lookup path in Git Bash.
- Exact executable used: `C:\Program Files\Amazon\AWSSAMCLI\bin\sam.cmd`
- Version: `SAM CLI, version 1.175.0`
- `sam` was not available through `command -v sam`, so the executable path was used directly.
- A region must be supplied for validation in this environment (`--region ap-south-1`).

## 3. SAM validation and build results

| Command | Result |
| --- | --- |
| `sam validate --template infrastructure/template.yaml --region ap-south-1` | Initially FAILED, then PASS after template fix |
| `sam validate --template infrastructure/template.yaml --region ap-south-1 --lint` | PASS |
| `sam build --template infrastructure/template.yaml --build-dir .aws-sam/build` | PASS |

Initial validation error:

```text
InvalidResourceException('IngestFunction', "Policy at index 2 in the 'Policies' property is not valid")
```

## 4. Infrastructure findings

### Fixed: invalid conditional IAM policy shape

The `IngestFunction` used `!If` entries that returned bare statement lists instead of SAM policy documents. This made the template invalid. The conditionals were restructured into proper `Statement` policy documents.

### Fixed: duplicate SNS email subscription

The template previously created both `AlertEmailSubscription` (unfiltered) and `AlertEmailFilteredSubscription` (filtered by `ground_id`). The unfiltered resource was removed.

### Fixed: filtered subscription condition

The filtered subscription now uses `HasFilteredEmailSubscription`, which requires both:
- `NotificationEmail` is not empty.
- `NotificationGroundIds` is not empty.

This prevents creation of a filtered subscription with an empty ground id list.

### Other findings

- DynamoDB tables retain data and enable encryption at rest.
- DynamoDB point-in-time recovery is not configured.
- API Gateway throttling is configured.
- Cognito authorizer is configured only on `POST /grounds` and `POST /notifications/subscribe`; other routes remain public by design.
- The EventBridge schedule condition and target role remain unchanged and valid.
- IAM permissions remain scoped to the created tables, the alerts topic, and optional CPCB secret resources.

## 5. SNS resource verification

- `AlertsTopic` remains encrypted with `alias/aws/sns`.
- Only `AlertEmailFilteredSubscription` remains.
- It references `AlertsTopic`.
- It keeps `Protocol: email`, `FilterPolicyScope: MessageAttributes`, and `FilterPolicy.ground_id`.
- It is created only when `HasFilteredEmailSubscription` is true.
- IAM `sns:Publish` remains on the ingest function policy, and `sns:Subscribe` remains on the API function policy.

## 6. Frontend test files and coverage

| File | Coverage |
| --- | --- |
| `src/test/apiClient.test.ts` | Success, error envelopes, 401/403/404/422/500, network error, timeout, malformed response, bearer token, token not exposed in message |
| `src/test/auth.test.tsx` | Disabled auth, unauthenticated state, login failure, logout clearing |
| `src/test/errorBoundary.test.tsx` | Healthy render, fallback, retry/reset, safe fallback without stack traces |
| `src/test/dashboardPage.test.tsx` | Health status, backend unavailable, partial API failures, missing environmental data |
| `src/test/groundsPage.test.tsx` | Search, city filter, sorting, empty search, API failure |
| `src/test/groundDetailPage.test.tsx` | Missing coordinates, missing observed data, forecast-only status, navigation actions |
| `src/test/practiceWindowsPage.test.tsx` | Best window, alternative window, selected-hour details, missing-hour coverage, forecast-only limitations |
| `src/test/recommendationsPage.test.tsx` | Ranked grounds, expandable explanations, compare selection, practice-window navigation |
| `src/test/notificationsPage.test.tsx` | Invalid email, threshold validation, API failure, 401 authentication error, accepted versus confirmation messaging |

Fixtures are in `src/test/fixtures.ts` and follow the actual frontend response types.

## 7. Actual test counts

- Frontend test files: 9
- Frontend tests: 43 passed
- Backend tests: 218 passed, 1 warning

## 8. Build and lint results

- `npm run build`: PASS
- `npm run lint`: PASS (0 warnings, 0 errors)

## 9. Backend regression results

- `python -m pytest -q`: PASS (218 passed, 1 warning)
- `python -m compileall -q app scripts tests`: PASS

## 10. Remaining limitations

- No AWS resources were deployed.
- Existing deployed stacks may still contain the old unfiltered SNS subscription. A future deployment should review and remove it manually if present.
- The static filtered email subscription requires both `NotificationEmail` and `NotificationGroundIds`. If no ground ids are supplied, no static email subscription is created.
- SAM local invoke was not run.
- Backend tests still emit one existing pytest deprecation warning from an external plugin.
# Phase 5.1.1 — Engineering Remediation Report

## 1. Executive summary

Phase 5.1.1 added frontend automated testing, a reusable React Error Boundary, and corrected the duplicate SNS email subscription in the SAM template. Frontend build, lint, and tests pass. Backend tests and compile checks pass. SAM validation and build were not run because SAM CLI is not installed.

## 2. Testing framework added

- Vitest
- React Testing Library
- @testing-library/jest-dom
- @testing-library/user-event
- jsdom

Scripts:
- `npm test`
- `npm run test:run`

## 3. Frontend test coverage and actual results

Tests added:
- `src/test/apiClient.test.ts`: success, error envelopes, 401, 403, 404, 422, 500, network failure, timeout, malformed response, and token handling.
- `src/test/auth.test.tsx`: disabled authentication, unauthenticated state, login failure, logout clearing, and token handling.
- `src/test/errorBoundary.test.tsx`: healthy render, fallback, and reset.
- `src/test/groundsPage.test.tsx`: search filtering.
- `src/test/notificationsPage.test.tsx`: validation and successful submission.
- `src/test/dashboardPage.test.tsx`: backend health status.
- `src/test/practiceWindowsPage.test.tsx`: empty practice window state.

Result: 7 test files, 23 tests passed.

## 4. Error Boundary implementation

- Added `frontend/src/components/ErrorBoundary.tsx`.
- It is a class component using `getDerivedStateFromError` and `componentDidCatch`.
- It shows a branded fallback screen with retry and dashboard navigation.
- It logs only safe diagnostic details.
- It is integrated in `frontend/src/main.tsx` around the route tree.

## 5. Error Boundary test results

- Healthy child renders normally: PASS
- Throwing child shows fallback: PASS
- Retry resets the boundary: PASS

## 6. SNS duplication root cause

The template defined two email subscriptions for the same recipient:
- `AlertEmailSubscription`: unfiltered.
- `AlertEmailFilteredSubscription`: filtered by `ground_id`.

Both could deliver the same notification, causing duplicate email delivery.

## 7. Infrastructure changes

- Removed `AlertEmailSubscription`.
- Kept `AlertEmailFilteredSubscription` with its `ground_id` filter policy.
- Updated `backend/tests/test_infrastructure.py` to expect only the filtered subscription and verify the filter policy.

## 8. SNS migration considerations

A template change does not remove already-deployed AWS subscriptions. During a future deployment, review existing SNS subscriptions and remove any redundant unfiltered email subscription manually if it exists.

## 9. Files modified

Frontend:
- `frontend/package.json`
- `frontend/vite.config.ts`
- `frontend/tsconfig.app.json`
- `frontend/src/main.tsx`
- `frontend/src/components/ErrorBoundary.tsx`
- `frontend/src/test/setup.ts`
- `frontend/src/test/*.test.tsx`

Backend:
- `backend/infrastructure/template.yaml`
- `backend/tests/test_infrastructure.py`

## 10. Build, lint, frontend test and backend test results

- `npm run build`: PASS
- `npm run lint`: PASS (0 warnings, 0 errors)
- `npm run test:run`: PASS (23 tests)
- Backend `pytest`: PASS (218 passed, 1 warning)
- Backend `python -m compileall -q app scripts tests`: PASS

## 11. SAM validation/build results

- SAM CLI is not installed in this environment.
- Result: BLOCKED. No SAM validation or build was performed.

## 12. Remaining limitations

- SAM CLI is unavailable, so template deployment was not validated beyond static tests.
- Frontend tests mock API boundaries; they do not test live backend integration.
- Saved notification preferences still cannot be listed because no backend endpoint exists.
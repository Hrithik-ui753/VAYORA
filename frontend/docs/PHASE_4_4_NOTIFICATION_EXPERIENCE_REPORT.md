# Phase 4.4 — Smart Notification Experience Report

## 1. Summary

The Notifications page now provides a transparent, ground-specific subscription experience. It uses the existing subscription endpoint, displays backend-confirmed state only, and explains SNS confirmation and alert limitations. No fake subscription history is shown.

## 2. Files modified

- `frontend/src/pages/NotificationsPage.tsx`

## 3. Existing endpoints reused

- `GET /grounds`
- `POST /notifications/subscribe`

## 4. Features implemented

- Ground selector populated from the backend.
- Email and threshold controls with inline validation.
- Review of selected settings before submission.
- Submission loading, success, and failure states.
- Ground-specific subscription request.
- Response display for application subscription state, SNS registration state, and unconfirmed email delivery.
- Honest limitation when no saved preferences can be listed.
- Notification transparency section.
- Responsive layout.

## 5. Subscription state handling

- API acceptance is shown as "Accepted".
- Application subscription state is shown from `active`.
- SNS delivery registration is shown only when `sns_subscription_arn` is present.
- SNS email confirmation is never claimed as complete.
- Email delivery is shown as not confirmed by the response.
- No subscription history is fabricated because no list endpoint exists.

## 6. Security and authentication review

- The API client sends the access token from Cognito as a Bearer token when available.
- Tokens are kept in memory and are not logged or displayed.
- Unauthenticated requests can return `401 UNAUTHENTICATED`.
- Permission errors are handled as `403`.
- The backend enforces that a non-admin user cannot subscribe with another user's email.
- The frontend does not bypass backend authorization.

## 7. Backend capability assessment

A secure saved-preference listing endpoint is not currently exposed. The repository layer can read subscriptions by ground and subscription ID, but the schema keys subscriptions by ground and an email-derived subscription ID. There is no user ownership field. A safe GET endpoint would require an authenticated user identity, ownership rules, and schema or query changes. No insecure public listing endpoint was added. This remains a documented future enhancement.

## 8. Responsive testing results

Tested at 1440, 768, 390, and 360 pixel widths.

| Viewport | Result |
| --- | --- |
| 1440 × 900 | PASS |
| 768 × 1024 | PASS |
| 390 × 844 | PASS |
| 360 × 800 | PASS |

No horizontal page overflow or console errors were observed.

## 9. Build, lint and backend test results

- `npm run build`: PASS
- `npm run lint`: PASS (0 warnings, 0 errors)
- Backend `pytest`: PASS (218 passed, 1 warning)

## 10. Remaining limitations

- No endpoint exists to list or edit saved notification preferences.
- SNS email confirmation and actual delivery cannot be verified from the subscription response.
- Authenticated Cognito flows were verified at code level only; no live Cognito pool was available.
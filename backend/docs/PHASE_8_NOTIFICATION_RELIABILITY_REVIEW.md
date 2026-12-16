# Phase 8 - Notification Reliability Review

Project: Clear Air Window backend
Scope: `app/services/notification_service.py`, `app/services/secret_provider.py`, `infrastructure/template.yaml`, `tests/`

## Summary

The notification system was reviewed for subscription lifecycle, duplicate
prevention, alert correctness, failure handling, and security.

- Critical issues found: 0
- High issues found: 0
- Medium issues found: 0
- Low issues found: 0
- Code changes required: 0

## Findings by area

### 1. SNS subscription lifecycle

Existing behavior:
- One SNS email subscription is created per email and ground.
- The subscription uses a `ground_id` filter policy.
- SNS sends a confirmation email; delivery starts after confirmation.
- If delivery registration fails, the saved preference remains valid.
- Preferences can be recreated or updated without corrupting stored state.

Severity: None.

### 2. Duplicate notification prevention

Existing behavior:
- A material-change signature is claimed before publishing.
- A concurrent run with the same signature does not publish again.
- Re-evaluating the same state is suppressed as a duplicate.
- Cooldown prevents repeated alerts inside the configured window.

Severity: None.

### 3. Notification correctness

Existing behavior:
- Alerts are generated only for subscribed grounds.
- Thresholds are respected.
- Invalid or stale observed data changes the planning status to forecast-only or
  unavailable instead of creating misleading alerts.
- Observed AQI alerts and forecast-based alerts are distinguished in messages.
- Users cannot manage another user's preferences when authentication is enabled.

Severity: None.

### 4. Failure handling

Existing behavior:
- SNS publish failures are caught and reported as `publish_failed`.
- State is restored after a failed publish.
- A later run can retry and send the alert.
- Partial failures across grounds do not stop ingestion.
- Notification evaluation errors do not fail ingestion.

Severity: None.

### 5. Security

Existing behavior:
- `sns:Publish` is granted only to the ingestion Lambda.
- `sns:Subscribe` is granted only to the API Lambda.
- Email addresses are not used as log keys beyond subscription IDs.
- Secret values are not logged.
- Cognito authorization remains intact for notification endpoints.

Severity: None.

## Remaining risks

- SNS email subscriptions remain pending until the recipient confirms them.
- SNS delivery status is not tracked in the application database.
- A failed rollback after a publish failure can leave a claimed alert signature;
  the same exact state may then be skipped as a duplicate.
- Live SNS throttling or account limits were not tested.

## Regression tests

Existing tests cover:
- Baseline recording without sending.
- Material change notification.
- Cooldown suppression.
- Planning status change.
- Unavailable ground notification.
- Duplicate signature suppression.
- Publish failure and retry.
- SNS publisher request construction.
- Subject sanitization.
- Topic-not-configured behavior.

## Test results

- `sam validate --lint --template infrastructure/template.yaml`: valid SAM template, no lint errors.
- `sam build --template infrastructure/template.yaml`: build succeeded.
- `python -m pytest -q`: 218 passed, 1 warning.
- `python -m compileall -q app scripts tests`: passed.

# Phase 5.1.3 — SNS Subscription Migration Audit

## 1. Architecture overview

VAYORA uses one SNS topic, `AlertsTopic`, encrypted with the AWS managed SNS key. Two subscription paths can exist:

1. A static CloudFormation-managed email subscription.
2. Dynamic per-email and per-ground email subscriptions created by the API.

The ingest Lambda evaluates active notification preferences and publishes one message per material change. The message includes the `ground_id`, `planning_status`, and `alert_type` message attributes. SNS then applies each subscription's filter policy.

## 2. Static and dynamic subscription comparison

| Area | Static CloudFormation subscription | Dynamic application subscription |
| --- | --- | --- |
| Resource | `AlertEmailFilteredSubscription` in `backend/infrastructure/template.yaml` | `SNS::Subscription` created by `SnsSubscriptionManager.ensure_email_subscription` |
| Trigger | Stack deployment when `HasFilteredEmailSubscription` is true | `POST /notifications/subscribe` in live mode |
| Email source | `NotificationEmail` parameter | `NotificationSubscription.email` in DynamoDB |
| Ground source | `NotificationGroundIds` comma-separated parameter | `NotificationSubscription.ground_id` |
| Filter scope | `MessageAttributes` | `MessageAttributes` |
| Filter policy | `ground_id: [<configured ground ids>]` | `ground_id: [<single ground id>]` |
| Source of truth | CloudFormation stack | DynamoDB notification preference plus `sns_subscription_arn` |
| Confirmation | SNS email confirmation | SNS email confirmation |
| Lifecycle | Stack update or deletion | Application create/update path; no unsubscribe path exists |

Both paths use the same topic and the same `ground_id` message attribute. The template condition creates the static subscription only when both the email and at least one ground id are configured.

## 3. Duplicate-delivery risk analysis

SNS delivers a message once for each matching subscription. If the same email endpoint has multiple matching subscriptions, duplicate delivery is possible. The exact behavior for repeated `Subscribe` calls with the same email and topic must be verified in a non-production AWS environment.

| Scenario | Can duplicate delivery happen? | Explanation |
| --- | --- | --- |
| Same email and ground in static and dynamic paths | Yes, if both subscriptions are confirmed and SNS treats them as separate subscriptions | Both filter policies match the same `ground_id`. The API publishes one message, but SNS can fan it out to both subscriptions. |
| Same email subscribed to multiple grounds dynamically | No for a single ground message | Each ground has its own filter policy. A message for ground A matches only the ground A subscription. |
| Same email in static (multi-ground) and dynamic (multiple grounds) | Yes for each overlapping ground | The static subscription matches every ground in its list. Each dynamic subscription adds another match for the same email. |
| Different emails subscribed to the same ground | No duplicate per recipient | Each email endpoint is a separate subscriber and receives one copy. |
| Empty notification ground IDs | No static subscription | `HasFilteredEmailSubscription` is false when `NotificationGroundIds` is empty. Dynamic subscriptions still work. |
| Pending SNS email confirmation | Not yet, but risk remains after confirmation | An unconfirmed subscription does not deliver. If both paths are pending and both are confirmed, the overlap still applies. |
| Existing subscription resubmission | Usually no, if `sns_subscription_arn` is stored | The service updates the DynamoDB record and skips SNS registration when the ARN already exists. |
| Concurrent or failed first registration | Yes, potentially | Two requests or a retry after a failure can call SNS `Subscribe` more than once before an ARN is stored. |

The removal of the old unfiltered subscription does not remove all duplicate-delivery risk. Overlap between the static filtered subscription and dynamic subscriptions remains possible.

## 4. Findings and severity

| ID | Severity | Finding | Impact | Recommended action |
| --- | --- | --- | --- | --- |
| SNS-01 | HIGH | Static filtered and dynamic per-ground subscriptions can overlap for the same email and ground. | A recipient can receive duplicate emails for one alert. | Use the migration runbook. Choose one ownership path per recipient and verify with a non-production delivery test. |
| SNS-02 | HIGH | Deactivating a DynamoDB preference does not remove its SNS subscription. | An inactive preference can still receive messages published for another active subscriber on the same ground. | Add an unsubscribe or cleanup path before relying on `active=false`. Until then, document that deactivation is not a delivery stop. |
| SNS-03 | MEDIUM | Dynamic registration is not idempotent under concurrency or retry. | Repeated `Subscribe` calls can create duplicate SNS subscriptions for one email and ground. | Add a registration state or idempotency check, and verify existing topic subscriptions before creating a new one. |
| SNS-04 | MEDIUM | The code stores the `Subscribe` response value as `sns_subscription_arn` without checking whether it is a real ARN. | Email subscriptions can return a pending status value instead of an ARN. Future resubmissions may skip registration. | Treat pending confirmation explicitly and verify the returned value before storing it as an ARN. |
| SNS-05 | MEDIUM | No lifecycle cleanup exists for SNS subscriptions. | Old subscriptions remain after preference changes, email removal, or test use. | Add a controlled unsubscribe flow and periodic reconciliation. |
| SNS-06 | LOW | Static `NotificationGroundIds` is split on commas without trimming or id validation. | Spaces or invalid ids can produce filter values that never match. | Validate and trim the parameter before deployment. |
| SNS-07 | LOW | No automated tests cover `SnsSubscriptionManager`. | Registration behavior and request shape can regress without a backend test failure. | Add unit tests with a fake SNS client. |
| SNS-08 | INFORMATIONAL | Both paths use `MessageAttributes` and `ground_id`, so filter behavior is aligned. | No immediate issue. | Keep the filter scope consistent in both paths. |

## 5. Migration steps (runbook, not executed)

Do not run these steps from this audit. Use a change window and a non-production rehearsal first.

### Step 1 — Read-only discovery

1. List topic subscriptions with a read-only command. Use redacted output.
2. Record for each subscription:
   - Redacted subscription identifier.
   - Protocol.
   - Redacted endpoint.
   - Confirmation state.
   - Filter policy and filter scope.
   - Owner or creation source if available.
3. List stack resources with a read-only CloudFormation command. Find the physical resource ID of `AlertEmailFilteredSubscription`.
4. Read DynamoDB notification records with a projection that excludes email. Record `subscription_id`, `ground_id`, `active`, and `sns_subscription_arn` using redacted identifiers.

### Step 2 — Identify ownership

- A subscription is CloudFormation-managed when its physical ID matches the stack resource.
- A subscription is application-managed when its ARN appears in `sns_subscription_arn` for a DynamoDB preference.
- A subscription with no owner record is an orphan and must be investigated before removal.
- Do not manually delete a CloudFormation-managed subscription. Change it through the stack.

### Step 3 — Apply redundant-subscription criteria

Remove a static subscription only when all are true:

- The same recipient also has a confirmed dynamic subscription for every ground in the static filter.
- The dynamic subscription ARN is stored in DynamoDB and the preference is active.
- The recipient does not rely on the static subscription as an operations or admin mailbox.
- The stack change is reviewed and rollback is prepared.

Remove a dynamic subscription only when all are true:

- It is not the ARN stored for an active DynamoDB preference.
- It is not managed by CloudFormation.
- It is confirmed obsolete by the owner or by a reconciliation record.

### Step 4 — Replacement verification

1. Verify the replacement dynamic subscription is confirmed.
2. Verify its filter policy contains exactly the intended `ground_id`.
3. Verify the DynamoDB preference stores the matching subscription ARN.
4. In a non-production topic, publish one controlled message with a test `ground_id` attribute.
5. Confirm the recipient gets exactly one message.
6. Confirm a second ground message does not reach the first ground's subscriber.
7. Confirm the inactive-preference case does not deliver.

### Step 5 — Safe removal order

1. Remove or disable the redundant static subscription through a CloudFormation change set. Do not delete it directly.
2. Wait until the stack update is stable.
3. Remove one duplicate dynamic subscription at a time, only after confirming it is not the active replacement.
4. Clear or replace stale ARN values in DynamoDB after the SNS change.
5. Re-run discovery to confirm no overlap remains.

### Step 6 — Rollback procedure

- Keep a redacted export of all subscriptions and filter policies before changes.
- For a failed stack change, roll back the CloudFormation stack to the previous stable version.
- For a removed dynamic subscription, create it again through the application or a controlled SNS subscribe call. Email confirmation may be required again.
- If duplicate delivery appears after rollback, disable the affected static parameter first and investigate before more changes.

### Step 7 — Post-migration delivery checks

- Confirm one message per recipient and ground.
- Confirm pending subscriptions are visible and resolved.
- Confirm inactive preferences do not receive messages.
- Confirm cooldown and duplicate-signature suppression still work in logs.
- Confirm the static subscription is absent or intentionally retained.
- Confirm IAM permissions remain scoped to the topic.

## 6. Rollback plan summary

The rollback baseline is the exported redacted subscription list plus the previous CloudFormation stack template. Any static change must go through CloudFormation. Any dynamic change must be reversible through the application or by re-subscribing the affected endpoint. Re-subscription may require recipient confirmation.

## 7. Test results

| Check | Result |
| --- | --- |
| Backend `pytest` | PASS — 218 passed, 1 warning |
| Infrastructure tests in `tests/test_infrastructure.py` | PASS as part of the backend suite |
| `sam validate --lint --region ap-south-1` | PASS |
| `sam build` | PASS |

No source code was changed during this audit. No AWS resources were contacted, changed, or deployed.

## 8. Outstanding AWS verification requirements

- Confirm whether SNS creates a new subscription or returns the existing one for repeated email `Subscribe` calls with the same endpoint and topic.
- Confirm whether two email subscriptions with the same endpoint but different filter policies both deliver to the recipient.
- Confirm the exact `SubscriptionArn` value returned for pending email confirmation.
- Confirm email endpoint case handling between the static parameter and the lowercased application email.
- Confirm the behavior of `active=false` in this application against existing SNS subscriptions.
- Decide whether SNS delivery status logging or a reconciliation job is needed.
- Confirm the static subscription's ownership and purpose before removing it from any deployed stack.

## 9. Files inspected

- `backend/infrastructure/template.yaml`
- `backend/app/services/notification_service.py`
- `backend/app/services/ingestion_service.py`
- `backend/app/api/routes.py`
- `backend/app/models/recommendation.py`
- `backend/app/repositories/base.py`
- `backend/app/repositories/dynamodb_repository.py`
- `backend/tests/test_notifications.py`
- `backend/tests/test_infrastructure.py`
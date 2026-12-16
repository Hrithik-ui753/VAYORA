# Final Code Review — Clear Air Window Backend

Review scope: handlers, services, repositories, models, configuration, template and
tests. No deployment or live AWS calls were performed.

## Critical

None identified after Phase 4.5 hardening. Core data paths keep observed and
forecast AQI separate, missing values are not converted to zero, and invalid
observations are excluded from ranking.

## High

### 1. CPCB secret JSON parsing accepted malformed JSON as a key
- File/function: `app/services/secret_provider.py::_extract_secret_value`
- Problem: a secret starting with `{` but containing invalid JSON fell through and
  could be returned as the API key.
- Impact: malformed secret configuration could be sent to the CPCB API or hide a
  configuration error.
- Fix implemented: invalid JSON now raises `ProviderError` with category
  `secret_unavailable`.
- Test coverage: `tests/test_secret_provider.py::test_secrets_manager_invalid_json`.

### 2. Secret cache was shared across different secret identifiers
- File/function: `app/services/secret_provider.py::CpcbApiKeyResolver.get_api_key`
- Problem: a single `_cached` value was reused even when the provider or secret
  name changed.
- Impact: a stale or wrong secret could be used after configuration changes.
- Fix implemented: cache is keyed by `(provider, secret name)` and validated
  against expiry.
- Test coverage: `tests/test_secret_provider.py::test_different_secret_identifiers_do_not_share_cache`,
  `test_changing_provider_does_not_reuse_stale_secret`.

### 3. Unsupported secret provider was not rejected explicitly
- File/function: `app/services/secret_provider.py::CpcbApiKeyResolver.get_api_key`
- Problem: an unknown provider fell through to the SSM code path.
- Impact: confusing failures instead of a clear configuration error.
- Fix implemented: unknown providers raise `SecretNotConfigured`.
- Test coverage: Settings validation plus
  `tests/test_secret_provider.py::test_unsupported_provider_fails_safely`.

## Medium

### 4. API Lambda granted an unused DynamoDB batch-write permission
- File/function: `infrastructure/template.yaml` (ApiFunction policy)
- Problem: `dynamodb:BatchWriteItem` was granted to the API even though only
  ingestion uses batch writes.
- Impact: broader IAM permission than required.
- Fix implemented: permission removed from the API Lambda.
- Test coverage: `tests/test_infrastructure.py::test_iam_scopes`.

### 5. CPCB secret permissions were granted for both providers at once
- File/function: `infrastructure/template.yaml` (IngestFunction policy)
- Problem: one statement granted both Secrets Manager and SSM actions regardless
  of the selected provider.
- Impact: unnecessary permission surface.
- Fix implemented: split into provider-conditional statements.
- Test coverage: `tests/test_infrastructure.py::test_iam_scopes`.

### 6. Notification delivery subscription attributes are set only at creation
- File/function: `app/services/notification_service.py::SnsSubscriptionManager.ensure_email_subscription`
- Problem: if an SNS email subscription already exists, re-subscribing may not
  update its filter policy.
- Impact: a changed ground filter may not take effect for an existing
  subscription.
- Fix recommended: call `sns:SetSubscriptionAttributes` when the subscription
  already exists, or document that filter changes require a new subscription.
- Test coverage: not covered; documented as a limitation.

### 7. Secret cache had no expiry
- File/function: `app/services/secret_provider.py::CpcbApiKeyResolver`
- Problem: secrets were cached for the life of the Lambda container with no TTL.
- Impact: rotated secrets would not be picked up without a container restart.
- Fix implemented: time-based cache expiry with configurable TTL.
- Test coverage: `tests/test_secret_provider.py::test_cache_expiry_triggers_new_retrieval`.

## Low

### 8. Memory repository `update_subscription` always increments version
- File/function: `app/repositories/memory_repository.py::update_subscription`
- Problem: the stored version is set to `expected_version + 1` instead of the
  candidate's version.
- Impact: none in practice because the service passes the matching version, but
  the repository ignores the candidate version field.
- Fix recommended: store `subscription.version` after validating `expected_version`.
- Test coverage: notification CAS tests pass.

### 9. DynamoDB `create_subscription` condition checks only `subscription_id`
- File/function: `app/repositories/dynamodb_repository.py::create_subscription`
- Problem: the condition expression checks `attribute_not_exists(subscription_id)`
  rather than the full composite key.
- Impact: low; DynamoDB evaluates the condition on the targeted item, so the
  composite key still protects cross-partition rows.
- Fix recommended: use `attribute_not_exists(ground_id) AND attribute_not_exists(subscription_id)`.
- Test coverage: not covered.

### 10. Logging publisher logs full notification messages
- File/function: `app/services/notification_service.py::LoggingPublisher.publish`
- Problem: local mock publisher logs the full message body.
- Impact: acceptable in local/mock mode, but must not be enabled in production.
- Fix: mock mode is disabled in the SAM template (`MOCK_MODE=false`).
- Test coverage: not covered.

## Informational

### 11. No authentication or rate limiting is implemented
- File/function: `app/api/routes.py`, `app/main.py`
- Problem: the API has no user authentication and no rate limiting.
- Impact: not production-secure for public internet use without an additional
  layer such as API Gateway usage plans or a WAF.
- Fix recommended: add authentication and throttling before public deployment.
- Test coverage: not applicable.

### 12. SNS email subscriptions require manual confirmation
- File/function: `app/services/notification_service.py::SnsSubscriptionManager`
- Problem: SNS sends a confirmation email and delivery starts only after
  confirmation.
- Impact: expected operational step, not a defect.
- Test coverage: not applicable.

### 13. EventBridge schedule can be disabled
- File/function: `infrastructure/template.yaml::HourlyIngestionSchedule`
- Problem: none; `IngestionScheduleEnabled` controls the schedule state.
- Impact: supports controlled deployments.
- Test coverage: `tests/test_infrastructure.py::test_scheduler_and_email_subscription`.

### 14. Cache and repository state are process-local
- File/function: `app/config.py::get_settings`, `app/services/secret_provider.py`
- Problem: settings and secret caches are in-memory.
- Impact: expected for Lambda containers; values refresh on new containers.
- Test coverage: not applicable.

## Data and engine review notes

- Observed AQI and forecast AQI remain distinct throughout the models and
  ranking engine.
- CPCB AQI uses the Indian CPCB scale and is never mixed with forecast
  concentrations.
- Invalid observations are skipped and never influence rankings.
- Missing values remain null and are not replaced with zero.
- Practice windows handle both `:00` and `:30` UTC slot offsets.
- Returned practice windows are non-overlapping.
- Ranking is deterministic for equivalent input because sort keys include the
  forecast timestamp.
- Forecast-only results are labelled in API responses and notification messages.

## Test summary

- Total tests after this phase: 199 passed, 1 warning.
- New secret-management tests: 34.
- Compilation: `python -m compileall -q app scripts tests` passed.
- Sample generation: `python scripts/generate_samples.py` passed.
- SAM CLI: not installed, so `sam validate --lint` and `sam build` could not run.
}
# Phase 5 - Security Hardening Review

Project: Clear Air Window backend
Scope: `app/`, `infrastructure/template.yaml`, `docs/`, `tests/`
No AWS deployment or live resource changes were made.

## Summary

- Critical issues fixed: 0
- High issues fixed: 0
- Medium issues fixed: 4
- Low issues fixed: 2
- Issues left for configuration or deployment work: 4

## Issues fixed

| ID | Severity | Area | Finding | Impact | Affected files | Fix |
|---|---|---|---|---|---|---|
| SEC-01 | Medium | CORS | CORS allowed all methods and all headers. | A browser could send unexpected methods or headers to the API. | `app/main.py` | Restricted CORS to `GET`, `POST`, `OPTIONS` and to `Accept`, `Content-Type`, `X-Request-ID`. |
| SEC-02 | Medium | Request size | No request body size limit existed. | A client could send a very large body and exhaust Lambda memory or time. | `app/main.py` | Added middleware that rejects bodies larger than 1 MiB with HTTP 413. |
| SEC-03 | Medium | API Gateway throttling | The REST API stage had no default throttling. | The API had no per-stage rate or burst protection. | `infrastructure/template.yaml` | Added wildcard `MethodSettings` with `ThrottlingRateLimit: 50` and `ThrottlingBurstLimit: 100`. |
| SEC-04 | Medium | Input validation | Path parameters were not validated against the ground ID pattern. | Invalid IDs reached repository calls instead of being rejected at the API boundary. | `app/api/routes.py` | Added `Path(..., pattern=GROUND_ID_PATTERN.pattern)` to ground ID path parameters. |
| SEC-05 | Low | DynamoDB encryption | Encryption at rest was not declared explicitly. | The security posture depended on the AWS default instead of an explicit template setting. | `infrastructure/template.yaml` | Added `SSESpecification.SSEEnabled: true` to all five DynamoDB tables. |
| SEC-06 | Low | CORS origins | Origins are already supplied by `CorsOrigins`, but defaults are local origins. | Production must set `CorsOrigins` to the real frontend origin. | `infrastructure/template.yaml`, `app/config.py` | No code change; documented as deployment configuration. |

## Issues that still require configuration or deployment work

| ID | Severity | Area | Finding | Required action |
|---|---|---|---|---|
| SEC-07 | Medium | Authentication and authorization | The API has no authentication or authorization. Public write endpoints (`POST /grounds`, `POST /notifications/subscribe`) can be called by anyone. | Add an API Gateway authorizer or application-level API key before production. This was not changed because it would alter the public API contract and break existing clients. |
| SEC-08 | Low | CPCB secret ARN wildcard | The Secrets Manager IAM resource uses `${CpcbApiKeySecretName}*`. | The wildcard is required for the AWS-generated six-character secret suffix. Restrict deployments to a dedicated secret name prefix and review the secret name before deployment. |
| SEC-09 | Low | API documentation | OpenAPI and Swagger UI are disabled by default in production (`EnableApiDocs=false`). | Keep `EnableApiDocs=false` for production stages. Enable only for trusted review environments. |
| SEC-10 | Low | DynamoDB recovery | Point-in-time recovery and deletion protection are not enabled. | Enable these settings during deployment if the production data requires them. They are operational settings, not code changes. |

## Verified controls

- Error responses do not include exception details or stack traces. `app/main.py` returns a generic `INTERNAL_ERROR` message.
- Secret values are not logged. `app/services/secret_provider.py` logs only the provider, secret name, and error code or type.
- CPCB secret permissions are split by provider and remain conditional. `infrastructure/template.yaml`.
- DynamoDB permissions use table and index ARNs. No `Resource: "*"` is used for DynamoDB, SNS, or KMS.
- SNS topic encryption uses `alias/aws/sns`. `infrastructure/template.yaml`.
- CORS credentials are disabled (`allow_credentials=False`).
- Input validation exists for ground IDs, city, email, coordinates, and notification thresholds.

## Regression tests added

- `tests/test_api.py`: oversized request body returns 413.
- `tests/test_api.py`: invalid ground ID path returns 422.
- `tests/test_api.py`: CORS preflight does not allow `DELETE`.
- `tests/test_infrastructure.py`: API Gateway default throttling is configured.
- `tests/test_infrastructure.py`: every DynamoDB table enables SSE.

## Test results

- `sam validate --lint --template infrastructure/template.yaml`: valid SAM template, no lint errors.
- `sam build --template infrastructure/template.yaml`: build succeeded.
- `python -m pytest -q`: 209 passed, 1 warning.
- `python -m compileall -q app scripts tests`: passed.

## Remaining warnings

- Pytest reports one unrelated deprecation warning from the dash testing plugin.
- SAM validation and build produce no warnings.
- Live AWS permissions, throttling behavior, and encryption settings were not deployed or tested against AWS.

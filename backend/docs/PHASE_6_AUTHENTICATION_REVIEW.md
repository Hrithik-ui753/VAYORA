# Phase 6 - Authentication and Authorization Review

Project: Clear Air Window backend
Scope: `app/`, `infrastructure/template.yaml`, `tests/`, `docs/`

## Summary

Authentication is implemented with Amazon Cognito User Pools and API Gateway JWT
authorization at the infrastructure level. Application code validates JWTs when
Cognito settings are present and enforces user and administrator boundaries.

- Public read endpoints remain public.
- `POST /grounds` requires an administrator.
- `POST /notifications/subscribe` requires an authenticated user.
- Users cannot subscribe using another user's email unless they are administrators.

## Infrastructure changes

- Added `AWS::Cognito::UserPool`, `AWS::Cognito::UserPoolClient`, and
  `AWS::Cognito::UserPoolGroup` resources.
- Added a Cognito authorizer to `AWS::Serverless::Api`.
- Protected only `POST /grounds` and `POST /notifications/subscribe`.
- Added Cognito settings to Lambda environment variables:
  - `COGNITO_REGION`
  - `COGNITO_USER_POOL_ID`
  - `COGNITO_APP_CLIENT_ID`

## Application changes

- Added `app/services/auth.py` with `TokenVerifier`.
- Added `app/api/auth.py` with authentication and authorization dependencies.
- Token validation checks signature, issuer, audience, and expiry.
- Added `cognito_region`, `cognito_user_pool_id`, and `cognito_app_client_id`
  settings.
- Authentication is disabled automatically when Cognito settings are absent.
  This keeps local development and tests practical.

## Authorization boundaries

- Anonymous users: public read endpoints only.
- Authenticated users: can subscribe notifications for their own email.
- Administrators: members of the Cognito `admin` group can create grounds.
- Cross-user notification changes are rejected with HTTP 403.

## Frontend integration requirements

- Add Cognito hosted UI or SDK login.
- Store access tokens in memory, not in long-lived browser storage.
- Send `Authorization: Bearer <access token>` on protected POST requests.
- Handle HTTP 401 by refreshing or redirecting to login.
- Handle HTTP 403 as an authorization failure.

## Security limitations

- Authentication depends on Cognito being configured in the deployed stack.
- Local development and tests run with authentication disabled by default.
- Authorization is based on Cognito groups. Group membership must be managed
  in Cognito.
- No per-user ownership table is added for notification subscriptions. Email
  matching is used to prevent cross-user changes.

## Test results

- `sam validate --lint --template infrastructure/template.yaml`: valid SAM template, no lint errors.
- `sam build --template infrastructure/template.yaml`: build succeeded.
- `python -m pytest -q`: 217 passed, 1 warning.
- `python -m compileall -q app scripts tests`: passed.

## Regression tests added

- Missing token returns 401.
- Invalid token returns 401.
- Expired token returns 401.
- Wrong issuer returns 401.
- Non-admin token is forbidden from creating grounds.
- Admin token can create grounds.
- User token cannot subscribe for another email.
- User token can subscribe for its own email.

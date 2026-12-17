# VAYORA — Clear Air Window

VAYORA (internally **Clear Air Window**) is an environmental intelligence platform for cricket practice planning. It registers cricket grounds, compares air-quality conditions, ranks practice windows, reports data confidence, and sends email alerts when conditions change materially.

> **Planning aid only:** the Ground Intelligence Score and practice windows are comparative planning indicators. They are not medical safety ratings and must not be used as official health advice. Forecast values are modelled estimates, never measured AQI.

---

## Table of contents

- [Features](#features)
- [Architecture](#architecture)
  - [System context](#system-context)
  - [AWS deployment architecture](#aws-deployment-architecture)
  - [Backend components](#backend-components)
  - [Request and data flows](#request-and-data-flows)
  - [Notification lifecycle](#notification-lifecycle)
  - [Data model](#data-model)
- [Technology stack](#technology-stack)
- [Repository layout](#repository-layout)
- [Local development](#local-development)
- [Configuration](#configuration)
- [API reference](#api-reference)
- [Authentication and security](#authentication-and-security)
- [Observability and operations](#observability-and-operations)
- [Testing and validation](#testing-and-validation)
- [Deployment status](#deployment-status)
- [Documentation](#documentation)

---

## Features

- **Ground registry:** register cricket grounds with location, city and optional nearest CPCB monitoring station.
- **Ground comparison:** score and rank 2–10 grounds with the Ground Intelligence Score, including forecast-only handling.
- **Air quality views:** observed CPCB/OGD AQI (when enabled) and hourly Open-Meteo air-quality forecasts.
- **Practice windows:** rank hourly slots and non-overlapping contiguous practice windows.
- **Practice sessions:** plan owner-scoped practice sessions with exact-window evaluation, duration-aware recommendations, explainable replanning alternatives, explicit user confirmation, optimistic version checks and session/replan history.
- **City recommendations:** city-level ranking with planning status and best practice window.
- **Confidence reporting:** separate confidence level and score with data source, freshness, proximity, coverage and missing-data factors.
- **Notifications:** per-ground email subscriptions with score-change thresholds, cooldowns and SNS filter policies.
- **Authentication:** Cognito access-token verification, admin-only ground creation and owner-scoped notification preferences.
- **Safe local mode:** mock data and in-memory storage with no AWS account required.

### Data sources

| Source | Purpose | Notes |
| --- | --- | --- |
| Open-Meteo Air Quality API | Hourly forecast | 48-hour horizon, PM2.5, PM10, O3 and NO2. Modelled estimates, not measured AQI. |
| CPCB / OGD (data.gov.in) | Observed AQI | Disabled by default. Uses the Indian CPCB AQI scale (0–500). Requires an API key. |
| Mock mode | Local development and tests | Synthetic data, always marked `is_mock` / `data_mode: "mock"`. |
| SNS email | User alerts | Per-ground filter policy; recipient confirmation required. |

---

## Architecture

### System context

```mermaid
flowchart LR
    User["Cricket planners / admins"] --> Web["VAYORA web app<br/>React + Vite"]
    Web -->|HTTPS + Bearer token| API["API Gateway REST API"]
    API --> ApiLambda["API Lambda<br/>FastAPI via Mangum"]
    ApiLambda --> Tables[("DynamoDB<br/>5 tables")]
    ApiLambda -->|subscribe / unsubscribe| Alerts["SNS Alerts topic"]
    Alerts -->|confirmed email alerts| User

    Schedule["EventBridge Scheduler<br/>optional hourly"] --> IngestLambda["Ingestion Lambda"]
    IngestLambda -->|hourly forecast| OpenMeteo["Open-Meteo API"]
    IngestLambda -->|observed AQI when enabled| CPCB["CPCB / OGD API"]
    IngestLambda --> Tables
    IngestLambda -->|filtered publish| Alerts

    ApiLambda -.-> Logs["CloudWatch Logs"]
    IngestLambda -.-> Logs
    Logs -.-> Alarms["CloudWatch Alarms<br/>optional"]
    Alarms -.-> OpsTopic["Ops Alarm SNS topic<br/>separate from user alerts"]
    Budget["AWS Budget<br/>optional"] -.-> BillingEmail["Billing alert email"]
```

### AWS deployment architecture

```mermaid
flowchart TB
    subgraph Edge["Frontend hosting (optional Amplify)"]
        Amplify["VITE production build<br/>VITE_API_BASE_URL / Cognito env vars"]
    end

    subgraph AWS["AWS account / region ap-south-1 (parametrised)"]
        APIGW["API Gateway REST API<br/>stage: StageName<br/>throttle 50 rps / burst 100"]
        ApiFn["Lambda: clear-air-window-StageName-api<br/>FastAPI + Mangum"]
        IngestFn["Lambda: clear-air-window-StageName-ingest<br/>scheduled ingestion"]
        Scheduler["EventBridge Scheduler<br/>disabled by default"]
        DDB[("DynamoDB tables<br/>PAY_PER_REQUEST + SSE<br/>Retain on delete")]
        Cognito["Cognito User Pool + App Client<br/>admin group"]
        Alerts["SNS Alerts topic<br/>KMS alias/aws/sns"]
        Logs["CloudWatch Logs<br/>14-day default retention"]
        Ops["Optional ops SNS topic + alarms"]
        Budget["Optional AWS Budget"]
    end

    Amplify --> APIGW
    APIGW --> ApiFn
    Cognito --> ApiFn
    ApiFn --> DDB
    ApiFn --> Alerts
    Scheduler --> IngestFn
    IngestFn --> DDB
    IngestFn --> Alerts
    IngestFn -->|HTTPS| Providers["Open-Meteo / CPCB"]
    ApiFn --> Logs
    IngestFn --> Logs
    Logs -.-> Ops
    Budget -.->|email| Email["Billing owner"]

    subgraph Protections["Optional production protections"]
        PITR["DynamoDB PITR + deletion protection<br/>EnableDataProtection=true"]
        Alarms["17 CloudWatch alarms<br/>EnableOperationalAlarms=true"]
        BudgetCfg["Budget thresholds 50 / 80 / 100%<br/>EnableBudget=true"]
    end
```

### Backend components

| Layer | Components | Responsibility |
| --- | --- | --- |
| API entry | `backend/app/main.py`, `app/api/routes.py`, `app/handlers/recommendation_handler.py` | FastAPI app, response envelope, CORS, request limits, Mangum API Lambda handler |
| Configuration | `app/config.py`, `app/container.py` | Pydantic settings, fail-closed deployed config validation, dependency wiring |
| Domain services | `ground_service.py`, `ingestion_service.py`, `intelligence_service.py`, `ranking_engine.py`, `practice_window_engine.py`, `practice_session_service.py`, `scoring.py`, `confidence_engine.py`, `data_validator.py` | Ground registry, scoring, confidence, rankings, windows, practice session planning/replanning, validation |
| Providers | `open_meteo.py`, `cpcb_provider.py`, `mock_providers.py`, `http_client.py`, `secret_provider.py` | External forecast/observed data, retries/backoff, secret resolution |
| Persistence | `app/repositories/` | Repository interface, in-memory implementation, DynamoDB implementation |
| Notifications | `notification_service.py`, `auth.py` | SNS subscription lifecycle, alert evaluation, Cognito JWT verification |
| Infrastructure | `backend/infrastructure/template.yaml` | AWS SAM template for all runtime resources |

### Request and data flows

#### Public read request

```mermaid
sequenceDiagram
    autonumber
    participant U as Browser
    participant G as API Gateway
    participant L as API Lambda (FastAPI)
    participant D as DynamoDB

    U->>G: GET /grounds/compare?ground_ids=...
    G->>L: Proxy request
    L->>L: Validate input and resolve container
    L->>D: Query grounds / forecasts / observations
    D-->>L: Items
    L->>L: Validate, score, rank, compute confidence
    L-->>G: JSON envelope {data, meta}
    G-->>U: 200 response with CORS headers
```

#### Authenticated notification subscription

```mermaid
sequenceDiagram
    autonumber
    participant U as Browser (Cognito signed in)
    participant G as API Gateway
    participant L as API Lambda
    participant C as Cognito JWKS
    participant D as DynamoDB
    participant S as SNS Alerts topic

    U->>G: POST /notifications/subscribe<br/>Authorization: Bearer access_token
    G->>L: Proxy request
    L->>C: Fetch/cached JWKS and verify RS256 access token
    C-->>L: Public keys
    L->>L: Check token_use=access, client_id, sub, groups
    L->>D: Check ground and existing owner_sub
    L->>D: Save preference (owner_sub = token sub)
    L->>S: Subscribe email with ground_id filter policy
    S-->>L: Subscription ARN or PendingConfirmation
    L-->>U: 201 preference + lifecycle_state
    S-->>U: Confirmation email (recipient must confirm)
```

#### Ingestion and alert evaluation

```mermaid
sequenceDiagram
    autonumber
    participant E as EventBridge Scheduler
    participant I as Ingestion Lambda
    participant O as Open-Meteo
    participant P as CPCB / OGD
    participant D as DynamoDB
    participant N as Notification service
    participant S as SNS Alerts topic
    participant M as Recipient email

    E->>I: Invoke ingestion (when enabled)
    loop Each registered ground (isolated, time-budgeted)
        I->>O: Fetch hourly forecast
        O-->>I: Forecast payload
        I->>I: Validate and store forecast
        alt CPCB enabled and configured
            I->>P: Fetch observed AQI
            P-->>I: Observed payload
            I->>I: Validate and store observation
        end
        I->>D: Read preferences, compute rankings/windows
        I->>N: Evaluate material changes
        N->>D: Check baseline, threshold, cooldown, duplicate signature
        opt Material change and cooldown elapsed
            N->>S: Publish alert with ground_id message attribute
            S->>M: Deliver to confirmed filtered subscribers
        end
    end
    I-->>E: Summary (completed / completed_with_errors, isolated failures)
```

### Notification lifecycle

```mermaid
stateDiagram-v2
    [*] --> INACTIVE
    INACTIVE --> PENDING_CONFIRMATION: subscribe in AWS mode / SNS returns pending
    PENDING_CONFIRMATION --> ACTIVE: recipient confirms SNS email
    INACTIVE --> ACTIVE: subscribe when SNS registration is already active
    ACTIVE --> PENDING_CONFIRMATION: preference re-subscribed and confirmation pending
    ACTIVE --> CLEANUP_REQUIRED: unsubscribe could not be confirmed / SNS cleanup pending
    PENDING_CONFIRMATION --> CLEANUP_REQUIRED: unsubscribe or cleanup cannot be completed
    CLEANUP_REQUIRED --> INACTIVE: cleanup completes
    ACTIVE --> INACTIVE: successful unsubscribe
    INACTIVE --> [*]
```

Alert evaluation rules:

- First evaluation after subscribing stores a baseline and sends no alert.
- Later alerts require a planning-status change or an absolute score change at or above the subscription threshold.
- Alerts respect the cooldown (`NOTIFICATION_COOLDOWN_MINUTES`, default 180) and skip duplicate signatures.
- SNS filter policy on the `ground_id` message attribute limits delivery to the subscribed ground.
- The recipient must confirm the SNS email subscription before delivery starts.
- Publish failures leave saved notification state unchanged.

### Data model

```mermaid
erDiagram
    GROUNDS {
        string ground_id PK
        string record_type
        string ground_name
        string city
        number latitude
        number longitude
        string address
        string nearest_monitoring_station_id
    }
    FORECASTS {
        string ground_id PK
        string forecast_at SK
        number expires_at "TTL"
        object hourly_slots
    }
    OBSERVATIONS {
        string ground_id PK
        string observed_at SK
        object observed_record
    }
    RECOMMENDATIONS {
        string recommendation_key PK
        string computed_at SK
        number expires_at "TTL"
        object payload
    }
    NOTIFICATION_PREFERENCES {
        string ground_id PK
        string subscription_id SK
        string owner_sub
        string email
        number score_change_threshold
        string lifecycle_state
    }

    GROUNDS ||--o{ FORECASTS : "has forecasts"
    GROUNDS ||--o{ OBSERVATIONS : "has observations"
    GROUNDS ||--o{ NOTIFICATION_PREFERENCES : "has subscriptions"
```

DynamoDB details:

| Table | Partition key | Sort key | GSIs | TTL | Billing/encryption |
| --- | --- | --- | --- | --- | --- |
| Grounds | `ground_id` | — | `city-index` (`city`), `all-grounds-index` (`record_type`, `ground_id`) | — | On-demand / SSE |
| Forecasts | `ground_id` | `forecast_at` | — | `expires_at` | On-demand / SSE |
| Observations | `ground_id` | `observed_at` | — | — | On-demand / SSE |
| Recommendations (also stores practice sessions) | `recommendation_key` | `computed_at` | — | `expires_at` for cache items only | On-demand / SSE |
| NotificationPreferences | `ground_id` | `subscription_id` | — | — | On-demand / SSE |

All tables use `DeletionPolicy: Retain`, `UpdateReplacePolicy: Retain`, and SSE. No table scans are used. Optional PITR and deletion protection are controlled by `EnableDataProtection` (default `false` for development; set `true` for production or shared stages).

Practice-session items reuse the existing `recommendations` table to avoid new AWS resources (`template.yaml` is unchanged): partition key `recommendation_key = practice_session#<owner_sub>`, sort key `computed_at = <session_id>`, with **no `expires_at` attribute** so TTL does not delete durable sessions. Writes use conditional expressions (create `attribute_not_exists(computed_at)`, update version CAS) and reads are owner-scoped `GetItem`/`Query` only. See [`backend/docs/DATABASE.md`](backend/docs/DATABASE.md) for the item schema, and note the documented L-5 future scaling plan for embedded replan history and unpaginated lists.

---

## Technology stack

- **Backend:** Python 3.12, FastAPI, Mangum, Pydantic Settings, boto3, PyJWT, httpx, pytest.
- **Frontend:** React 19, TypeScript, Vite 8, React Router, Tailwind CSS, Recharts, Vitest, Testing Library, oxlint.
- **Infrastructure:** AWS SAM / CloudFormation, API Gateway REST, Lambda, DynamoDB, Cognito, SNS, EventBridge Scheduler, CloudWatch, optional AWS Budget.
- **Local development:** mock providers and in-memory repository; no AWS account required.

---

## Repository layout

```text
VAYORA/
├── README.md                        # This document
├── backend/
│   ├── app/
│   │   ├── api/                     # FastAPI routes and auth dependency
│   │   ├── handlers/                # API Lambda and ingestion Lambda handlers
│   │   ├── models/                  # Pydantic request/response models
│   │   ├── repositories/            # Memory and DynamoDB repositories
│   │   ├── services/                # Providers, scoring, windows, alerts, auth
│   │   ├── utils/                   # Time, logging, response helpers
│   │   ├── config.py                # Settings and deployed-mode fail-closed checks
│   │   ├── container.py             # Composition root
│   │   └── main.py                  # FastAPI app, CORS, middleware, errors
│   ├── infrastructure/template.yaml # AWS SAM template
│   ├── samconfig.toml               # SAM defaults (review parameters before deploy)
│   ├── scripts/                     # Ground seeding and sample generation
│   ├── tests/                       # Backend and infrastructure tests
│   ├── docs/                        # API, database, audits and deployment reports
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── api/                     # API client and typed endpoint helpers
│   │   ├── auth/                    # Cognito direct-auth client and context
│   │   ├── components/              # UI primitives and error boundary
│   │   ├── layouts/                 # App shell
│   │   ├── pages/                   # Landing, dashboard, grounds, compare, air quality, windows, practice sessions, recommendations, notifications, login
│   │   ├── routes/                  # Lazy-loaded React Router routes
│   │   ├── test/                    # Vitest/Testing Library tests
│   │   ├── types/                   # Shared API types
│   │   └── utils/                   # Formatting helpers
│   ├── .env.example                 # Public frontend environment example
│   └── package.json
└── docs/                            # Earlier phase reports
```

---

## Local development

### Prerequisites

- Python 3.11+ (tested on Python 3.12)
- Node.js 20+ (or current LTS) and npm
- Optional: AWS CLI v2 and SAM CLI for infrastructure validation/build

### Backend quick start (mock mode)

```bash
cd backend
python -m venv .venv
# Windows Git Bash:
source .venv/Scripts/activate
# macOS/Linux:
# source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
python -m uvicorn app.main:app --reload --port 8000
```

Mock mode seeds three demo grounds (`sample-ground-blr-1`, `-2`, `-3`) in memory; these are **not real venues**. Nothing is written to AWS.

Try it:

```bash
curl "http://127.0.0.1:8000/health"
curl "http://127.0.0.1:8000/grounds"
curl "http://127.0.0.1:8000/grounds/compare?ground_ids=sample-ground-blr-1,sample-ground-blr-2"
curl "http://127.0.0.1:8000/practice-windows/sample-ground-blr-1"
curl "http://127.0.0.1:8000/recommendations?city=Bengaluru"
python -m app.handlers.ingest_handler
```

Interactive API docs: `http://127.0.0.1:8000/docs` (local only; disabled by default in deployed stages).

### Frontend quick start

```bash
cd frontend
cp .env.example .env
npm install
npm run dev
```

Set `VITE_API_BASE_URL` to the backend URL. Leave `VITE_COGNITO_USER_POOL_ID` and `VITE_COGNITO_APP_CLIENT_ID` empty for local auth-disabled development: in development builds without Cognito configuration, owner-scoped API calls reach the local backend without an `Authorization` header and the backend uses its local owner fallback. Production builds always require a token and fail closed if Cognito configuration is missing; the backend remains the enforcement point and still fails closed in deployed environments. Never put secrets in `VITE_*` variables — they are public build-time values.

---

## Configuration

### Backend environment variables

Copy `backend/.env.example` to `backend/.env`. Important settings:

| Variable | Local default | Notes |
| --- | --- | --- |
| `MOCK_MODE` | `true` | `false` uses Open-Meteo, CPCB and SNS |
| `AUTO_SEED_MOCK` | `true` | Seeds demo grounds in mock mode |
| `STORAGE_BACKEND` | `memory` | `dynamodb` in AWS |
| `DEPLOYMENT_TARGET` | `local` | SAM sets `aws`; deployed environments require Cognito and explicit wildcard-free CORS |
| `APP_ENV` | `local` | SAM sets this to `StageName` |
| `ENABLE_API_DOCS` | `true` local | SAM default `false`; deployed docs disabled unless explicitly enabled |
| `CORS_ORIGINS` | local list | Comma-separated exact origins; wildcards rejected when deployed |
| `COGNITO_REGION` | `ap-south-1` | Cognito region |
| `COGNITO_USER_POOL_ID` | empty | Required in deployed environments |
| `COGNITO_APP_CLIENT_ID` | empty | Required in deployed environments |
| `CPCB_ENABLED` | `false` | Enables CPCB/OGD observed AQI |
| `CPCB_SECRET_PROVIDER` | `env` | `env`, `secretsmanager` or `ssm` |
| `CPCB_API_KEY_SECRET_NAME` | empty | Secret or parameter name when provider is not `env` |
| `SNS_TOPIC_ARN` | empty | Required for live SNS alerts |
| `INGESTION_TIME_BUDGET_SECONDS` | `100` | Stops ingestion cleanly before the 120s Lambda timeout |
| `NOTIFICATION_SCORE_CHANGE_THRESHOLD` | `10` | Default per-subscription threshold |
| `NOTIFICATION_COOLDOWN_MINUTES` | `180` | Minimum time between alerts |

Scoring and confidence weights, forecast/window limits and table names are also configurable; see `backend/.env.example` and `backend/README.md`.

### Frontend environment variables

| Variable | Required for production build | Notes |
| --- | --- | --- |
| `VITE_API_BASE_URL` | Yes | API Gateway base URL (`https://<api-id>.execute-api.<region>.amazonaws.com/<stage>`). Missing value fails clearly in production instead of calling localhost. |
| `VITE_COGNITO_REGION` | Yes | Match the Cognito User Pool region (default `ap-south-1`). |
| `VITE_COGNITO_USER_POOL_ID` | Yes | From `UserPoolId` CloudFormation output. |
| `VITE_COGNITO_APP_CLIENT_ID` | Yes | From `UserPoolClientId` CloudFormation output. |
| `VITE_COGNITO_DOMAIN` | No | Reserved for future Hosted UI use; not used by the current direct-auth flow. |

Vite embeds these values at build time. In Amplify, configure them as environment variables for the branch/build and rebuild after changing them.

---

## API reference

Base URL locally: `http://127.0.0.1:8000`. In AWS: CloudFormation output `ApiUrl`.

Every response uses:

- Success: `{"data": ..., "meta": {"request_id", "data_mode", "generated_at"}}`
- Error: `{"error": {"code", "message", "details"}, "meta": {...}}`

| Method | Path | Access | Purpose |
| --- | --- | --- | --- |
| GET | `/` | Public | Service pointer |
| GET | `/health` | Public | Status, mode and configured providers (non-secret metadata) |
| GET | `/grounds` | Public | List grounds; optional `city` query |
| POST | `/grounds` | Admin | Register a ground |
| GET | `/grounds/{ground_id}` | Public | Get one ground |
| GET | `/grounds/compare?ground_ids=id1,id2` | Public | Compare 2–10 grounds by score |
| GET | `/air-quality/{ground_id}?hours=48` | Public | Observed AQI and hourly forecast |
| GET | `/practice-windows/{ground_id}` | Public | Ranked hours and contiguous practice windows |
| GET | `/recommendations?city=Bengaluru` | Public | City ranking with best windows |
| POST | `/notifications/subscribe` | Authenticated | Save/update owned notification preference |
| DELETE | `/notifications/subscribe/{ground_id}` | Authenticated owner / admin | Unsubscribe owned preference |
| GET | `/practice-sessions/recommendations?ground_id=&duration_hours=` | Public | Duration-aware practice-window recommendations (no private session data) |
| POST | `/practice-sessions` | Owner (local fallback when auth disabled) | Create an owned practice session with evaluation and recommendations |
| GET | `/practice-sessions` | Owner | List owned practice sessions and history |
| GET | `/practice-sessions/{session_id}` | Owner | Get one owned session (`404` for unknown/other-owner ids) |
| POST | `/practice-sessions/{session_id}/replan` | Owner | Evaluate replanning alternatives without modifying the session |
| POST | `/practice-sessions/{session_id}/replan/confirm` | Owner | Confirm a replacement using `expected_version` |
| GET | `/practice-sessions/{session_id}/replan-history` | Owner | Original/current plan and immutable replan decisions |

Full request/response schemas, validation rules, alignment rules and session error codes are in [`backend/docs/API.md`](backend/docs/API.md) and `backend/docs/samples/`. Planned starts must align with the stored hourly forecast grid when forecast data exists (`400 PLANNED_START_NOT_ALIGNED`); the web UI restricts start times to `:00`/`:30` IST with inline help. Conflicting confirmations return `409 SESSION_VERSION_CONFLICT` and the UI clears the stale replan panel and refreshes sessions so the user re-evaluates fresh data.

### Scoring summary

- Comparison weights (product design, not health standards): observed 0.40, forecast 0.30, freshness 0.15, station proximity 0.15.
- Forecast-only grounds drop observed and station components and re-normalize over forecast/freshness.
- Confidence is reported separately from suitability; source reliability, freshness, proximity, coverage and missing data are combined into a confidence score and level.
- Practice windows use stored hourly forecasts only; observed AQI is a current snapshot.
- Missing, stale or invalid observed data is not used for scoring.

---

## Authentication and security

```mermaid
sequenceDiagram
    autonumber
    participant U as User
    participant SPA as React app
    participant COG as Cognito User Pool
    participant API as API Gateway + Lambda

    U->>SPA: Enter email and password
    SPA->>COG: InitiateAuth USER_PASSWORD_AUTH
    COG-->>SPA: Access, ID and refresh tokens (kept in memory only)
    SPA->>API: API request with Authorization: Bearer access_token
    API->>API: Verify RS256 signature via JWKS, issuer, exp, token_use=access, client_id, sub, groups
    API-->>SPA: Authorized response or 401/403
    SPA->>SPA: Expiry tracked in memory; protected calls fail locally if token is missing/expired
```

Security controls:

- **Access-token-only API auth:** ID tokens are rejected; `token_use`, `client_id`, issuer, expiry, `kid`, RS256 algorithm and claim types are validated.
- **Fail-closed deployed config:** `DEPLOYMENT_TARGET=aws` requires Cognito and explicit wildcard-free CORS origins.
- **Admin authorization:** admin status comes only from the verified `cognito:groups` claim; `POST /grounds` requires the `admin` group.
- **Ownership:** notification preferences and practice sessions store `owner_sub` from the verified Cognito `sub`; responses do not expose `owner_sub`. Session reads/writes are owner-partition scoped (cross-owner ids return `404`) and create/confirm request bodies reject `owner_sub` injection. Legacy ownerless notification records fail closed for self-service updates/unsubscribes.
- **Practice-session concurrency:** replan confirmation requires `expected_version`; stale/duplicate confirmations return `409 SESSION_VERSION_CONFLICT` and cannot mutate twice. Evaluation never mutates the stored session and always requires explicit confirmation.
- **Local auth-disabled frontend behavior:** owner-scoped frontend API helpers omit the token requirement only when Cognito is unconfigured in a development build. Auth-configured and production builds require a token client-side, while the backend enforces authentication/fail-closed behavior in deployed environments.
- **Least privilege:** API Lambda cannot publish SNS; ingestion Lambda publishes only to `AlertsTopic`; DynamoDB actions and tables/indexes are scoped; CPCB secret/KMS/SSM permissions are conditional on `CpcbEnabled`.
- **Browser security:** tokens are memory-only (not localStorage/sessionStorage); frontend `VITE_*` values are public identifiers, never secrets; CORS allows only exact origins, limited methods and headers (including `Authorization` for Bearer auth), with credentials disabled.
- **Recipient confirmation:** notification recipient email is confirmed through SNS before delivery. See the Phase 5.3 report for the recipient-verification recommendation.

---

## Observability and operations

- **Logs:** structured JSON logs; API and ingestion Lambda log groups created with configurable retention (`LogRetentionDays`, default 14 days).
- **Alarms (optional, `EnableOperationalAlarms=true`):** 17 stage-aware CloudWatch alarms covering API Gateway 5xx and elevated 4xx, Lambda errors/throttles/duration for API and ingestion, DynamoDB throttling for all five tables, SNS delivery failures, and custom log-metric alarms for ingestion request failures, forecast ingestion failures and notification publish failures.
- **Alarm notifications:** dedicated `OpsAlarmTopic` separate from the user `AlertsTopic`; optional `AlarmNotificationEmail` requires SNS email confirmation. Alarms use `TreatMissingData: notBreaching` and do not reuse the user notification topic.
- **Custom log metrics:** `Vayora/Operations` namespace metrics are derived from existing structured log events (`ingestion_request_failed`, `forecast_ingestion_failed`, `notification_publish_failed`) via CloudWatch Logs metric filters.
- **Budget (optional, `EnableBudget=true`):** configurable monthly USD limit and 50/80/100% thresholds; optional `BudgetAlertEmail`. AWS Budgets alerts can be delayed and are not hard spending caps.

---

## Testing and validation

Latest verified local results (Phase 6.2 remediation, 2026-12-17):

| Check | Result |
| --- | --- |
| `python -m pytest -q tests/test_practice_sessions.py tests/test_practice_sessions_dynamodb.py` (from `backend/`) | **23 passed**, 1 pre-existing Starlette/httpx deprecation warning |
| `python -m pytest -q --ignore=tests/test_dynamodb_history_filter_pagination.py` (from `backend/`) | **358 passed**, 1 pre-existing deprecation warning |
| `npm run test:run` (frontend) | **76 passed (12 files)** |
| `npm run lint` (frontend) | Passed (oxlint, no errors) |
| `npm run build` (frontend) | Passed (`tsc -b && vite build`, 2862 modules transformed) |

The pre-existing untracked `backend/tests/test_dynamodb_history_filter_pagination.py` still has an `IndentationError` collection failure (not modified by Phase 6.2); full backend verification uses `--ignore` for that file. No live AWS resources were created or modified during these checks. Local build and test success does not substitute for live AWS verification; earlier SAM validation/build results remain historical and were not re-run for this remediation.

---

## Deployment status

VAYORA is prepared for a **controlled development deployment** subject to the prerequisites and approvals in [`backend/docs/PHASE_5_3_PRODUCTION_READINESS_REPORT.md`](backend/docs/PHASE_5_3_PRODUCTION_READINESS_REPORT.md).

Safe defaults in `backend/infrastructure/template.yaml`:

- `IngestionScheduleEnabled=false`
- `CpcbEnabled=false`
- `EnableApiDocs=false`
- `CorsOrigins=""` (must be supplied explicitly at deploy time; no wildcard or localhost in production)
- `EnableDataProtection=false` (set `true` for production/shared stages to enable DynamoDB PITR and deletion protection)
- `EnableOperationalAlarms=false` (set `true` to create alarms and the dedicated ops topic; recommended for dev monitoring once you confirm alerts)
- `EnableBudget=false` (set `true` to create the optional budget with configurable thresholds)

Deployment and rollback steps are in the Phase 5.3 report. Do not deploy without an approved AWS account/profile, explicit CORS origin, reviewed change set and explicit approval. No production readiness is claimed without live AWS verification.

---

## Documentation

| Document | Description |
| --- | --- |
| [`backend/docs/API.md`](backend/docs/API.md) | Endpoint reference, schemas, auth/local-mode behavior, session rules and error codes |
| [`backend/docs/DATABASE.md`](backend/docs/DATABASE.md) | DynamoDB tables, keys, indexes, TTL, practice-session table reuse and access patterns |
| [`backend/docs/PHASE_6_2_IMPLEMENTATION_REPORT.md`](backend/docs/PHASE_6_2_IMPLEMENTATION_REPORT.md) | Phase 6.2 practice-session implementation report (including remediation addendum and L-5 follow-up) |
| [`backend/docs/PHASE_6_2_CODE_REVIEW.md`](backend/docs/PHASE_6_2_CODE_REVIEW.md) | Independent Phase 6.2 review findings (M-1/M-2, L-1–L-5) |
| [`backend/docs/PHASE_6_2_REMEDIATION_REPORT.md`](backend/docs/PHASE_6_2_REMEDIATION_REPORT.md) | Phase 6.2 remediation report with root causes, tests, exact results, security and readiness |
| [`backend/docs/PHASE_5_3_PRODUCTION_READINESS_REPORT.md`](backend/docs/PHASE_5_3_PRODUCTION_READINESS_REPORT.md) | Phase 5.3 production-readiness audit, infrastructure changes, deployment/rollback runbook and test results |
| [`backend/docs/PHASE_5_2_SECURITY_AUTHENTICATION_AUDIT.md`](backend/docs/PHASE_5_2_SECURITY_AUTHENTICATION_AUDIT.md) | Phase 5.2 security and authentication audit |
| [`backend/docs/PHASE_5_1_4_SNS_LIFECYCLE_REPORT.md`](backend/docs/PHASE_5_1_4_SNS_LIFECYCLE_REPORT.md) | Phase 5.1.4 SNS lifecycle report |
| [`backend/docs/AWS_DEPLOYMENT_GUIDE.md`](backend/docs/AWS_DEPLOYMENT_GUIDE.md) | AWS deployment guide (see Phase 5.3 report for the latest runbook and parameters) |
| [`backend/docs/PHASE_9_DEPLOYMENT_READINESS.md`](backend/docs/PHASE_9_DEPLOYMENT_READINESS.md) | Earlier deployment readiness review |
| [`backend/README.md`](backend/README.md) | Backend architecture, scoring and configuration detail |
| `docs/` | Earlier dashboard, API integration and code review reports |

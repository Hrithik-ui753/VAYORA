# Clear Air Window — backend and intelligence engine

Clear Air Window is an environmental intelligence backend for cricket practice
planning. It registers cricket grounds, compares their air-quality conditions,
ranks hourly practice windows, reports data confidence and sends alerts when
conditions change materially.

Data sources:

- **Forecast:** Open-Meteo Air Quality API, 48 hourly hours, Asia/Kolkata local
  time, pollutants PM2.5, PM10, O3, NO2. Values are **modelled forecasts**, never
  labelled as measured AQI.
- **Observed:** CPCB/OGD real-time AQI (data.gov.in resource
  `3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69`) when enabled with an API key. Values use
  the **Indian CPCB AQI scale** (0–500) and are never mixed with US AQI or with
  forecast concentrations.
- **Mock mode:** synthetic forecast and observed data for local work. Mock data
  is always marked (`is_mock`, `data_mode: "mock"`) and never presented as live.

The Ground Intelligence Score is a comparative planning indicator. It is not a
medical safety rating, and the relative scoring anchors are not official health
thresholds.

## Project layout

```
clear-air-window-backend/
├── app/
│   ├── main.py                 FastAPI app, middleware, error handlers
│   ├── config.py               Pydantic settings (env vars and .env)
│   ├── container.py            Composition root (providers, repository, services)
│   ├── sample_data.py          Three demo grounds for mock mode
│   ├── api/routes.py           All REST endpoints
│   ├── handlers/
│   │   ├── recommendation_handler.py   API Lambda (Mangum adapter)
│   │   └── ingest_handler.py           Ingestion Lambda / local runner
│   ├── models/                 Ground, air quality and recommendation models
│   ├── services/               Providers, validation, scoring, confidence,
│   │                           ranking, practice windows, ingestion, alerts
│   ├── repositories/           Repository interface, in-memory and DynamoDB
│   └── utils/                  Time, logging and response helpers
├── infrastructure/template.yaml   AWS SAM template
├── samconfig.toml              SAM build/deploy defaults
├── scripts/
│   ├── grounds.seed.json       Demo ground seed file (edit before live use)
│   ├── seed_grounds.py         Seed grounds; optional ingestion
│   └── generate_samples.py     Regenerates docs/samples from mock mode
├── docs/
│   ├── API.md                  Endpoint reference
│   ├── DATABASE.md             DynamoDB tables, keys, GSIs, TTL, access patterns
│   └── samples/                Sample requests and responses (mock mode)
├── tests/                      Pytest suite (providers, engines, API, AWS mocks)
├── .env.example                Environment template
└── requirements.txt
```

## Architecture

```
EventBridge Scheduler (hourly)
        │
        ▼
IngestFunction ──► Open-Meteo forecast provider ──► DataValidator ──► DynamoDB forecasts
        │      └──► CPCB/OGD observed provider ────► DataValidator ──► DynamoDB observations
        │
        ├──► RankingEngine + PracticeWindowEngine ──► NotificationService ──► SNS alerts
        │                                           └──► DynamoDB recommendations (TTL cache)
        ▼
API Gateway (REST) ──► ApiFunction ──► FastAPI (Mangum) ──► Read models + GroundService
```

- The **API Lambda** reads forecasts/observations and writes grounds,
  subscriptions and cached recommendations. It can create per-ground SNS email
  subscriptions with filter policies, but it cannot publish alerts.
- The **ingestion Lambda** owns providers, validation, repository writes and SNS
  publish. Each ground is isolated: a provider error for one ground does not stop
  the others. A runtime budget (`INGESTION_TIME_BUDGET_SECONDS`, default 100)
  stops the run before the 120-second Lambda timeout and reports the remaining
  grounds as `skipped_deadline`.
- **DynamoDB** is partitioned per ground for forecasts and observations, with
  TTL on forecasts and recommendations. No table scans are used; see
  [docs/DATABASE.md](docs/DATABASE.md).

## Quick start (mock mode, no AWS account needed)

Requires Python 3.11+ (developed and tested on Python 3.12).

```bash
cd clear-air-window-backend
python -m venv .venv
# Windows Git Bash: source .venv/Scripts/activate
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
python -m uvicorn app.main:app --reload --port 8000
```

Open `http://127.0.0.1:8000/docs` for the interactive docs.

In mock mode the in-memory repository starts empty and is seeded automatically
with three demo grounds (`sample-ground-blr-1`, `-2`, `-3`) that are **not real
venues**, synthetic forecast slots and synthetic observed readings. Nothing is
written to disk or to AWS.

Try it:

```bash
curl "http://127.0.0.1:8000/health"
curl "http://127.0.0.1:8000/grounds"
curl "http://127.0.0.1:8000/grounds/compare?ground_ids=sample-ground-blr-1,sample-ground-blr-2"
curl "http://127.0.0.1:8000/practice-windows/sample-ground-blr-1"
curl "http://127.0.0.1:8000/recommendations?city=Bengaluru"
```

Run ingestion locally in mock mode (new in-memory data is created, then the
summary is printed):

```bash
python -m app.handlers.ingest_handler
```

## API summary

Base path `/`. Every response uses the envelope `{"data": ..., "meta": {...}}`,
or `{"error": {...}, "meta": {...}}` on failure. See [docs/API.md](docs/API.md)
and `docs/samples/`.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | Status, data mode, configured providers |
| GET | `/grounds` | List grounds (`?city=`) |
| POST | `/grounds` | Register a ground |
| GET | `/grounds/{ground_id}` | Get one ground |
| GET | `/grounds/compare?ground_ids=id1,id2` | Compare grounds by score |
| GET | `/air-quality/{ground_id}?hours=48` | Observed AQI and hourly forecast |
| GET | `/practice-windows/{ground_id}` | Ranked hours and best windows |
| GET | `/recommendations?city=Bengaluru` | City ranking with best windows |
| POST | `/notifications/subscribe` | Save alert preferences for a ground |

## How the intelligence works

**Validation.** Each forecast slot and observed record gets a status: `valid`,
`partially_valid`, `invalid` or `stale`. Missing readings stay `null` and are
never replaced with zero. Unknown or bad payloads raise provider errors instead
of partial junk.

**Comparison weights** (`WEIGHT_*`, product design, not health standards):

| Component | Weight |
| --- | --- |
| Observed CPCB AQI | 0.40 |
| Forecast | 0.30 |
| Freshness | 0.15 |
| Station proximity | 0.15 |

- When observed AQI is unavailable (or stale), observed and station proximity
  drop out and the rest re-normalize (forecast 0.6667, freshness 0.3333). The
  ground is marked `forecast_only=true`.
- When forecast is missing but a current observed reading exists, the forecast
  weight drops out and the ground can still rank.
- No usable data → unranked (`score=null`, `confidence_level="unknown"`).
- Pollutant sub-scores use relative ceilings in `app/services/scoring.py`:
  PM2.5 120, PM10 250, O3 200, NO2 100 µg/m³; a value at 0 scores 100 and at the
  ceiling scores 0. Observed CPCB AQI is mapped from the 0–500 scale.
- Each score carries an `explanation`, `component_scores`, `weights_used` and
  `limitations`.

**Confidence** is separate from suitability. It combines source reliability
(observed 95, forecast 55, mock 25), freshness, station proximity, forecast
coverage and missing-data penalty. Weights: source 0.20, freshness 0.25,
proximity 0.15, coverage 0.25, missing data 0.15. Levels: `high` ≥ 88,
`medium` ≥ 65, `low` ≥ 40, else `very_low`, or `unknown`.

**Practice windows** rank usable forecast hours in the next 24 hours (default)
and score contiguous 3-hour windows. API options: `hours` 6–48, `window_hours`
1–6, `limit` 1–10. The horizon aligns to the minute offset of the stored slots,
so Open-Meteo's Asia/Kolkata hour stamps (`:30` UTC) work as well as UTC-hour
synthetic slots. Returned windows do not overlap; they are alternative practice
slots. Observed AQI is a current snapshot, so windows use forecast hours only.

**Alerts.** `POST /notifications/subscribe` stores preferences for a ground and
email. The first ingestion evaluation records a baseline and sends nothing.
Later runs alert on a planning-status change or an absolute score change of at
least the subscription threshold, after the cooldown (`NOTIFICATION_COOLDOWN_MINUTES`,
default 180), and skip duplicate signatures. Publish failures leave the saved
state unchanged. In mock mode alerts are logged, never sent.

Delivery subscriptions are created per (email, ground) with an SNS filter policy
on the `ground_id` message attribute, so subscribers only receive alerts for
the ground they subscribed to. SNS sends a confirmation email; delivery starts
after confirmation. A failed delivery setup never blocks saving the preference.

## Configuration

Copy `.env.example` to `.env`. The important settings:

| Variable | Default | Notes |
| --- | --- | --- |
| `MOCK_MODE` | `true` | `false` uses Open-Meteo, CPCB/OGD and SNS |
| `AUTO_SEED_MOCK` | `true` | Seeds demo grounds and mock data when the registry is empty |
| `STORAGE_BACKEND` | `memory` | `dynamodb` for AWS |
| `AWS_REGION` | `ap-south-1` | Used for DynamoDB and SNS clients |
| `SNS_TOPIC_ARN` | empty | Required for real SNS alerts |
| `CPCB_ENABLED` | `false` | Enable the observed CPCB/OGD provider |
| `CPCB_API_KEY` | empty | Your data.gov.in key. Never commit it |
| `CPCB_SECRET_PROVIDER` | `env` | `env`, `secretsmanager` or `ssm` |
| `CPCB_API_KEY_SECRET_NAME` | empty | Secret/parameter name when provider is not `env` |
| `DEPLOYMENT_TARGET` | `local` | Set to `aws` by the SAM template. Deployed environments require Cognito auth and explicit CORS origins |
| `COGNITO_REGION` / `COGNITO_USER_POOL_ID` / `COGNITO_APP_CLIENT_ID` | region `ap-south-1`; pool/client empty locally | Cognito access-token verification. Pool ID and App Client ID must be set together; required for deployed stages |
| `ENABLE_API_DOCS` | `true` (local) | Enable Swagger/OpenAPI docs. Disabled by default in deployed stages |
| `CORS_ORIGINS` | local list | Comma-separated exact origins; wildcard origins are rejected in deployed environments |
| `CPCB_RESOURCE_ID` | `3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69` | Official OGD CPCB resource |
| `FORECAST_HOURS` | `48` | 6–48 |
| `FORECAST_TTL_HOURS` | `168` | DynamoDB TTL for forecast items |
| `FORECAST_STALE_AFTER_MINUTES` / `OBSERVED_STALE_AFTER_MINUTES` | `360` | Staleness limits |
| `NOTIFICATION_SCORE_CHANGE_THRESHOLD` | `10` | Default per-subscription threshold |
| `NOTIFICATION_COOLDOWN_MINUTES` | `180` | Minimum time between alerts |
| `INGESTION_TIME_BUDGET_SECONDS` | `100` | Ingestion stops cleanly before the Lambda timeout |

Table names, weights, confidence weights, practice-window defaults and HTTP
retry settings are also configurable; see `.env.example` and `app/config.py`.

Secrets: `CPCB_API_KEY` is read from the environment by default (in AWS it comes
from the `CpcbApiKey` `NoEcho` CloudFormation parameter). `SecretStr` is used so
it is not printed in settings representations. Never commit a real key. For
stricter requirements, set `CPCB_SECRET_PROVIDER=secretsmanager` or `ssm` and
`CPCB_API_KEY_SECRET_NAME=<name>`; the key is resolved at runtime with
least-privilege IAM, cached for the Lambda container, and never logged. Local
development keeps `CPCB_SECRET_PROVIDER=env`.

For the observed provider, set a ground's `nearest_monitoring_station_id` to the
exact station name published in CPCB/OGD records, or leave it `null` to match
observed records by the ground's city.

## Tests

```bash
python -m pytest -q
```

The suite uses mock providers, in-memory storage and `moto` for DynamoDB. No
live AWS credentials or network calls are needed. It covers:

- `test_data_validator.py`: forecast payload parsing, statuses, staleness, observed validation
- `test_open_meteo.py`: Open-Meteo adapter, timeouts, retries, bad payloads
- `test_cpcb_provider.py`: OGD adapter, station/city matching, sub-index derivation, errors
- `test_ranking_engine.py`: weights, re-normalization, forecast-only, explanation
- `test_confidence.py`: confidence factors, levels, separation from score
- `test_practice_window_engine.py`: hourly ranking, windows, explanations, bounds
- `test_api.py`: all endpoints, envelopes, validation errors, mock flags
- `test_ingestion.py`: per-ground isolation, duplicates, failure handling
- `test_notifications.py`: baseline, thresholds, cooldown, duplicates, SNS failure
- `test_dynamodb_repository.py`: repository operations against `moto` tables
- `test_infrastructure.py`: SAM template resources, keys, TTLs, IAM scope, no secrets

## Deployment (AWS SAM)

`infrastructure/template.yaml` creates:

- 5 DynamoDB tables (forecasts and recommendations have TTL) and the two grounds GSIs
- `ApiFunction` (FastAPI via Mangum) behind a REST API stage `ClearAirApi`
- `IngestFunction` (scheduled ingestion and alerts), with SNS publish permission
- Only the DynamoDB permissions each function needs; the API function has no SNS access
- SNS topic `clear-air-window-<stage>-alerts` (encrypted with the AWS managed
  `alias/aws/sns` key) with an optional email subscription
- EventBridge Scheduler `HourlyIngestionSchedule` (`rate(1 hour)` by default) and its invoke role
- Stack outputs for the API URL, function names, topic ARN, schedule name and table names

Prerequisites: AWS CLI configured, AWS SAM CLI installed, Python 3.12.

```bash
cd clear-air-window-backend
sam validate --lint
sam build
sam deploy --guided
```

`samconfig.toml` already sets the stack name (`clear-air-window-backend`),
template path (`infrastructure/template.yaml`), region (`ap-south-1`),
`CAPABILITY_IAM`, `resolve_s3 = true`, `use_container = false` and
`StageName=dev CpcbEnabled=false`. With a saved config, `sam deploy` uses those
values.

Deployment steps after `sam deploy`:

1. Read the outputs:

   ```bash
   aws cloudformation describe-stacks \
     --stack-name clear-air-window-backend \
     --query "Stacks[0].Outputs" --output table
   ```

   `ApiUrl` is the base URL. The API is live at `<ApiUrl>/health`.

2. Seed grounds. The deploy does **not** seed demo grounds (`AUTO_SEED_MOCK=false`).
   Either `POST /grounds`, or run the seed script from your machine with the
   deployed table names and AWS credentials (exported variables override `.env`):

   ```bash
   export MOCK_MODE=false
   export STORAGE_BACKEND=dynamodb
   export AWS_REGION=ap-south-1
   export GROUNDS_TABLE=clear-air-window-dev-grounds
   export OBSERVATIONS_TABLE=clear-air-window-dev-observations
   export FORECASTS_TABLE=clear-air-window-dev-forecasts
   export RECOMMENDATIONS_TABLE=clear-air-window-dev-recommendations
   export NOTIFICATIONS_TABLE=clear-air-window-dev-notification-preferences
   python scripts/seed_grounds.py --stack-name clear-air-window-backend --ingest
   ```

   Edit `scripts/grounds.seed.json` first: it contains demo grounds only. The
   `--ingest` flag fetches and stores the first forecast and observed readings.

3. Invoke ingestion manually at any time:

   ```bash
   aws lambda invoke --function-name clear-air-window-dev-ingest \
     --payload '{}' ingest-output.json
   ```

4. Enable observed CPCB AQI and an email subscription by redeploying with
   overrides (override values replace the defaults in `samconfig.toml`):

   ```bash
   sam deploy --parameter-overrides \
     StageName=dev CpcbEnabled=true CpcbApiKey=<your-data.gov.in-key> \
     NotificationEmail=you@example.com
   ```

   Confirm the SNS email subscription from your inbox. `CPCB_API_KEY` is a
   `NoEcho` parameter and is never stored in this repository. Without a key or
   with `CpcbEnabled=false`, ingestion runs forecast-only and marks grounds
   `forecast_only=true`.

5. To change the schedule, pass
   `IngestionScheduleExpression="rate(30 minutes)"` (or any EventBridge
   Scheduler expression) in the parameter overrides.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| `GET /health` shows `data_mode: "mock"` | `MOCK_MODE=true` in `.env` or the shell. Mock data is never live data. |
| Practice windows return `available=false` though ingestion stored a forecast | Check timezone/time stamps in the stored slots and that `now` is inside the forecast range. The engine aligns to the slot minute offset. |
| `observed` section is `unavailable` in live mode | Set `CPCB_ENABLED=true` and `CPCB_API_KEY`. Check `/health` `observed_provider_configured`. |
| Observed records exist but no station matches | Set `nearest_monitoring_station_id` to the exact CPCB station name, or leave it `null` to filter by city. The OGD city spelling/case must match. |
| All grounds are `forecast_only` | Observed data is missing, stale (`OBSERVED_STALE_AFTER_MINUTES`), or invalid. This is expected fallback behaviour. |
| No alerts are sent | Confirm the SNS email subscription is confirmed, `SNS_TOPIC_ARN` is set, the subscription has a recorded baseline, the change passed the threshold/cooldown, and CloudWatch logs show `notification_published`. |
| Ingestion run reports `skipped_deadline` | `INGESTION_TIME_BUDGET_SECONDS` was reached. Raise the Lambda timeout/memory or schedule more often. |
| Ingestion failed for one ground | Read the JSON log event `forecast_ingestion_failed` / `observed_ingestion_failed`; other grounds keep running. |
| API returns HTTP 500 `INTERNAL_ERROR` | Read CloudWatch logs for `unhandled_api_error` with the `request_id` from the response. Internal details are not returned to clients. |

## Limitations and untested items

- **AWS deployment was not executed.** The SAM CLI was not available in the
  development environment, and no AWS credentials were used. The template is
  checked by static tests in `tests/test_infrastructure.py`; run
  `sam validate --lint`, `sam build` and `sam deploy` to verify it in your account.
- **Live CPCB with your key was not tested.** The OGD resource URL, parameters
  and response fields were checked during development against the public API
  with a sample key, and the adapter is covered by mock tests. A live run needs
  your own data.gov.in key.
- **Live ingestion inside Lambda was not tested.** Open-Meteo was called directly
  during development to confirm its response shape; the deployed Lambda's network
  access and responses are unverified.
- **SNS delivery uses per-ground filter policies.** Runtime subscriptions are
  created per (email, ground) with an SNS filter policy on `ground_id`. The
  operator email from `NotificationEmail` still creates topic-level and filtered
  subscriptions. SNS requires email confirmation before delivery starts.
- **Notification state updates use optimistic locking.** Conditional writes
  prevent duplicate alerts and lost preference edits under concurrent updates;
  a lost update returns a conflict instead of overwriting data.
- **CPCB city matching depends on the provider's city spelling/case.** The
  adapter sends the normalized ground city as `filters[city]` and does not
  guess alternate spellings. Prefer `nearest_monitoring_station_id` for exact
  matching.
- **CPCB secrets can use Secrets Manager or SSM.** The default `env`
  provider keeps the key in a `NoEcho` parameter; choose `secretsmanager` or
  `ssm` and grant the Lambda role least-privilege access for higher assurance.
- **Observed AQI is a snapshot.** It reflects the latest stored station reading
  for scoring; only forecast hours drive practice windows.
- **Scoring anchors are product design choices**, not health standards. The
  API and UI must keep the disclaimers.
- FastAPI docs and CORS are controlled by stage. Deployed stages set
  `DEPLOYMENT_TARGET=aws`, require Cognito configuration, reject wildcard CORS
  origins, and default to `EnableApiDocs=false`. Set `CorsOrigins` to the exact
  frontend origin and deploy the `UserPool`, `UserPoolClient` and `admin`
  `UserPoolGroup` resources created by the template.

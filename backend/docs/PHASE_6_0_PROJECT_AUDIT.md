# Phase 6.0 — Complete Project Audit Report

**Project:** VAYORA (internally "Clear Air Window")  
**Date:** 2026-12-17  
**Repository:** https://github.com/Hrithik-ui753/VAYORA  
**Scope:** Read-only full project audit across architecture, environmental intelligence, AI/ML, cricket intelligence, frontend UX, security, testing, technical debt, risks and a Phase 6.1–6.5 plan.

> **Audit rule confirmation:** No source, dependency, configuration, infrastructure or AWS resource was modified, deleted, renamed or deployed. No live AWS API call was made. No credentials were requested. Phase 5.3 work was preserved. Only this new report file was added. Local checks were run as read-only validation. The PASS/FAIL results below describe local evidence only and do not claim live AWS verification.

---

## 1. Executive summary

VAYORA is a working, well-tested **environmental decision-support web application** for cricket practice planning. It combines a FastAPI backend, an in-memory/DynamoDB repository layer, Open-Meteo forecast ingestion, optional CPCB/OGD observed AQI ingestion, deterministic scoring and practice-window engines, SNS email notifications, Cognito authentication, a React/Vite frontend, and an optional AWS SAM deployment.

**Overall maturity:** a strong **foundation / MVP** with good local validation, clear disclaimers, safe fail-closed defaults and solid notification lifecycle handling. It is **not yet an AI/ML platform** and **not yet an academy or multi-user product**. The "AI" in the current system is deterministic, explainable rule-based scoring — not machine learning. Several audit areas (historical analytics, backtesting, replanning, academy workflows, admin UI, live AWS verification) are missing or unverified.

### Existing functionality confirmed by code and tests

- Ground registry with validation and city normalization (`backend/app/models/ground.py`, `backend/app/services/ground_service.py`).
- Ground comparison and Ground Intelligence Score via configurable weights and re-normalization (`backend/app/services/ranking_engine.py`, `scoring.py`).
- Hourly forecast validation and storage for PM2.5, PM10, O3 and NO2 (`open_meteo.py`, `data_validator.py`).
- Optional CPCB/OGD observed AQI on the Indian CPCB scale, with sub-index maximum derivation and no missing-as-zero (`cpcb_provider.py`, `air_quality.py`).
- Practice window ranking with non-overlapping alternatives and confidence (`practice_window_engine.py`).
- City recommendations with best window (`intelligence_service.py`).
- Confidence engine separate from suitability (`confidence_engine.py`).
- Notification baseline, threshold, cooldown, duplicate suppression and optimistic locking (`notification_service.py`).
- Cognito access-token verification, admin group check and `owner_sub` ownership (`services/auth.py`, `api/auth.py`, `routes.py`).
- SAM template with safe defaults, conditional protections/alarms/budget (`infrastructure/template.yaml`).
- React frontend for dashboard, grounds, details, compare, air quality, practice windows, recommendations, notifications and login (`frontend/src/pages/`).
- Local test suites pass: 317 backend tests, 55 frontend tests; compile, lint, build, SAM validate and SAM build pass.

### Main gaps

1. **No machine learning:** no learned model, no feature pipeline beyond fixed rules, no training, no model versioning, no evaluation/backtesting, no historical accuracy measurement.
2. **Limited environmental history:** observations and forecasts are stored, but only latest observed and current forecast are exposed; no historical trends, station metadata history, or forecast-vs-observed evaluation.
3. **Cricket intelligence is partial:** comparison, windows and alerts exist; Smart Session Replanner, academy alert network, session planning, and academy/user workflows are missing.
4. **Frontend has no admin/management UI:** ground creation exists in API and helper only; no sign-out control in navigation; no historical views/charts for observed trends.
5. **Live AWS behavior is unverified:** Cognito claims/authorizer, API Gateway CORS, DynamoDB, SNS confirmation, alarms and budget were not tested live.
6. **Security residual risks:** recipient email ownership relies on SNS confirmation (no `AdminGetUser` lookup), catch-all API route is public at gateway, no WAF/per-user rate limiting, no automatic token refresh, public `/health` metadata.
7. **Environmental edge cases:** CPCB city/station string matching is strict; CPCB data only supplies pollutant sub-indices from `avg_value`; ranking horizon vs window offset handling differs slightly (`floor_hour` UTC vs `:30` slot alignment); no PM2.5/PM10 concentration conversion; no data quality scoring beyond boolean statuses/warnings.

### Audit classification summary

| Area | Implemented | Partial | Missing | Unverified |
| --- | --- | --- | --- | --- |
| Repository structure | Backend/Frontend/SAM | Admin UI | CI, IaC for Amplify | Remote GitHub sync |
| Environmental intelligence | Open-Meteo, CPCB, validation | History storage, freshness flags | Historical analytics, station registry, trend API | Live providers |
| AI/ML | Deterministic scoring/confidence | Explainability text | ML, training, backtesting, evaluation | — |
| Cricket intelligence | Comparison, windows, alternatives, alerts | Ground-specific attributes | Session replanner, academy network, workflows | — |
| Frontend UX | 8 core pages, responsive shell | Accessibility/details | Admin UI, sign-out UI, history, pagination | Live browser/Amplify |
| Security | JWT, RBAC, ownership, IAM, SSE, conditional protections | SNS confirmation model | WAF, per-user limits, strict recipient lookup | Live AWS/Cognito |
| Testing | 317 backend + 55 frontend, SAM checks | Static infrastructure tests | Live smoke/E2E, ML evaluation | Live AWS |

---

## 2. Existing architecture

### 2.1 Repository structure

| Location | Contents | Notes |
| --- | --- | --- |
| `backend/app/main.py` | FastAPI app, CORS, request-size/request-id middleware, error envelopes | Mangum handler in `handlers/recommendation_handler.py` |
| `backend/app/api/routes.py` | 9 REST endpoints under `/` | Public reads; auth on subscribe/unsubscribe; admin on ground creation |
| `backend/app/api/auth.py`, `services/auth.py` | Bearer token extraction, RS256/JWKS verification | Access tokens only; strict claim validation |
| `backend/app/config.py` | Pydantic `Settings`, fail-closed deployed validation | Local-safe defaults |
| `backend/app/container.py` | Composition root for providers, repository, services | Mock mode vs live mode |
| `backend/app/models/` | `ground.py`, `air_quality.py`, `recommendation.py` | Pydantic models, validation, provenance fields |
| `backend/app/services/` | Providers, validator, scoring, confidence, ranking, windows, ingestion, notifications, secrets | Core business logic |
| `backend/app/repositories/` | `base.py`, `memory_repository.py`, `dynamodb_repository.py` | GetItem/Query only, no table scans in DynamoDB |
| `backend/app/handlers/` | API Lambda and ingestion Lambda handlers | Scheduled/manual ingestion |
| `backend/app/utils/` | Time helpers, JSON logging, response envelopes | UTC-aware datetimes |
| `backend/infrastructure/template.yaml` | SAM template: 5 tables, 2 Lambdas, API, Cognito, SNS, scheduler, logs, optional alarms/budget | Phase 5.3 changes preserved |
| `backend/tests/` | 15 test modules | 288 test functions; 317 collected |
| `frontend/src/pages/` | 10 page components | Lazy-loaded routes |
| `frontend/src/api/` | Typed client and endpoint helpers | Bearer token injection, timeout, error mapping |
| `frontend/src/auth/` | Cognito direct auth, in-memory tokens, auth context | Tokens memory-only |
| `frontend/src/test/` | 10 test files (55 tests) | Vitest + Testing Library |
| `backend/docs/` | Prior phase reports, API, DB, IAM, deployment docs | Phase 5.3 report supersedes older deployment notes |

### 2.2 API endpoints

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/` | Public | Service pointer |
| GET | `/health` | Public | Runtime mode, provider status, disclaimer |
| GET | `/grounds` | Public | List grounds, optional `city` |
| POST | `/grounds` | Admin (Cognito) | Register a ground |
| GET | `/grounds/compare` | Public | Compare 2–10 grounds by score |
| GET | `/grounds/{ground_id}` | Public | Get one ground |
| GET | `/air-quality/{ground_id}` | Public | Observed AQI section + hourly forecast (1–48 h) |
| GET | `/practice-windows/{ground_id}` | Public | Hourly ranking + non-overlapping windows |
| GET | `/recommendations` | Public | City-level ranking + best window |
| POST | `/notifications/subscribe` | Auth user / admin override | Save/update preference, register SNS delivery |
| DELETE | `/notifications/subscribe/{ground_id}` | Owner / admin | Unsubscribe preference and SNS delivery |

All responses use `{"data","meta"}` or `{"error","meta"}` with `request_id`, `data_mode` and `generated_at`. Error codes are structured (`GROUND_NOT_FOUND`, `VALIDATION_ERROR`, etc.).

### 2.3 Data model and access patterns

- **Grounds**: PK `ground_id`; GSIs `city-index(city)` and `all-grounds-index(record_type, ground_id)`; no TTL.
- **Forecasts**: PK `ground_id`, SK `forecast_at`; TTL `expires_at`; item per forecast hour including provenance, units, model metadata and warnings.
- **Observations**: PK `ground_id`, SK `observed_at`; no TTL; observed CPCB record with sub-indices, station distance, validation status.
- **Recommendations**: PK `recommendation_key`, SK `computed_at`; TTL `expires_at`; JSON payload cache.
- **Notification preferences**: PK `ground_id`, SK `subscription_id` (hash of normalized email); optimistic `version`, `owner_sub`, lifecycle state, SNS ARN.
- All DynamoDB reads are `GetItem` or `Query`; no `Scan`. Batch writes only in ingestion for forecast replacement.

### 2.4 Data flows

1. **Ingestion (scheduled/manual):** for each ground → fetch/validate/store forecast → fetch/validate/store latest observed (when enabled) → evaluate alerts if active subscriptions → publish filtered SNS message.
2. **Read request:** API Lambda loads ground + latest forecast/observed → ranking/window engines compute scores/confidence → optional recommendation cache write → envelope response.
3. **Subscription:** frontend sends bearer access token → backend verifies JWT → validates ownership/`owner_sub` → saves preference → API Lambda creates SNS email subscription with `ground_id` filter policy. Recipient must confirm by email.

---

## 3. Implemented features

| Area | Implementation | Key files | Evidence |
| --- | --- | --- | --- |
| Ground registry | Create/list/get, validation, city normalization, duplicate conflict | `models/ground.py`, `services/ground_service.py`, `api/routes.py` | API tests pass |
| Ground comparison | 0–100 Ground Intelligence Score, configurable weights, re-normalization, rank, explanation, limitations | `services/ranking_engine.py`, `scoring.py`, `models/recommendation.py` | Ranking engine + API tests pass |
| Forecast ingestion | Open-Meteo 48 h hourly PM2.5/PM10/O3/NO2, retries/backoff, TTL storage | `services/open_meteo.py`, `http_client.py`, `ingestion_service.py` | Open-Meteo + ingestion tests pass |
| Observed AQI | Optional CPCB/OGD provider, Indian AQI scale only, max sub-index derivation, station/city filter, secret resolver | `services/cpcb_provider.py`, `secret_provider.py` | CPCB + secret tests pass |
| Validation | Missing stays `None`, rejects negative/non-numeric/out-of-range, duplicates handled, stale detection | `services/data_validator.py`, `models/air_quality.py` | Validator tests pass |
| Practice windows | Hourly scores, contiguous windows, non-overlapping alternatives, horizon/window/limit controls, confidence | `services/practice_window_engine.py`, `intelligence_service.py` | Window + API tests pass |
| City recommendations | Ranked grounds with planning status, best window, explanation, notes | `services/intelligence_service.py` | API tests pass |
| Confidence | Separate reliability/freshness/proximity/coverage/missing factors and levels | `services/confidence_engine.py` | Confidence tests pass |
| Notifications | Baseline, threshold/status trigger, cooldown, duplicate signature, CAS optimistic lock, SNS filter policy lifecycle | `services/notification_service.py` | 14+ lifecycle/SNS tests pass |
| Auth | Cognito access-token RS256/JWKS verification, admin group, `owner_sub` ownership, fail-closed deployed config | `services/auth.py`, `api/auth.py`, `routes.py` | Auth/security tests pass |
| Infra | SAM template: DynamoDB SSE + Retain, conditional PITR/deletion protection, optional alarms/ops topic/budget, narrowed IAM, Cognito, SNS KMS | `infrastructure/template.yaml` | Static infra tests pass |
| Frontend | 10 pages, typed API, loading/error/empty states, charts, responsive shell, memory-only auth | `frontend/src/` | 55 tests, lint, build pass |
| Local mode | Mock providers marked `is_mock`, in-memory repo, auto-seed demo grounds | `sample_data.py`, `mock_providers.py`, `memory_repository.py` | API/ingestion tests pass |
| Documentation | Root `README.md` with Mermaid diagrams; Phase 5.x reports; API/DB/IAM docs | repository docs | Reviewed |

---

## 4. Partially implemented features

### P-1 — Historical environmental data storage without historical access
- **File path:** `backend/app/models/air_quality.py`, `backend/app/repositories/dynamodb_repository.py`, `backend/app/repositories/base.py`, `backend/app/api/routes.py`
- **Current implementation:** Observations are stored per `(ground_id, observed_at)` and forecasts per `(ground_id, forecast_at)`. Repository exposes only `get_latest_observed(ground_id)` and `get_forecast_series(ground_id)`; forecasts are replaced per ground on each ingestion.
- **Identified issue or limitation:** Stored history cannot be queried by API or used for trends, charts, accuracy checks or backtesting. Forecast history is overwritten (no forecast snapshot archive).
- **Recommended improvement:** Add paginated history queries for observations and forecast snapshots (time-range, limit, cursor), with provenance/validation/staleness metadata and no missing-as-zero behavior.
- **Expected benefit:** Enables historical AQI analytics, forecast-vs-observed evaluation, and later ML training/backtesting.
- **Dependencies:** Repository interface updates, DynamoDB query indexes (already partitioned by ground), API tests, frontend chart support if exposed.

### P-2 — Ingestion schedule and CPCB provider are built but disabled by default
- **File path:** `backend/infrastructure/template.yaml`, `backend/samconfig.toml`, `backend/app/config.py`
- **Current implementation:** `IngestionScheduleEnabled=false`, `CpcbEnabled=false`; provider and scheduler code exist and are tested with mocks.
- **Identified issue or limitation:** Live ingestion and live CPCB observed data have never run in a deployed environment. Safe defaults mean a new deployment produces no data until an operator enables and invokes them.
- **Recommended improvement:** Keep safe defaults. After approved deployment, run manual ingestion, verify provider payloads and logs, then enable schedule/CPCB with Secrets Manager or SSM.
- **Expected benefit:** Verified live data flow without accidental AWS spend.
- **Dependencies:** Approved AWS deployment, data.gov.in API key stored in Secrets Manager/SSM, IAM verification, live network test.

### P-3 — Recommendation caching is written but never read
- **File path:** `backend/app/services/intelligence_service.py`, `backend/app/repositories/base.py`, `backend/app/api/routes.py`
- **Current implementation:** `IntelligenceService._save` stores comparison/practice/city payloads in the recommendations table with TTL. `get_latest_recommendation` exists on repositories but has no service or route callers.
- **Identified issue or limitation:** Extra DynamoDB writes occur per request (cost and latency) with no read benefit. Cache invalidation semantics are not defined.
- **Recommended improvement:** Either use the cache for repeated identical requests with a short TTL and freshness-aware invalidation, or make cache writes optional/configurable off by default.
- **Expected benefit:** Lower read latency/cost for repeated calls if used; lower write cost if disabled.
- **Dependencies:** Decision on caching contract; tests; configuration flag.

### P-4 — Ground-specific intelligence is limited to coordinates, city and optional station id
- **File path:** `backend/app/models/ground.py`, `backend/app/services/cpcb_provider.py`, `backend/app/services/practice_window_engine.py`
- **Current implementation:** Grounds store name, city, latitude, longitude, address and `nearest_monitoring_station_id`. Score uses forecast and observed station proximity (25 km scale).
- **Identified issue or limitation:** No cricket-specific ground attributes (pitch type, covered nets, floodlights, surface, capacity, facilities), no ground-level microclimate corrections, no station match confirmation beyond string filter.
- **Recommended improvement:** Add optional structured ground attributes and a station metadata catalog; show them in ground details/comparison and use relevant attributes in session planning (not in a health-safety claim).
- **Expected benefit:** More useful ground selection and better ground-specific planning context.
- **Dependencies:** Schema/model changes, DynamoDB backward-compatible optional fields, frontend forms, seed data.

### P-5 — Authentication UI lacks sign-out control and route-level state handling
- **File path:** `frontend/src/layouts/AppShell.tsx`, `frontend/src/auth/AuthContext.tsx`, `frontend/src/pages/LoginPage.tsx`
- **Current implementation:** `AuthContext` exposes `signOut`, which clears memory tokens; AppShell always shows a "Sign in" link and does not render a signed-in state or sign-out button.
- **Identified issue or limitation:** Users cannot sign out through the UI even though the handler exists; auth state is not visible in navigation; pages remain accessible as routes while protected actions fail with 401.
- **Recommended improvement:** Show signed-in indicator and sign-out action in AppShell/LoginPage; optionally add a non-authoritative route guard for admin actions.
- **Expected benefit:** Complete authentication UX and clearer session control.
- **Dependencies:** None for basic UI; `AuthContext` state.

### P-6 — Mock/demo data helpers still exist in frontend
- **File path:** `frontend/src/data/demo.ts`, `frontend/src/components/ui/DemoBadge.tsx`, `frontend/src/pages/LandingPage.tsx`
- **Current implementation:** Demo files are not imported by production pages; landing page shows an illustrative preview labelled demo.
- **Identified issue or limitation:** Dead code increases bundle/repo confusion and could be mistakenly reused as fallback data.
- **Recommended improvement:** Remove unused demo modules or explicitly export them only in test builds; keep landing preview clearly marked.
- **Expected benefit:** Smaller, clearer frontend codebase and lower risk of fake data fallback.
- **Dependencies:** Confirm no tests/imports rely on them.

### P-7 — Dependency and CI automation is partial
- **File path:** `backend/requirements.txt`, `backend/requirements-dev.txt`, `frontend/package.json`, repository root (no CI workflow found)
- **Current implementation:** Runtime and dev requirements exist with major-version ranges; frontend uses caret ranges; local test/lint/build scripts exist.
- **Identified issue or limitation:** No CI workflow, lockfile for Python, dependency vulnerability scan, coverage threshold, or automated deployment gates. `pip check` passes locally but is not a security audit.
- **Recommended improvement:** Add CI running compileall, pytest, vitest, lint, build, SAM validate; pin/compile dependencies; add dependency scanning and coverage reporting.
- **Expected benefit:** Repeatable verification and earlier regression/security detection.
- **Dependencies:** CI provider choice; repository admin permissions; no AWS credentials for local checks.

---

## 5. Missing features

### M-1 — Smart Session Replanner
- **File path:** no implementation found (related: `backend/app/services/practice_window_engine.py`, `frontend/src/pages/PracticeWindowsPage.tsx`)
- **Current implementation:** Users can view ranked windows and non-overlapping alternatives. There is no input for an existing planned session, teams, constraints or rescheduling flow.
- **Identified issue or limitation:** VAYORA cannot take an existing practice booking and propose a better alternative window/ground when conditions change.
- **Recommended improvement:** Add a session planning model (ground, date/time, duration, optional constraints), an endpoint that accepts a current session and returns ranked alternatives with reasons and confidence, and a frontend planner/replanner view.
- **Expected benefit:** Directly addresses cricket practice planning workflow and makes alerts actionable.
- **Dependencies:** Existing windows engine, notification integration, optional new DynamoDB table or item type, UI forms, tests.

### M-2 — Academy Alert Network and multi-user academy workflows
- **File path:** no implementation found (current single-recipient SNS model in `backend/app/services/notification_service.py`, `frontend/src/pages/NotificationsPage.tsx`)
- **Current implementation:** One preference per email+ground; ownership by `owner_sub`; optional operator static subscription. No academy/organisation model, roles beyond `admin`, member lists, shared subscription groups or fan-out alerts.
- **Identified issue or limitation:** Only individual alerts exist. Academies cannot manage coaches, teams, multiple grounds or a shared alert network.
- **Recommended improvement:** Add academy/team entities, membership and role model (owner/coach/viewer), group subscription preferences, and SNS fan-out or topic-per-academy strategy with safe confirmation and unsubscribe semantics.
- **Expected benefit:** Enables the stated Academy Alert Network use case and multi-user adoption.
- **Dependencies:** Data model, auth group/role design, SNS architecture, admin UI, live AWS/IAM review, privacy review.

### M-3 — Machine learning prediction and model evaluation
- **File path:** `backend/app/services/scoring.py`, `ranking_engine.py`, `practice_window_engine.py`, `confidence_engine.py`
- **Current implementation:** Fixed relative ceilings and weights; heuristic confidence; deterministic ranking.
- **Identified issue or limitation:** No learned model, feature store, training pipeline, model versioning, backtesting, accuracy metrics or drift monitoring. The platform currently uses deterministic rules, not ML.
- **Recommended improvement:** Start with a small, explainable baseline evaluation framework after historical data exists (e.g., predict next-hour/next-3h PM2.5 or observed AQI from forecast + history), compare against the current rule baseline on held-out time periods, and only promote a model if it beats the baseline.
- **Expected benefit:** Evidence-based improvement in recommendations without unnecessary complexity.
- **Dependencies:** Historical observations and forecast snapshots (P-1), evaluation dataset, metric definitions, offline training environment, governance on health claims.

### M-4 — Admin/management frontend
- **File path:** `frontend/src/api/index.ts` (`createGround` helper exists), no admin page
- **Current implementation:** Ground creation API requires admin and is tested, but no UI form exists to create/edit grounds or inspect subscriptions.
- **Identified issue or limitation:** Operators must call the API manually; no subscription listing/reconciliation UI despite notification lifecycle states such as `CLEANUP_REQUIRED`.
- **Recommended improvement:** Add admin-only ground management and notification reconciliation views backed by authorized APIs; keep frontend role checks non-authoritative.
- **Expected benefit:** Operable product for admins and clearer recovery from SNS cleanup states.
- **Dependencies:** Admin APIs (e.g., list subscriptions/reconcile), auth role UI, tests.

### M-5 — Live AWS/Cognito/SNS/Budget/Amplify verification
- **File path:** `backend/infrastructure/template.yaml`, `frontend/.env.example`, `backend/docs/PHASE_5_3_PRODUCTION_READINESS_REPORT.md`
- **Current implementation:** Template and configuration are locally validated and statically tested only.
- **Identified issue or limitation:** Real Cognito access-token claims/groups, API Gateway authorizer, browser CORS preflight, DynamoDB table creation/protection, SNS confirmation/delivery, alarms, budget and Amplify hosting are unverified live.
- **Recommended improvement:** Perform the approved controlled deployment and smoke-test checklist in the Phase 5.3 report.
- **Expected benefit:** Confirms production readiness assumptions with real evidence.
- **Dependencies:** Explicit approval, AWS account/profile/region, exact CORS origin, chosen alert/budget emails, Amplify configuration.

---

## 6. Environmental intelligence gaps

### ENV-1 — No historical AQI trend or forecast-vs-observed comparison
- **File path:** `backend/app/services/intelligence_service.py`, `backend/app/repositories/dynamodb_repository.py`, `frontend/src/pages/AirQualityPage.tsx`
- **Current implementation:** `/air-quality/{ground_id}` returns latest observed payload and hourly forecast slots. No history endpoint or comparison of previous forecast to later observation.
- **Identified issue or limitation:** Users cannot see whether AQI is improving/worsening over days, and forecast reliability is never measured.
- **Recommended improvement:** Add historical observation and forecast-snapshot queries plus a forecast-vs-observed evaluation job/metric.
- **Expected benefit:** Better planning context and a basis for model evaluation.
- **Dependencies:** P-1, forecast snapshot retention policy, UI charts.

### ENV-2 — CPCB/OGD integration limitations
- **File path:** `backend/app/services/cpcb_provider.py`, `backend/app/utils/datetime_utils.py`
- **Current implementation:** Queries OGD resource by `filters[station]` (exact station name) or `filters[city]`; reads `avg_value`/`pollutant_avg`; derives station AQI as max valid sub-index; rejects values >500 and negatives; parses `last_update` with fixed formats and Asia/Kolkata assumption.
- **Identified issue or limitation:** No use of OGD min/max fields, no pagination completeness guarantee beyond max pages, city spelling must match provider exactly, no station registry or freshness-at-source check, no handling for duplicate station names in different cities beyond `(station_name, ground_id)` grouping, no explicit US-AQI vs Indian-AQI conversion (correctly avoided, but no scale labels at raw pollutant level).
- **Recommended improvement:** Add a station catalog/validation step, record source timestamp and query filter in provenance, expose truncation/staleness clearly, and add provider contract tests/fixtures for real payload variants.
- **Expected benefit:** More reliable observed data and fewer silent "unavailable" grounds.
- **Dependencies:** Live OGD API key/response samples, station metadata source, tests.

### ENV-3 — PM2.5/PM10 handling is limited to forecast concentrations and CPCB sub-indices
- **File path:** `backend/app/services/scoring.py`, `backend/app/services/cpcb_provider.py`, `backend/app/models/air_quality.py`
- **Current implementation:** Forecast scoring uses µg/m³ ceilings (PM2.5 120, PM10 250, O3 200, NO2 100). Observed CPCB values are treated as 0–500 AQI sub-indices, not converted to concentrations.
- **Identified issue or limitation:** No unit validation against response metadata, no averaging-window metadata, no pollutant-specific confidence, and observed/forecast scales cannot be directly compared (deliberately kept separate).
- **Recommended improvement:** Validate Open-Meteo `hourly_units` against expected units, carry unit/averaging metadata into explanations, and document that CPCB values are sub-indices only.
- **Expected benefit:** Avoids scale/unit mistakes and improves auditability.
- **Dependencies:** Provider payload samples, model fields, tests.

### ENV-4 — Stale/missing data behavior is mostly good; reliability indicators are basic
- **File path:** `backend/app/services/data_validator.py`, `ranking_engine.py`, `practice_window_engine.py`, `confidence_engine.py`
- **Current implementation:** Missing values stay `None`; negative/invalid rejected; stale thresholds (360 min default) produce `stale` status; confidence combines source/freshness/proximity/coverage/missing factors.
- **Identified issue or limitation:** No per-pollutant freshness, no reliability percentage from provider history, no explicit "missing hours" trend, no stale-forecast alerting at the UI beyond text/warnings, and confidence weights are fixed product defaults.
- **Recommended improvement:** Add operational quality summaries (coverage %, missing hours count, age) to API/UI and track provider success rates; keep disclaimers.
- **Expected benefit:** Users can judge data trustworthiness at a glance.
- **Dependencies:** Existing metadata, UI work, optional metrics.

### ENV-5 — Timestamp/horizon alignment inconsistency between read views
- **File path:** `backend/app/services/intelligence_service.py` (`floor_hour(current)` for air-quality/ranking), `practice_window_engine.py` (`_aligned_window_start` to slot minute offset), `ranking_engine.py` (`floor_hour(now)`)
- **Current implementation:** Practice windows align to the stored slot's minute offset (handles `:30` UTC for Asia/Kolkata Open-Meteo timestamps). Ranking and air-quality selection use UTC `floor_hour`, which is `:00`.
- **Identified issue or limitation:** For `:30`-offset forecast slots, ranking/air-quality windows can be offset by 30 minutes at boundaries, and comparison horizon includes/excludes slots slightly differently from practice windows.
- **Recommended improvement:** Centralize a slot-aligned horizon helper and use the same alignment in ranking, air-quality and practice-window selection; add tests for `:30` UTC slots.
- **Expected benefit:** Consistent results across endpoints and fewer boundary-hour discrepancies.
- **Dependencies:** Shared utility, regression tests.

### ENV-6 — Forecast provenance and horizon alignment are recorded but underused
- **File path:** `backend/app/models/air_quality.py`, `backend/app/services/open_meteo.py`, `frontend/src/pages/AirQualityPage.tsx`
- **Current implementation:** Source, source_type, is_mock, fetched_at, timezone, model_metadata, hourly_units, warnings and validation status are stored and partly returned.
- **Identified issue or limitation:** UI does not show model metadata or unit details; no forecast generation time vs fetch time distinction; no horizon coverage chart beyond slot count.
- **Recommended improvement:** Surface model/source/fetched time/units in air-quality details and add hourly coverage/completeness indicators.
- **Expected benefit:** Transparency about modelled data limits and regional mismatch.
- **Dependencies:** Frontend display changes; API already returns fields.

---

## 7. AI/ML gaps

**Conclusion:** VAYORA currently implements **deterministic, explainable rule-based scoring — not machine learning.** No model training, inference library, feature store, experiment tracking or evaluation dataset exists. This is appropriate for a transparent MVP, but the "AI-powered" objective is not yet met in the ML sense.

### AI-1 — Ground Intelligence Score is rule-based, not learned
- **File path:** `backend/app/services/ranking_engine.py`, `backend/app/services/scoring.py`, `backend/app/config.py`
- **Current implementation:** Weighted sum of observed AQI score (0.40), forecast pollutant score (0.30), freshness (0.15) and station proximity (0.15); pollutant ceilings PM2.5 120, PM10 250, O3 200, NO2 100; re-normalized when components are missing.
- **Identified issue or limitation:** Weights and ceilings are hand-set product design choices with no empirical calibration to cricket activity, venue conditions or health outcomes. No learning from historical data.
- **Recommended improvement:** Keep this as the transparent baseline. Add evaluation data and compare against a simple learned model only after sufficient history exists; do not replace the baseline without measured improvement.
- **Expected benefit:** Maintains explainability while enabling evidence-based upgrades.
- **Dependencies:** Historical dataset (P-1), metric definition, offline evaluation harness.

### AI-2 — Practice Window Predictor is a rule-based average, not a forecasting model
- **File path:** `backend/app/services/practice_window_engine.py`
- **Current implementation:** Scores each hourly forecast slot with `score_slot`; ranks contiguous windows by mean slot score; returns top non-overlapping windows; confidence derived from coverage/completeness/freshness/source reliability.
- **Identified issue or limitation:** No prediction of actual ground-level conditions, no uncertainty intervals, no learning from outcomes, no session-duration optimization beyond fixed window length, and no user-constraint preferences.
- **Recommended improvement:** Add configurable window objectives (e.g., duration, preferred time-of-day) and later evaluate if a lightweight model improves slot ranking. Keep scores clearly comparative.
- **Expected benefit:** Better planner utility with low complexity.
- **Dependencies:** Product rules, optional session planner (M-1), evaluation data.

### AI-3 — Confidence engine is heuristic
- **File path:** `backend/app/services/confidence_engine.py`
- **Current implementation:** Source reliability constants (observed 95, forecast 55, mock 25), freshness, proximity, coverage and missing-data factors with configurable weights; thresholds 88/65/40.
- **Identified issue or limitation:** Constants are not calibrated; confidence is not a statistical probability; no empirical error/coverage interval.
- **Recommended improvement:** Once forecast-vs-observed history exists, measure historical error by source/station/horizon and calibrate confidence factors; label as heuristic until then.
- **Expected benefit:** More meaningful trust indicators.
- **Dependencies:** ENV-1, evaluation data.

### AI-4 — No model evaluation or backtesting
- **File path:** no evaluation module/tests found; related `backend/tests/test_ranking_engine.py`, `test_practice_window_engine.py`, `test_confidence.py`
- **Current implementation:** Unit tests verify deterministic behavior and edge cases (missing/stale data, re-normalization, non-overlap).
- **Identified issue or limitation:** No offline metrics (MAE/RMSE for concentration/AQI, rank correlation, window hit rate), no time-based train/test split, no baseline comparison, no drift or accuracy dashboard.
- **Recommended improvement:** Build a reproducible offline backtest: snapshot forecast and later observation; score current rule baseline; report error by horizon and provenance. Add only when enough live history is collected.
- **Expected benefit:** Quantifies whether changes improve real planning quality.
- **Dependencies:** P-1, ENV-1, curated evaluation dataset, runtime metric storage.

### AI-5 — Explainability exists but is text-template based
- **File path:** `backend/app/services/ranking_engine.py` (`_explain`), `practice_window_engine.py` (`_explain_window`), `notification_service.py` (`_build_message`)
- **Current implementation:** Explanations include rank, score components, weights used, station distance, confidence, pollutant contributions and limitations.
- **Identified issue or limitation:** Explanations are natural-language templates, not feature attribution from a model; they are still valuable for the current rules. Recommendations endpoint omits component-level details (UI notes this).
- **Recommended improvement:** Include component scores/weights in recommendation items; preserve deterministic explanations; if ML is added later, include model version and top feature contributions.
- **Expected benefit:** Stronger auditability and user trust.
- **Dependencies:** Model/schema additions, frontend display.

---

## 8. Cricket intelligence gaps

### CR-1 — Ground comparison exists; user-driven comparison selection is basic
- **File path:** `frontend/src/pages/ComparePage.tsx`, `backend/app/api/routes.py`
- **Current implementation:** Compare page uses URL `grounds` ids if valid, else compares first up to 10 registered grounds; table shows score, rank, mode, observed AQI, station km, confidence. Recommendations page allows selecting grounds and linking to compare.
- **Identified issue or limitation:** No picker on Compare page itself; no side-by-side explanations/limitations, pollutant breakdown or best-window comparison; sorting fixed by backend rank.
- **Recommended improvement:** Add ground picker/search, window comparison and expandable per-ground explanation panels.
- **Expected benefit:** Planners can make decisions with context, not only numbers.
- **Dependencies:** Frontend changes; API already returns rich fields.

### CR-2 — Smart Session Replanner missing
- **File path:** no implementation; related `practice_window_engine.py`, `NotificationsPage.tsx`
- **Current implementation:** Alerts report new best window and score; no session object or rescheduling endpoint.
- **Identified issue or limitation:** Users must manually compare alerts to their planned session.
- **Recommended improvement:** Implement M-1 with explicit "current session → alternatives" response and optional alert deep link.
- **Expected benefit:** Directly serves cricket practice workflow and differentiates the product.
- **Dependencies:** Session model, API, UI, tests.

### CR-3 — Ground-specific intelligence lacks cricket context
- **File path:** `backend/app/models/ground.py`, `frontend/src/pages/GroundDetailPage.tsx`
- **Current implementation:** Shows environmental data, score and windows for any registered ground.
- **Identified issue or limitation:** No cricket-specific metadata (pitch, nets, lights, surface) or ground-level environmental adjustments; score is purely air-quality-based.
- **Recommended improvement:** Add optional ground attributes and display them; allow planners to filter by attributes; keep air-quality scoring methodology explicit.
- **Expected benefit:** More practical ground choice and richer ground details.
- **Dependencies:** P-4 schema changes, UI forms, seed data.

### CR-4 — Academy Alert Network missing
- **File path:** no implementation; current `notification_service.py`, `NotificationsPage.tsx`
- **Current implementation:** Single email preferences per ground with owner scoping and SNS confirmation.
- **Identified issue or limitation:** No academy/team grouping, roles, shared alerts, bulk subscription management or delivery reporting.
- **Recommended improvement:** Implement M-2 in phases: academy entity/membership first, then group subscriptions and verified fan-out, then admin/coach workflows.
- **Expected benefit:** Unlocks academy adoption and shared operations.
- **Dependencies:** Auth roles/groups, data model, SNS design, privacy/consent review, live verification.

### CR-5 — User and academy workflows are thin
- **File path:** `frontend/src/pages/`, `backend/app/api/routes.py`
- **Current implementation:** Public read pages, login, notification subscribe/unsubscribe. No saved preferences list, no user profile, no saved ground list, no scheduled session history, no team/coach onboarding.
- **Identified issue or limitation:** The app is a single-session planning tool; there is no personal or academy workflow persistence beyond notification preferences.
- **Recommended improvement:** Prioritize high-value workflows: saved grounds, saved/planned sessions with replan, and a "my subscriptions" list endpoint/UI.
- **Expected benefit:** Repeat usage and clearer user task completion.
- **Dependencies:** User-owned data model, auth ownership rules, API/UI work, tests.

---

## 9. Frontend UX gaps

### UX-1 — Air quality page and observed analytics are shallow
- **File path:** `frontend/src/pages/AirQualityPage.tsx`, `GroundDetailPage.tsx`, `DashboardPage.tsx`
- **Current implementation:** Air quality page shows forecast chart and latest observed summary; dashboard shows latest AQI, forecast availability and practice timeline; ground detail shows latest observed + forecast summary.
- **Identified issue or limitation:** No historical observed trend chart, no multi-pollutant forecast breakdown chart, no forecast-vs-observed view, and limited display of warnings/units/model metadata.
- **Recommended improvement:** Add pollutant selector chart, forecast coverage display, historical observed chart (after P-1), and clear source/model metadata.
- **Expected benefit:** Better environmental insight and transparency.
- **Dependencies:** History API (P-1), UI charts/tests.

### UX-2 — No admin UI and no sign-out UI
- **File path:** `frontend/src/layouts/AppShell.tsx`, `LoginPage.tsx`, no admin page
- **Current implementation:** API has admin-only ground creation; helper `createGround` exists unused. AppShell shows Sign in link always.
- **Identified issue or limitation:** Operators cannot manage grounds in the UI; users cannot sign out from the header; signed-in state is not shown globally.
- **Recommended improvement:** Add sign-out button and signed-in email indicator; add admin ground management page after admin APIs are ready.
- **Expected benefit:** Complete usable flows and better session clarity.
- **Dependencies:** AuthContext already has `signOut`; admin UI needs APIs/tests.

### UX-3 — Dashboard hardcodes a fallback city and hides some context
- **File path:** `frontend/src/pages/DashboardPage.tsx`
- **Current implementation:** Chooses `grounds[0]?.city ?? "Bengaluru"`; recommendations fetched for that city; partial errors shown via EmptyState cards.
- **Identified issue or limitation:** City selection is implicit (first ground sorted by city/name), not user-selectable; a deployment with non-Bengaluru grounds still falls back to Bengaluru when no grounds exist; city context is confusing.
- **Recommended improvement:** Add city selector based on available grounds and a clear empty state when no grounds exist; do not hardcode a city name in production UI.
- **Expected benefit:** Accurate multi-city behavior and clearer onboarding.
- **Dependencies:** Frontend state; existing grounds API.

### UX-4 — Loading/error/empty states are good; accessibility needs review
- **File path:** `frontend/src/pages/*.tsx`, `layouts/AppShell.tsx`, `components/ui/*.tsx`
- **Current implementation:** Skeleton loaders, Retry buttons, EmptyState components, responsive Tailwind layouts, ARIA labels on many controls, focus-visible styles on nav, mobile drawer with Escape close.
- **Identified issue or limitation:** Some pages disable lint with `/* oxlint-disable */`; custom bar charts use `div`/`button` with title/aria-label but limited keyboard ordering; tables rely on horizontal scroll; no automated accessibility (axe) tests; landing page keyboard/contrast not audited in this phase.
- **Recommended improvement:** Remove blanket oxlint disables, add accessible chart alternatives/table fallback, run axe checks in tests, audit contrast/focus on all controls, and test mobile breakpoints.
- **Expected benefit:** Wider usability and fewer accessibility barriers.
- **Dependencies:** Frontend refactor/testing tools; no backend change.

### UX-5 — No pagination and no subscription history list
- **File path:** `frontend/src/pages/GroundsPage.tsx`, `NotificationsPage.tsx`, `backend/app/api/routes.py`
- **Current implementation:** Grounds fetched all at once and filtered/sorted client-side; reports cap compare at 10 and UI slices to 10; notifications page does not list prior subscriptions.
- **Identified issue or limitation:** Scaling limits with many grounds; users cannot view or manage existing subscription preferences after reload; only the latest submit response is shown.
- **Recommended improvement:** Add server-side pagination/filtering if ground count grows and a `GET /notifications/subscriptions` (owner-scoped) endpoint + UI list.
- **Expected benefit:** Scalability and usable notification management.
- **Dependencies:** API/repository additions, auth ownership checks, UI work, tests.

---

## 10. Security and reliability gaps

**Verified locally by tests/static review:** Cognito access-token-only RS256/JWKS validation with strict issuer/client/expiry/claim checks; admin authorization from verified `cognito:groups`; `owner_sub` ownership with legacy fail-closed behavior; deployed config fails closed without Cognito/CORS; wildcard CORS rejected; request body limit 1 MiB; structured error envelopes without internals; safe JSON logging without tokens/emails/secrets; DynamoDB SSE/Retain/IAM scoping; SNS encryption; narrowed Secrets Manager ARN; conditional CPCB permissions; Phase 5.3 protections/alarms/budget are optional and off by default.

### SEC-1 — Recipient email ownership depends on SNS confirmation
- **File path:** `backend/app/api/routes.py`, `backend/app/services/notification_service.py`
- **Current implementation:** Ownership is enforced by verified `owner_sub`; token-email equality guard applies only when the access token contains an `email` claim (standard Cognito access tokens often omit it); SNS email subscription requires recipient confirmation.
- **Identified issue or limitation:** An authenticated non-admin can request a preference for a different recipient email under their own ownership; delivery cannot start without recipient SNS confirmation, but confirmation spam/abuse remains possible within API throttling.
- **Recommended improvement:** Implement the Phase 5.3 Option 2 hardening if strict account-email matching is required: server-side `cognito-idp:AdminGetUser` lookup by `sub`, scoped IAM permission, caching and failure handling; keep `owner_sub` ownership and SNS confirmation.
- **Expected benefit:** Prevents arbitrary recipient email entry by authenticated users.
- **Dependencies:** IAM permission, Cognito live behavior, latency/caching, tests; live AWS verification.

### SEC-2 — Rate limiting is global API Gateway throttling only
- **File path:** `backend/infrastructure/template.yaml`, `backend/app/main.py`
- **Current implementation:** API Gateway stage throttle 50 rps / burst 100; request body 1 MiB limit; no application-level per-user/IP limits, no WAF, no usage plans/API keys for public reads.
- **Identified issue or limitation:** A single client can consume the shared throttle pool; expensive compare/recommendation requests (especially up to 10 grounds) can amplify DynamoDB read cost; public reads are unauthenticated by design.
- **Recommended improvement:** Consider AWS WAF managed rules and staged throttling tuning; add optional per-user/cost-aware limits for write endpoints if abuse appears; keep public reads intentional.
- **Expected benefit:** Better resilience against abuse and unexpected cost.
- **Dependencies:** Cost review, live traffic data, AWS WAF approval/configuration.

### SEC-3 — Catch-all API Gateway route is unauthenticated at the gateway
- **File path:** `backend/infrastructure/template.yaml`, `backend/app/api/routes.py`
- **Current implementation:** `ApiProxy` (`ANY /{proxy+}`) and `ApiRoot` have no gateway authorizer because they serve public reads. Explicit write events have Cognito authorizer, and backend auth checks are authoritative.
- **Identified issue or limitation:** Gateway-level protection is not defense-in-depth for arbitrary methods/paths; backend route/auth tests must stay complete (tested for writes and trailing slash).
- **Recommended improvement:** Keep backend checks authoritative; consider splitting public read and protected write APIs/Gateway resources later for stronger gateway-level enforcement.
- **Expected benefit:** Lower risk of an accidental unauthenticated write path.
- **Dependencies:** API design changes, frontend URL updates, tests, deployment approval.

### SEC-4 — Public `/health` exposes non-secret runtime metadata
- **File path:** `backend/app/api/routes.py`
- **Current implementation:** Returns service version, environment, data mode, storage backend, provider names, observed provider configured flag and disclaimer; API docs disabled by default in deployed stages.
- **Identified issue or limitation:** Minor reconnaissance surface; no credentials, ARNs, IDs, tokens or emails exposed.
- **Recommended improvement:** Optionally reduce fields in deployed stages or keep as accepted Low risk with monitoring.
- **Expected benefit:** Slight reduction in information disclosure.
- **Dependencies:** Frontend health card uses these fields; adjust UI if reduced.

### SEC-5 — Access-token expiry has no automatic refresh flow
- **File path:** `frontend/src/auth/cognito.ts`, `AuthContext.tsx`, `api/client.ts`
- **Current implementation:** `refreshSession()` exists but is not wired to automatic retry; `getAccessToken()` returns null after expiry; protected helpers fail locally with 401 before fetch; tokens remain memory-only.
- **Identified issue or limitation:** Users must sign in again after expiry; in-memory-only tokens are lost on page reload.
- **Recommended improvement:** Wire refresh-on-expiry/401 retry carefully (single-flight), or document re-login expectation; keep tokens out of persistent storage unless a secure cookie/BFF design is chosen.
- **Expected benefit:** Better session continuity without weakening token storage.
- **Dependencies:** Frontend auth design, tests; no backend change required.

### SEC-6 — Frontend security headers and hosting configuration are unverified
- **File path:** `frontend/index.html`, `frontend/vite.config.ts`, no Amplify config in repo
- **Current implementation:** Static Vite SPA; no content-security-policy meta tag or headers config found; Amplify hosting/rewrites/env vars not configured in repository.
- **Identified issue or limitation:** CSP, HSTS, X-Content-Type-Options and frame protections depend on hosting configuration and are not verified.
- **Recommended improvement:** Add documented Amplify/CloudFront response headers (CSP compatible with Cognito/OpenStreetMap iframe, HSTS, X-Content-Type-Options, Referrer-Policy); verify SPA rewrite.
- **Expected benefit:** Reduced browser attack surface.
- **Dependencies:** Hosting choice/approval, CSP testing with OSM embed and Recharts.

### SEC-7 — Notification lifecycle has residual operational risks
- **File path:** `backend/app/services/notification_service.py`, `backend/docs/PHASE_8_NOTIFICATION_RELIABILITY_REVIEW.md`
- **Current implementation:** Optimistic locking, baseline, cooldown, duplicate signature, publish-failure state restore, lifecycle states including `CLEANUP_REQUIRED`/`UNSUBSCRIBING`, SNS filter policy and confirmation handling.
- **Identified issue or limitation:** SNS delivery/confirmation status is not tracked in DynamoDB; a failed rollback after publish failure can leave a claimed signature; conflicting existing filter policies require manual cleanup and no UI/API lists them; existing SNS subscription filter policy is not updated in place (documented earlier).
- **Recommended improvement:** Add reconciliation tooling/admin endpoint to list and clean up SNS subscriptions; record SNS confirmation/delivery events where possible; add explicit admin recovery workflow.
- **Expected benefit:** Reliable long-term notification operations.
- **Dependencies:** SNS APIs, admin auth, live verification, UI.

### REL-1 — No live reliability evidence for AWS components
- **File path:** `backend/infrastructure/template.yaml`, `backend/docs/PHASE_5_3_PRODUCTION_READINESS_REPORT.md`
- **Current implementation:** Static tests and local SAM validate/build only.
- **Identified issue or limitation:** Lambda cold starts, IAM enforcement, API Gateway CORS/authorizer, DynamoDB creation/protection/restore, SNS email delivery, CloudWatch alarms and budget behavior are unverified live.
- **Recommended improvement:** Execute the approved controlled-dev deployment and smoke tests, then enable protections/alarms/budget for shared/production stages.
- **Expected benefit:** Verified production readiness with real evidence.
- **Dependencies:** Approval, AWS account/profile/region, exact CORS origin, emails, Amplify env vars.

### REL-2 — Data freshness and provider availability are not alerted comprehensively
- **File path:** `backend/app/services/ingestion_service.py`, `infrastructure/template.yaml`
- **Current implementation:** Per-ground/provider failures are isolated and logged; three metric filters/alarms cover ingestion request failures, forecast ingestion failures and notification publish failures; log retention 14 days default; alarms optional.
- **Identified issue or limitation:** Observed ingestion failures (`observed_ingestion_failed`), deadline skips, stale-data conditions and provider latency are logged/metrics not fully alarmed; alarms default off.
- **Recommended improvement:** Add custom metrics/alarms for observed failures, stale forecasts/observations, skipped grounds and run duration; document thresholds; enable alarms after approval.
- **Expected benefit:** Earlier detection of silent data degradation.
- **Dependencies:** CloudWatch log metrics cost/threshold review, deployment approval.

### REL-3 — Recommendation cache and duplicate work add avoidable cost
- **File path:** `backend/app/services/intelligence_service.py`, `ranking_engine.py`
- **Current implementation:** Every compare/recommendation/practice request writes a recommendation item; city recommendations compute windows per ground synchronously in one Lambda request.
- **Identified issue or limitation:** Unused cache writes increase DynamoDB cost and latency; large cities can approach the 29 s API timeout; no response-level caching or precomputation.
- **Recommended improvement:** Disable or use caching coherently; precompute city recommendations during ingestion; add request size guards based on city ground count.
- **Expected benefit:** Lower cost and more predictable latency.
- **Dependencies:** Cost/latency measurements after deployment, design decision, tests.

---

## 11. Test results

All checks were run locally on 2026-12-17 with no deployment and no live AWS calls.

| Check | Command | Result | Status |
| --- | --- | --- | --- |
| Backend compile | `cd backend && python -m compileall -q app scripts tests` | exit 0 | **PASS** |
| Backend tests | `cd backend && python -m pytest -q` | **317 passed**, 1 warning (third-party Dash `PytestRemovedIn10Warning`); stderr also shows `pytest_asyncio` default loop-scope deprecation warning | **PASS** |
| Backend dependency consistency | `cd backend && python -m pip check` | No broken requirements found | **PASS** |
| Frontend tests | `cd frontend && npm run test:run` | **10 test files, 55 tests passed** | **PASS** |
| Frontend lint | `cd frontend && npm run lint` | 0 warnings, 0 errors on 45 files with 116 rules | **PASS** |
| Frontend production build | `cd frontend && npm run build` | `tsc -b && vite build` succeeded; 2861 modules transformed | **PASS** |
| SAM validate | `sam validate --lint --region ap-south-1` in `backend/infrastructure` | valid SAM template | **PASS** |
| SAM build | `sam build` in `backend/infrastructure` | Build Succeeded (`ApiFunction`, `IngestFunction`) | **PASS** |
| Live AWS deployment/Cognito/SNS/CloudWatch/Budget/Amplify | not run | No approved AWS environment/credentials used | **NOT TESTED / BLOCKED** |
| Browser UI/manual accessibility/realtime interaction | not run | No browser review in this audit | **NOT TESTED** |

**Backend test distribution (test functions):** `test_api.py` 51, `test_auth_security.py` 35, `test_secret_provider.py` 34, `test_infrastructure.py` 23, `test_data_validator.py` 19, `test_sns_manager.py` 19, `test_notification_lifecycle.py` 15, `test_practice_window_engine.py` 14, `test_notifications.py` 14, `test_ranking_engine.py` 13, `test_cpcb_provider.py` 11, `test_open_meteo.py` 11, `test_confidence.py` 10, `test_dynamodb_repository.py` 10, `test_ingestion.py` 9 (some parametrized, total 317 collected).

**Test coverage observations:** Backend has strong unit/API coverage for validation, scoring, windows, confidence, auth, SNS lifecycle, Motos DynamoDB and static infrastructure. Frontend covers each page's main states, error boundary, API client and Cognito security. **Not covered:** live provider contracts, forecast-vs-observed accuracy, real browser E2E/accessibility, deployment smoke tests, disaster recovery/restore.

---

## 12. Technical debt

| ID | Item | File path | Current state | Impact | Recommended cleanup | Dependencies |
| --- | --- | --- | --- | --- | --- | --- |
| TD-1 | Dead demo modules | `frontend/src/data/demo.ts`, `components/ui/DemoBadge.tsx` | Unused by production pages | Confusion/risk of reuse | Remove or restrict to tests | Confirm imports |
| TD-2 | Lint disabled on many pages | `frontend/src/pages/*.tsx` (`/* oxlint-disable */`) | Lint passes with blanket disables | Hidden type/hook lint issues | Remove disables and fix warnings incrementally | Frontend cleanup/testing |
| TD-3 | Cache written not read | `backend/app/services/intelligence_service.py` | Recommendations saved with TTL; no readers | Extra writes/cost | Implement read path or disable writes | Config/tests |
| TD-4 | Two READMEs disagree on deployment state | `README.md`, `backend/README.md`, `backend/docs/PHASE_5_3_PRODUCTION_READINESS_REPORT.md` | Root README and Phase 5.3 report are current; backend README still has older statements (e.g., "AWS deployment not executed", old output names, no alarms/budget) | Operator confusion | Update backend README to link Phase 5.3 report and reflect current parameters | Documentation only |
| TD-5 | Frontend README is Vite template text | `frontend/README.md` | Default template | Onboarding confusion | Replace with project-specific frontend setup/env/test/build notes | Documentation only |
| TD-6 | Fallback AWS region in config and auth verifier duplicates | `backend/app/config.py` (`aws_region`, `cognito_region`), `template.yaml` | Two region settings; template sets Cognito region and runtime provides AWS region | Risk of mismatch if overridden inconsistently | Derive one region from env or validate consistency | Config tests, deployment |
| TD-7 | DynamoDB type conversion omits `None` values and uses Decimal/str round-trip | `backend/app/repositories/dynamodb_repository.py` | Forecast/observed items store JSON-mode datetimes and decimal conversion; tests use moto | Potential subtle schema drift vs local memory backend | Add contract tests comparing memory vs DynamoDB serialization for all models | Moto/tests |
| TD-8 | Repository `create_subscription` condition checks only `subscription_id` | `backend/app/repositories/dynamodb_repository.py` | Composite key protects the targeted item, but condition is misleading | Low clarity risk | Use `attribute_not_exists(ground_id) AND attribute_not_exists(subscription_id)` | Regression test |
| TD-9 | Timezone horizon alignment differs between ranking/air-quality and windows | `ranking_engine.py`, `intelligence_service.py`, `practice_window_engine.py` | Windows align to slot minute offset; others use UTC floor hour | Boundary inconsistencies | Centralize slot-aligned helper | ENV-5 tests |
| TD-10 | No frontend admin/dev UI for ground creation; API helper unused | `frontend/src/api/index.ts`, `pages/` | `createGround` exported but unused | Manual API operations | Add admin UI or remove dead helper until used | Admin API/UI |
| TD-11 | No CI or dependency lock/reproducibility files | repo root, `backend/requirements*.txt`, `frontend/package.json` | Local scripts pass; ranges allow version drift | Reproducibility/security risk | Add CI and pinned/compiled dependencies | Repo admin, CI provider |
| TD-12 | Root has `frontend.zip` archive | `frontend.zip` | Binary archive present in workspace root | Repo clutter; possible stale source | Confirm purpose; remove only with owner approval (not in audit) | Owner decision |

---

## 13. Risks and dependencies

| Risk | Likelihood | Impact | Current mitigation | Dependency to reduce risk |
| --- | --- | --- | --- | --- |
| Live AWS behavior differs from local tests (Cognito claims, authorizer, CORS, IAM, SNS) | High until deployed | High | Static tests + fail-closed config | Approved controlled-dev deployment and smoke tests |
| Environmental provider outage / rate limit / payload change | Medium | Medium-High | Retries/backoff, per-ground isolation, forecast-only fallback, alerts for forecast failures | Live provider samples/contract tests, more operational alarms |
| CPCB city/station mismatch leaves grounds forecast-only | Medium | Medium | Exact station id support, warnings, `observed_available` flags | Station catalog/validation, UI guidance |
| Rule-based scores misread as health/safety guidance | Medium | High (trust/liability) | Repeated disclaimers in API, UI, notifications | Product copy review, UI review, keep comparative wording |
| SNS recipient confirmation confusion or cleanup states | Medium | Medium | Lifecycle states, confirmation messaging, CAS updates | Admin reconciliation UI/API, ops runbook |
| Public read endpoints abused or cost spikes | Low-Medium | Medium | API Gateway throttling 50/100, no scans, request limit | WAF/usage monitoring, cost budget/alarms enabled after approval |
| Auth token expiry/reload logs users out | High | Low-Medium | Clear 401 handling, memory-only tokens | Automatic refresh or documented re-login |
| Unused cache writes and computation grow cost/latency | Medium | Medium | TTL, single small dev stage | Disable/use cache; precompute recommendations |
| No historical data means no ML/evaluation possible | High | Medium (roadmap) | Current deterministic baseline is functional | Phase 6.1 history foundation |
| Frontend accessibility/regression gaps | Medium | Medium | Responsive shell, labels, tests | Accessibility audit and axe tests |
| Dependency drift / no CI | Medium | Medium | Version ranges and local checks | CI, lockfiles, dependency scanning |

**Key external dependencies:** approved AWS account/profile/region; AWS CLI/SAM CLI (verified locally: AWS CLI 2.44.1, SAM CLI 1.175.0); data.gov.in API key for CPCB; Open-Meteo availability; Cognito configuration; SNS email confirmation; Amplify/static hosting; `VITE_*` build-time env vars; optional budget/alert email addresses.

---

## 14. Recommended Phase 6.1–6.5 implementation plan

Each phase is scoped to be independently shippable and testable without overscoping.

### Phase 6.1 — Environmental data foundation and consistency
1. Add read-only historical observation and forecast-snapshot queries (repository + API) with time range, pagination, provenance, validation status and staleness; never substitute missing values with zero.
2. Preserve dated forecast snapshots (or a compact forecast-run archive) so future forecast-vs-observed evaluation is possible without overwriting history.
3. Centralize slot-aligned horizon handling across ranking, air-quality and practice windows (fixes ENV-5).
4. Add provider-contract fixtures and unit-availability validation for Open-Meteo; add station metadata/catalog validation for CPCB.
5. Expose historical/coverage metadata in API responses; add backend tests.

**Exit criteria:** historical queries return deterministic paginated results with provenance; all existing 317 tests plus new tests pass; no live AWS required.

### Phase 6.2 — Cricket planning workflows and Smart Session Replanner
1. Add optional cricket-specific ground attributes (pitch, nets, lights, surface) with backward-compatible fields and UI display.
2. Add a session model (ground, planned start/end, duration, optional constraints) and a replan endpoint that ranks alternative windows/grounds with explanations and confidence.
3. Add frontend planner/replanner view and compare-page ground picker; improve compare table with reasons/limitations.
4. Add ownership rules for saved sessions; add tests.

**Exit criteria:** a user can create/plan a session, view ranked alternatives, and compare grounds with context; tests pass.

### Phase 6.3 — Frontend completeness, UX and accessibility
1. Add sign-out/signed-in state in AppShell and auth-aware navigation; remove dead demo code.
2. Add admin ground management UI and owner-scoped subscription list/reconciliation UI (depends on admin APIs).
3. Add historical air-quality charts, pollutant breakdown and forecast coverage/model metadata display.
4. Remove blanket oxlint disables; add accessibility checks (axe or equivalent) and fix chart keyboard/table alternatives; audit mobile and contrast.
5. Replace dashboard hardcoded city with city selector/clean empty state.

**Exit criteria:** complete core user/admin flows, lint/tests/build pass, accessibility checks reviewed.

### Phase 6.4 — Evaluation harness and evidence-based ML
1. Build offline evaluation on historical snapshots: current rule baseline metrics by horizon/source/station (e.g., concentration/AQI error, ranking stability, window consistency).
2. Only after sufficient live history, prototype a small explainable baseline model (e.g., gradient-boosted/linear regression with a few features) in an offline experiment; compare against rules on time-based splits.
3. If and only if measured improvement exists, add model versioning, inference integration behind a feature flag and explanation fields; keep disclaimers and fallback to rules.
4. Add drift/accuracy monitoring metrics and tests.

**Exit criteria:** documented evaluation results; no model promoted without beating the baseline; existing rule path remains default until approved.

### Phase 6.5 — Production hardening, academy network and live verification
1. Implement Academy/team model, roles and group alert fan-out in stages (academy entity/membership → group subscriptions → coach/admin workflows), preserving owner/consent boundaries.
2. Implement recipient verification hardening (Option 2 `AdminGetUser` lookup) if product requires sign-in-email matching.
3. Add CI (compile/tests/lint/build/SAM validate), dependency scanning/lockfiles, WAF/security headers, caching cleanup.
4. Execute approved controlled-dev deployment and live smoke tests; then enable protections, alarms, budget and production CORS/Amplify config per Phase 5.3 runbook.
5. Add admin SNS reconciliation tooling and operational runbook updates.

**Exit criteria:** live smoke tests pass; protections/alarms/budget verified; CI green; academy workflow tested with role boundaries.

---

## 15. Prioritized recommendations

### Critical

No open Critical code defect was found in this audit; Phase 5.2/5.3 critical fixes remain verified by tests. The items below are critical **before any production/shared launch**, not for local development.

| ID | Recommendation | File path | Current implementation | Issue / limitation | Expected benefit | Dependencies |
| --- | --- | --- | --- | --- | --- | --- |
| CRIT-1 | Complete live AWS verification and enable production safeguards | `backend/infrastructure/template.yaml`, `frontend/.env.example`, `backend/docs/PHASE_5_3_PRODUCTION_READINESS_REPORT.md` | Locally validated only; protections/alarms/budget default off | Unknown live behavior; production stage could run without PITR/deletion protection/alarms/budget if defaults left | Verified deployability, recovery and monitoring | Explicit approval, AWS account/profile/region, CORS origin, emails, Amplify env vars |

### High

| ID | Recommendation | File path | Current implementation | Issue / limitation | Expected benefit | Dependencies |
| --- | --- | --- | --- | --- | --- | --- |
| HIGH-1 | Add historical environmental data API + forecast snapshot retention (P-1/ENV-1) | `backend/app/repositories/`, `backend/app/api/routes.py`, `intelligence_service.py` | Only latest observed/current forecast exposed; forecast overwritten | No trends, no evaluation basis, unused historical observations | Enables analytics, dashboards and future ML evaluation | Repository/API/model changes and tests; no AWS needed |
| HIGH-2 | Fix slot-offset horizon inconsistency (ENV-5) | `intelligence_service.py`, `ranking_engine.py`, `practice_window_engine.py` | Windows align `:30`; ranking/air-quality use UTC `floor_hour` | Boundary discrepancies across endpoints for IST forecast slots | Consistent rankings/windows and fewer edge-case bugs | Shared helper + regression tests |
| HIGH-3 | Implement Smart Session Replanner and session model (M-1/CR-2) | new backend model/service/route; `frontend/src/pages/` | Only static window list and alerts | No actionable replanning of an existing practice session | Core cricket workflow completion | Windows engine, new model/APIs/UI/tests |
| HIGH-4 | Recipient verification hardening (SEC-1) | `routes.py`, `notification_service.py`, template IAM | Email claim check only when present; SNS confirmation required | Authenticated user can request alerts to arbitrary email pending confirmation | Stricter recipient/account binding | Cognito `AdminGetUser` permission, caching, live tests |
| HIGH-5 | CI + dependency reproducibility/security scanning (P-7/TD-11) | repo root, requirements, `package.json` | Local checks only; no CI/lockfiles | Regressions or vulnerable deps can slip in | Automated quality/security gates | CI provider/admin access |

### Medium

| ID | Recommendation | File path | Current implementation | Issue / limitation | Expected benefit | Dependencies |
| --- | --- | --- | --- | --- | --- | --- |
| MED-1 | Use or disable recommendation cache writes; precompute city recommendations (P-3/REL-3) | `intelligence_service.py` | Writes cache per request, no readers; city computes windows synchronously | Wasted DynamoDB writes and potential 29 s timeout | Lower cost and predictable latency | Cache contract decision/tests |
| MED-2 | Add sign-out/admin UI and subscription history (P-5/M-4/UX-2/UX-5) | `AppShell.tsx`, `AuthContext.tsx`, pages, routes | Sign-out handler unused in UI; no admin page or list subscriptions endpoint | Incomplete user/admin management flows | Complete usable product | Admin/list APIs, frontend tests |
| MED-3 | Improve environmental UX: history charts, pollutant breakdown, provenance/units (UX-1/ENV-2/ENV-6) | `AirQualityPage.tsx`, `GroundDetailPage.tsx`, `ComparePage.tsx` | Summary/chart only; limited metadata display | Users cannot see historical trends or deep forecast detail | Better planning insight and transparency | HIGH-1 history API, UI work |
| MED-4 | Add more operational alarms and review thresholds; enable after approval (REL-2) | `template.yaml`, `ingestion_service.py` | 3 metric filters and 17 optional alarms exist; observed failure/stale/deadline not alarmed | Silent data degradation can go unnoticed | Faster incident detection | CloudWatch cost review, deployment approval |
| MED-5 | Add provider contract tests and environment validation (ENV-2/ENV-3) | `cpcb_provider.py`, `open_meteo.py`, `data_validator.py` | Mock/fixture-based tests; strict filter matching; no unit validation | Live payload/unit drift or station mismatch could silently degrade data | Robust live ingestion | Real provider samples/API key |
| MED-6 | Add WAF/security headers and per-user/cost-aware limits (SEC-2/SEC-6) | `template.yaml`, hosting config, `main.py` | Stage throttle only; no WAF/CSP headers found | Abuse/cost and browser hardening gaps | Better resilience/security posture | AWS/hosting approval, CSP testing |
| MED-7 | Add cricket-specific ground attributes (P-4/CR-3) | `models/ground.py`, frontend forms/details | Coordinates/city/station only | Ground choice lacks cricket context | More practical ground comparison | Backward-compatible schema/UI/tests |
| MED-8 | Implement Academy Alert Network in stages (M-2/CR-4) | new models/services; `notification_service.py` | Single email+ground preference only | No academy/team workflows | Multi-user academy adoption | Role/membership model, SNS design, privacy review, live verification |

### Low

| ID | Recommendation | File path | Current implementation | Issue / limitation | Expected benefit | Dependencies |
| --- | --- | --- | --- | --- | --- | --- |
| LOW-1 | Remove dead demo modules and lint disables (TD-1/TD-2) | `frontend/src/data/demo.ts`, `DemoBadge.tsx`, pages | Unused demo files; `/* oxlint-disable */` on pages | Repo noise and hidden lint warnings | Cleaner frontend | Confirm imports, incremental fixes |
| LOW-2 | Update backend/frontend READMEs and remove stale deployment notes (TD-4/TD-5) | `backend/README.md`, `frontend/README.md` | Backend README outdated vs Phase 5.3; frontend template text | Operator confusion | Accurate onboarding | Documentation only |
| LOW-3 | Wire token refresh or document re-login (SEC-5) | `auth/cognito.ts`, `AuthContext.tsx`, `api/client.ts` | `refreshSession()` exists but unused | Users logged out on expiry/reload | Smoother sessions | Frontend auth design/tests |
| LOW-4 | Reduce `/health` deployed fields if not needed (SEC-4) | `api/routes.py`, `DashboardPage.tsx` | Non-secret runtime metadata exposed | Minor recon surface | Slight info-disclosure reduction | UI health card adjustment |
| LOW-5 | Clean up repo root archive and clarify repo hygiene (TD-12) | `frontend.zip` | Archive present in workspace root | Clutter/stale source risk | Cleaner repository | Owner confirmation |
| LOW-6 | Fix small repo condition/cache consistency items (TD-6 to TD-8) | `config.py`, `dynamodb_repository.py`, `memory_repository.py` | Region duplication; create condition uses one key; memory repo ignores candidate version | Low-risk drift/clarity issues | Cleaner invariants | Tests |

---

## Exact first implementation task for Phase 6.1

**Task:** Add a read-only historical environmental data foundation.

**Concrete scope:**
1. Extend the repository interface (`backend/app/repositories/base.py`) and both implementations (`memory_repository.py`, `dynamodb_repository.py`) with paginated time-range queries:
   - `list_observations(ground_id, start=None, end=None, limit=..., cursor=...)`
   - `list_forecast_slots(ground_id, start=None, end=None, limit=..., cursor=...)` (and preserve dated forecast run history separately, or add a forecast-run record before overwriting current slots)
2. Add a public read endpoint such as `GET /air-quality/{ground_id}/history` returning observed and forecast history with explicit provenance (`source`, `source_type`, `is_mock`, `fetched_at`, `validation_status`, `warnings`), UTC timestamps, staleness status and no substitution of missing values with zero.
3. Add tests for ordering, pagination, empty results, invalid ranges/ground ids, missing/stale status and that no zero substitution occurs.
4. Do not expose admin/user data, do not call AWS, and do not change existing response shapes.

**Why this is first:** It unlocks historical AQI analytics, forecast-vs-observed evaluation, the Phase 6.4 ML baseline, and the data needed for a meaningful replan/recommendation improvement without adding ML complexity too early. It depends on no external service and can be delivered and verified entirely with local tests.

**Required exit check for that task:** `python -m compileall -q app scripts tests` and `python -m pytest -q` pass with the new tests (expected total 317 + new tests).

---

## Audit completeness statement

- **Implemented vs partial vs missing vs unverified** are separated in sections 1–10.
- **Every finding** includes file path, current implementation, limitation/issue, recommended improvement, expected benefit and dependencies.
- **Local validation** is recorded in section 11; **live AWS verification remains NOT TESTED / BLOCKED**.
- **No AWS resources** were created, modified or deleted; **no deployment** was run; **no credentials** were requested; **no dependencies/configuration/source files** were changed.
- **Phase 6.1 implementation was not started.** Only this audit report was written.

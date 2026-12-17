# Phase 6.2 — Practice Session Planning, Smart Session Replanning & Session History

**Project:** VAYORA (internally "Clear Air Window")  
**Date:** 2026-12-17 (updated after independent code review remediation)  
**Scope:** user-owned practice session planning, duration-aware window recommendations, explainable and explicitly confirmed replanning, basic session/replanning history, backend/frontend tests, and documentation.  
**Constraints respected:** no AWS deployment, no live AWS access, no new/modified AWS resources (`template.yaml` untouched), no paid APIs, no credential exposure, no Phase 6.3 work, and existing Phase 6.1 history/pagination logic untouched.  
**Review status:** Independent review findings M-1, M-2 and L-1–L-4 were remediated; L-5 is documented as a future scaling follow-up. See `PHASE_6_2_CODE_REVIEW.md` and `PHASE_6_2_REMEDIATION_REPORT.md`.

---

## 1. Features implemented

### Practice session planning
- Create a practice session with:
  - ground selection (validated against registered grounds),
  - planned date and preferred start time represented as timezone-aware `planned_start`,
  - duration in whole hours (1–6),
  - optional `practice_type` (`batting`, `bowling`, `fielding`, `general_practice`),
  - persisted status (`planned` / `replanned`).
- Product validation rules:
  - naive timestamps are rejected (`422 VALIDATION_ERROR`),
  - planned start must be strictly in the future (`400 PLANNED_START_IN_PAST`),
  - planned start must be within `practice_session_max_days_ahead` (default 14 days; `400 PLANNED_START_TOO_FAR`),
  - when the ground has usable forecast slots, planned start must align to the stored hourly forecast slot grid (`400 PLANNED_START_NOT_ALIGNED` with required IST/UTC minute details); grids may be `:00` or `:30` in IST because provider local hours map to `:30` UTC, and no-forecast grounds still allow creation with an `unavailable` evaluation,
  - unknown ground returns `404 GROUND_NOT_FOUND`,
  - malformed ground ids, durations and practice types return `422 VALIDATION_ERROR`.
- Creating a session returns:
  - the stored session view (with computed `planned_date` and `preferred_start_time` in IST),
  - a deterministic `WindowEvaluation` for the exact planned window,
  - duration-aware `PracticeWindowRecommendations` for the same ground/duration.
- Companion view exposes original planned window separately from current planned window so the initial plan is never lost.

### Duration-aware window recommendations
- Reuses the existing `PracticeWindowEngine.predict` and its hourly window generation; no duplicate scoring engine.
- Endpoint accepts `ground_id` and `duration_hours` (1–6) and returns windows aligned to the requested duration, with hourly slot counts matching the duration.
- Already-started candidate windows are filtered inside the engine **before** sorting, non-overlap selection and top-N limiting, so they cannot crowd out future alternatives; explanations, counts, best-window wording and ranks are generated from the final returned list.
- Each recommendation includes:
  - start/end, rank, score, hourly slot count, confidence, pollutants considered, warnings,
  - explanation, limitations and notes,
  - forecast freshness metadata (source, source type, mock flag, fetch time, data age, stale threshold, validation status, horizon bounds, usable slots),
  - explicit `missing_data` and `stale_data`.
- When no usable forecast exists, `available` is false, `windows` is empty, confidence is `unknown`, and the explanation states why no window was found. Missing values are never converted to zero and no observations are invented.
- Observed CPCB readings (Indian CPCB AQI scale) remain separate from modelled Open-Meteo/CAMS forecast evaluation; hourly evaluation is explicitly forecast-only and never labelled as a ground-level measurement.

### Smart Session Replanner (deterministic, user-confirmed)
- `POST /practice-sessions/{session_id}/replan` evaluates the stored session against current environment data without modifying it:
  - reloads the session from owner-scoped storage,
  - evaluates the original planned window using the current forecast,
  - generates alternative windows at the same ground with the same duration, excluding the original exact start and any past/current start **before** ranking/non-overlap/top-N selection so alternative ranks are contiguous `1..N` and counts match the final list,
  - explains each alternative, gives confidence/freshness/missing/stale data, and compares each alternative to the original (score delta and deterministic comparison summary),
  - reports explicit no-alternative reasons, unavailable data, stale data, or incomplete forecast coverage,
  - always states that the session has not been changed and requires explicit confirmation.
- Confirmation is a separate step: `POST /practice-sessions/{session_id}/replan/confirm`:
  - re-evaluates fresh data and requires an available matching alternative (rejects invalid or unavailable selection with `400 INVALID_REPLAN_SELECTION` / `409 REPLACEMENT_UNAVAILABLE`),
  - requires `expected_version` and uses optimistic concurrency / repository conditional update,
  - applies a CAS update (version increments; stale or duplicate confirmation returns `409 SESSION_VERSION_CONFLICT`),
  - preserves original planned start/end immutably,
  - records a `ReplanRecord` containing original and replacement `WindowEvaluation`, selected alternative id, reason, comparison summary, decided-at time, sequence and prior version,
  - updates session status to `replanned`, increments version and stores history atomically in the session item.
- Duplicate/stale confirmations cannot mutate a session twice.
- No automatic modification happens on evaluation or on cancellation in the frontend.

### Basic session and replanning history
- List owned sessions in reverse chronological order with status, version, practice type, duration, planned/original windows, replan count, last replanned timestamp and persisted replanning history.
- Get one owned session.
- Get a focused replan history response (`GET /practice-sessions/{session_id}/replan-history`) with original/current window, status, version, decision count and ordered immutable decisions (when, why, original vs replacement, comparison, confidence/freshness snapshots).
- Frontend exposes details per session including an explicit empty history state.

### Frontend planning experience
- New lazy-loaded `/practice-sessions` route and primary navigation item (“Practice sessions”).
- Responsive planner using existing UI components and design tokens:
  - ground selection, planned date and preferred start time entered in IST (UTC+05:30), duration (1–6 h), practice type,
  - centralized fixed `+05:30` IST formatting helpers for displayed timestamps, windows (including readable cross-midnight end dates) and the default “tomorrow” planning date,
  - start-time alignment UX: `:00`/`:30` IST input step, inline help, pre-submit validation alert and no API call for unaligned minutes such as `07:15`,
  - duration-aware recommended windows card; “Use this window” sets planned date/time,
  - explanations, confidence badge/score, freshness panel, missing/stale warnings, empty/no-window and error/loading states,
  - creation result with selected-window evaluation,
  - session list/history with status, original/current windows, version, replanning history and explicit empty state,
  - replan panel showing “session not changed” notice, original evaluation, alternative cards, explicit original-vs-replacement comparison after selecting an alternative, optional reason, confirmation loading state, cancel action (no API call),
  - conflict recovery: `409 SESSION_VERSION_CONFLICT` clears the stale replan panel, refreshes sessions and tells the user to evaluate fresh alternatives again with the current version; superseded/out-of-order evaluation responses are ignored via a request-id guard,
  - local auth-disabled development compatibility: owner-scoped API helpers only require a token when Cognito is configured or the build is production; production/auth-enabled builds keep requiring a bearer token and the backend remains fail-closed,
  - no decorative charts and no unexplained numeric scores.

---

## 2. Deterministic intelligence explanation

All Phase 6.2 intelligence is **explainable, deterministic, rule-based decision logic — not machine learning**. It is traceable to explicit inputs and configured rules:

1. **Window construction:** delegates to existing `PracticeWindowEngine`/hourly slot scoring and confidence engine; each candidate window must contain exactly `duration_hours` aligned hourly forecast slots. Missing slots make a window/plan unscorable rather than interpolated.
2. **Exact plan evaluation:** requires the exact hourly timestamps `[start, start + duration_hours)`:
   - no forecast → `unavailable` (`score = null`);
   - outside shared aligned `max_practice_horizon_hours` (48 h) → `outside_forecast_horizon` (`score = null`, no extrapolation);
   - missing required slots → `incomplete` (`score = null`);
   - missing pollutant values → window still scored where available via existing scoring, flagged `incomplete`, missing values kept missing (never zero);
   - stale fetch (contrary to configured `forecast_stale_after_minutes`) → `stale`, surfaced explicitly in evaluation, freshness and warnings.
3. **Confidence/freshness:** reuses `ConfidenceEngine` and `ForecastFreshness` metadata from the stored forecast series. Unavailable data always yields unknown confidence rather than invented certainty.
4. **Replan alternatives:** generated by the shared window engine for the same ground and requested duration, filtered to starts strictly after “now” and excluding the exact original start, ranked deterministically. Comparison summary and score delta are computed from the original evaluation and alternative score.
5. **Confirmation:** deterministic CAS rule (`expected_version` must equal stored version; replacement must match an available alternative derived from current forecast evaluation); no heuristic silent overwrite.
6. **Scale separation:** CPCB observed AQI is never mixed with modelled forecast scores; evaluations are forecast-only and UI labels them as modelled regional forecast planning indicators, not measured ground readings or medical safety claims.

---

## 3. API endpoints added

All session endpoints use the existing envelope (`{data, meta, message?}`), error envelope, and Cognito auth conventions.

| Method & path | Auth | Purpose |
| --- | --- | --- |
| `GET /practice-sessions/recommendations?ground_id=&duration_hours=` | Public | Duration-aware practice-window recommendations for a registered ground. No private session data. |
| `POST /practice-sessions` | Verified owner required | Create a practice session; returns session, exact-window evaluation and recommendations. |
| `GET /practice-sessions` | Verified owner required | List the authenticated owner's sessions with status and replanning history. |
| `GET /practice-sessions/{session_id}` | Verified owner required | Get one owned session (404 for unknown or other owners). |
| `POST /practice-sessions/{session_id}/replan` | Verified owner required | Evaluate original window and alternatives using current data without modifying the session. |
| `POST /practice-sessions/{session_id}/replan/confirm` | Verified owner required | Confirm a replacement with `expected_version`; applies CAS update and records decision. |
| `GET /practice-sessions/{session_id}/replan-history` | Verified owner required | Original plan, current plan, and immutable replanning decisions for an owned session. |

Health capability now reports `practice_sessions: true`.

---

## 4. Files changed

### New backend files
| File | Reason |
| --- | --- |
| `backend/app/models/practice_session.py` | Pydantic request/response/session/evaluation/replan models, freshness and history records, session id pattern and owner partition helper. |
| `backend/app/services/practice_session_service.py` | Deterministic recommendations, exact-window evaluation, owner-scoped CRUD/list/history, replan evaluation, confirmation/CAS and decision recording. |
| `backend/tests/test_practice_sessions.py` | Backend tests for creation/validation, duration recommendations, future-window ranking/crowding/explanation/rank regressions, start-time grid alignment, missing/stale/incomplete/outside-horizon data, ownership/auth/fail-closed, history, replan changed forecasts, no alternative, confirmation and duplicate/stale conflicts. |
| `backend/tests/test_practice_sessions_dynamodb.py` | Moto-only DynamoDB tests for session CRUD, owner partition isolation, no TTL, CAS update/duplicate conflict, and memory-vs-DynamoDB service-flow parity. |
| `frontend/src/test/format.test.ts` | IST formatting/default-date/cross-midnight window tests. |
| `backend/docs/PHASE_6_2_CODE_REVIEW.md` | Independent code review findings and constraints (review artifact). |
| `backend/docs/PHASE_6_2_REMEDIATION_REPORT.md` | Post-review remediation root causes, files, tests, exact results, security, docs, limitations and readiness. |
| `backend/docs/PHASE_6_2_IMPLEMENTATION_REPORT.md` | This report. |

### Modified backend files
| File | Reason |
| --- | --- |
| `backend/app/repositories/base.py` | Abstract owner-scoped practice session methods. |
| `backend/app/repositories/memory_repository.py` | Thread-safe in-memory session create/get/list/CAS update preserving owner isolation. |
| `backend/app/repositories/dynamodb_repository.py` | Session persistence in existing recommendations table: partition `practice_session#<owner_sub>`, sort key `session_id`, no `expires_at`; conditional create and CAS update using GetItem/Query/PutItem only (no Scan). |
| `backend/app/config.py` | Added `practice_session_max_days_ahead` (default 14). |
| `backend/app/container.py` | Wired `PracticeSessionService`. |
| `backend/app/api/routes.py` | Added session routes, owner auth helper `_require_session_owner`, and health capability. |
| `backend/app/services/practice_window_engine.py` | Added pre-selection future-start lower bound and excluded-start filtering so past/original candidates cannot crowd out ranked future windows. |
| `backend/app/services/practice_session_service.py` | Uses pre-ranking engine filters, coherent explanation/count/rank output, replan original-start exclusion, and stored-grid start alignment validation (`PLANNED_START_NOT_ALIGNED`). |
| `backend/docs/API.md` | Documented Phase 6.2 session endpoints, schemas, auth/local-mode behavior, alignment/version-confirm rules and error codes. |
| `backend/docs/DATABASE.md` | Documented recommendations-table reuse: `practice_session#<owner_sub>` partition, `session_id` sort key, no TTL, item schema, conditional writes, access patterns and item-size note. |

### New frontend files
| File | Reason |
| --- | --- |
| `frontend/src/pages/PracticeSessionsPage.tsx` | Responsive planner, recommendation rendering, session history, replan comparison/confirmation/cancel UI, loading/empty/error/stale/missing states. |
| `frontend/src/test/practiceSessionsPage.test.tsx` | Frontend tests for recommendation rendering, window selection/creation flow, validation/server errors, loading/empty/error, stale/missing data, replan comparison, confirmation loading, cancellation, duplicate conflict, no-alternative, history. |

### Modified frontend files
| File | Reason |
| --- | --- |
| `frontend/src/types/index.ts` | Added Phase 6.2 request/response/session/replan/history types. |
| `frontend/src/api/index.ts` | Added session recommendation/session/replan/confirm/history API helpers; owner-scoped helpers now require auth via `isAuthRequired()` (configured Cognito or production) while local dev auth-disabled mode can call the backend. |
| `frontend/src/auth/config.ts` | Added `isAuthRequired()` (`isAuthConfigured() || PROD`). |
| `frontend/src/auth/index.ts` | Re-exported `isAuthRequired`. |
| `frontend/src/utils/format.ts` | Centralized fixed IST formatting helpers (`toIstParts`, `formatIst`, `formatDate`, `formatWindow`, `defaultPlanDate`). |
| `frontend/src/pages/PracticeSessionsPage.tsx` | IST display/default-date consistency, aligned start-time validation/help, conflict recovery panel clear + refresh + re-evaluation, request-id guard for out-of-order evaluations. |
| `frontend/src/test/apiClient.test.ts` | Real API client/config tests for auth-disabled local calls without token, auth-configured missing-token rejection and bearer-token attachment. |
| `frontend/src/test/practiceSessionsPage.test.tsx` | Updated/added tests for alignment UX, conflict recovery/re-evaluation, out-of-order evaluation guard and IST display. |
| `frontend/src/routes/index.tsx` | Registered lazy `/practice-sessions` route. |
| `frontend/src/layouts/AppShell.tsx` | Added “Practice sessions” navigation item. |
| `README.md` | Updated feature/data-model/API/auth/testing/docs overview for Phase 6.2 practice sessions and table reuse. |

### Not changed
- `template.yaml` (no AWS resource changes).
- Phase 6.1 history/pagination implementation files and tests (existing changes preserved untouched).
- Existing Phase 6.1 untracked broken test file left untouched (see section 8).

---

## 5. Security verification

- **Identity-derived ownership only:** all private session routes call `_require_session_owner(request)`. Ownership comes from the verified Cognito token `sub` when auth is enabled; request bodies use `extra="forbid"`, so body `owner_sub` injection is rejected with `422` (tested). No endpoint accepts a caller-supplied user id.
- **Fail-closed behavior:** when auth is enabled and token missing/invalid → `401`; when the auth provider raises/unavailable → `503 AUTH_PROVIDER_UNAVAILABLE`; when deployed without auth configured → `503 AUTH_NOT_CONFIGURED` (tested). Local non-deployed auth-disabled development keeps existing `LOCAL_OWNER_SUB` convention. Frontend owner-scoped calls omit the token gate only when Cognito is unconfigured and the build is non-production; production/auth-enabled builds require a token before sending and the backend remains the enforcement point.
- **Owner isolation:** repository lookups are scoped by owner partition; another user's list returns empty and get/replan/confirm/history on another owner's session return `404 SESSION_NOT_FOUND` without modifying data (tested). DynamoDB uses owner-scoped partition key and conditional writes.
- **Response privacy:** API responses never expose `owner_sub` (recursive test assertion across create/list/get/confirm).
- **Input validation:** ground id pattern, timezone-aware future timestamps, max planning horizon, duration 1–6, practice type enum, session id path pattern, reason/replacement lengths; malformed input yields existing `422` envelope rule.
- **Write protection:** create/confirm require authenticated owner; confirm uses optimistic concurrency (`expected_version` + conditional expression), duplicate/stale confirms return `409 SESSION_VERSION_CONFLICT`; invalid/unavailable replacement selection rejected.
- **Public endpoint behavior preserved/limited:** only `GET /practice-sessions/recommendations` is public, returning ground/forecast window information with no session or user data. Existing public endpoints remain unchanged.
- **No credential exposure / no live AWS:** DynamoDB tests use moto only with mocked AWS credentials; no secrets logged or returned.

---

## 6. Tests executed and exact results

Commands were run from the `backend` and `frontend` directories on 2026-12-17.

Latest post-remediation results (2026-12-17; original implementation results superseded):

| Check | Command | Exact result |
| --- | --- | --- |
| Backend session + DynamoDB session tests | `python -m pytest -q tests/test_practice_sessions.py tests/test_practice_sessions_dynamodb.py` | **23 passed, 1 warning** |
| Full backend suite excluding known broken Phase 6.1 untracked test | `python -m pytest -q --ignore=tests/test_dynamodb_history_filter_pagination.py` | **358 passed, 1 warning** |
| Frontend session page tests | `npm run test:run -- src/test/practiceSessionsPage.test.tsx` | **15 passed (1 file)** |
| Full frontend test suite | `npm run test:run` | **76 passed (12 files)** |
| Frontend lint | `npm run lint` | **Passed (oxlint, no errors)** |
| Frontend production build | `npm run build` | **Passed** (`tsc -b && vite build`, 2862 modules transformed) |
| Known Phase 6.1 broken test reproduction | `python -m pytest -q tests/test_dynamodb_history_filter_pagination.py` | **Collection error: `IndentationError: unexpected indent` at line 1521** (pre-existing; file untouched) |

Warning present in backend runs is the pre-existing Starlette/httpx TestClient deprecation warning; it is not caused by Phase 6.2.

---

## 7. Known limitations

- Session lifecycle statuses are intentionally basic (`planned`, `replanned`); no completion/cancellation/delete workflow in Phase 6.2.
- Replanning alternatives are generated within the existing 48-hour forecast horizon and use the session's ground and duration; no arbitrary custom-window request and no cross-ground replanning.
- Evaluations are forecast-only. Observed CPCB AQI is intentionally not blended into hourly scoring; observed readings remain a separate existing view.
- Session persistence reuses the existing DynamoDB recommendations table (`recommendation_key` = `practice_session#<owner_sub>`, `computed_at` = `session_id`) to avoid AWS resource changes. This is operationally documented and partition-isolated, but table naming still reflects its original recommendations purpose.
- Frontend planning inputs are fixed to IST (UTC+05:30), matching the configured India planning timezone, and displayed timestamps/windows use centralized fixed-IST helpers. Backend preserves timezone-aware general ISO timestamps and displays Indian-local computed fields. The UI allows `:00`/`:30` IST to cover both stored grids (`:00` UTC mock/UTC fixtures and `:30` UTC real Open-Meteo local hours), while backend `PLANNED_START_NOT_ALIGNED` validates the actual stored grid.
- Replan evaluation results are ephemeral by design; confirming re-evaluates fresh data, so an alternative may be rejected if data changed between review and confirmation. On `SESSION_VERSION_CONFLICT` the frontend clears the stale panel, refreshes sessions and requires re-evaluation with the fresh version; out-of-order evaluation responses are ignored.
- Session list/history is basic and unpaginated; ownership and ordering are covered, but large-volume pagination is out of Phase 6.2 scope.
- No automated AWS deployment or live DynamoDB/Lambda integration test was performed by constraint; persistence is verified using moto.

### L-5 future scaling follow-up (documented, not implemented in Phase 6.2)

- **Risk:** each session item embeds the full `replan_history` (including full original/replacement `WindowEvaluation` snapshots), so repeated replanning grows the item toward DynamoDB's 400 KB item limit. `GET /practice-sessions` and `GET /practice-sessions/<id>/replan-history` are also unpaginated, and session responses include nested history.
- **Recommended follow-up:** migrate replan decisions to separate items (for example a dedicated owner/session partition or a summarised history item) and add pagination/limits to session list and history endpoints. Preserve current immutable decision records and owner-scoping during migration, and add item-size/pagination tests. No new table/infrastructure redesign was implemented in Phase 6.2; this remains a documented scale limitation.

---

## 8. Unresolved pre-existing Phase 6.1 defect (separate)

- File: `backend/tests/test_dynamodb_history_filter_pagination.py` (untracked Phase 6.1 test file already present in the working tree).
- Defect: Python collection fails with `IndentationError: unexpected indent` at line 1521 (also reported inside `_ordered_raw_pages` fixture/section).
- Effect: plain `python -m pytest -q` cannot collect the suite. Running with `--ignore=tests/test_dynamodb_history_filter_pagination.py` yields the full 358 passed result above.
- Action taken: left untouched per Phase 6.2 instruction not to modify Phase 6.1 history/pagination logic or remove existing tests. Needs a separate fix in Phase 6.1 follow-up (indentation repair and then re-run of that test file).

---

## 9. Readiness for code review

**Remediated; ready for re-review.** All Medium findings (M-1, M-2) and Low findings L-1–L-4 from `PHASE_6_2_CODE_REVIEW.md` are fixed with regression tests; L-5 is documented as a future scaling follow-up above; the pre-existing untracked Phase 6.1 test collection failure is documented separately and untouched. Backend/frontend tests, lint and build pass as recorded in section 6, security controls remain intact, and no AWS deployment/resource changes were made. See `PHASE_6_2_REMEDIATION_REPORT.md` for the full remediation record.

## 10. Post-review remediation summary

- **M-1:** `PracticeWindowEngine.predict` now filters future/excluded starts before ranking/non-overlap/top-N; service uses this for recommendations and replan (excluding the original start) and returns explanations/counts/ranks derived from the final list. Regression tests cover stale-explanation reproduction, counts, crowding and replan rank continuity.
- **M-2:** `isAuthRequired()` in `frontend/src/auth/config.ts` gates owner-scoped API helpers with configured-Cognito-or-production semantics; real client tests cover auth-disabled local calls, auth-configured missing-token rejection and bearer attachment.
- **L-1:** centralized fixed IST formatting helpers in `frontend/src/utils/format.ts` with new `format.test.ts`, including cross-midnight windows and IST tomorrow default date.
- **L-2:** frontend restricts/alerts on unaligned start times (`:00`/`:30` IST, step 1800, help text); backend rejects non-grid starts with `400 PLANNED_START_NOT_ALIGNED` without storing a session, while no-forecast grounds remain allowed/unavailable.
- **L-3:** conflict recovery clears stale replan state, refreshes sessions and prompts fresh re-evaluation; request-id guard ignores superseded/out-of-order evaluation results; both tested.
- **L-4:** operational docs updated in `README.md`, `backend/docs/API.md` and `backend/docs/DATABASE.md` (session API/auth rules, table reuse, keys, no TTL, CAS/version confirmation, 400 KB/unpaginated L-5 note).
- **L-5:** only documented above and in `DATABASE.md`; no table/infrastructure redesign attempted.

# Phase 6.2 — Remediation Report

**Project:** VAYORA (Clear Air Window)  
**Date:** 2026-12-17  
**Source review:** `backend/docs/PHASE_6_2_CODE_REVIEW.md` (verdict: **CHANGES REQUIRED**; 0 Critical, 0 High, 2 Medium, 5 Low)  
**Scope:** Remediation of Medium findings M-1 and M-2 and Low findings L-1 through L-4; documentation of L-5 as a future scaling follow-up; regression tests, verification, documentation, and readiness assessment.  
**Constraints respected:** no AWS deployment or live AWS access, no `template.yaml` changes, no credentials, no unrelated refactoring, Phase 6.1 changes preserved, no Phase 6.3 work, no staging or commits, no tests removed, and `backend/tests/test_dynamodb_history_filter_pagination.py` left untouched and documented separately.

---

## 1. Root Causes and Fixes

### M-1 — Stale recommendation explanations and post-limit future-window filtering (Medium)

**Root cause**
- `PracticeWindowEngine.predict` selected non-overlapping top-N windows before the service excluded already-started candidates. Past/current windows could occupy the top-N limit and crowd out overlapping future windows.
- The service derived `explanation`, best-window wording, counts, and replan alternative ranks from pre-filter results. Returned future windows could therefore contradict the explanation (wrong best window/score, wrong count, and rank gaps).
- Replan evaluation excluded the original session start only after the engine had already ranked and selected windows.

**Fix**
- Added `min_start_exclusive` and `exclude_starts` parameters to `PracticeWindowEngine.predict` in `backend/app/services/practice_window_engine.py`. Candidate windows are filtered during candidate construction **before** scoring/sorting, non-overlap selection, and top-N limiting.
- `PracticeSessionService._predict_future_windows` now passes `min_start_exclusive=current` and, for replanning, `exclude_starts=(session.planned_start,)`. Recommendations and replan alternatives use the final engine-ranked list directly, so ranks are contiguous `1..N`, counts match returned windows, and explanations describe the first returned window.
- The engine uses the shared aligned horizon helper so stored forecast grids (`:00` or `:30` UTC) are handled consistently.

**Regression coverage**
- Recommendation explanation matches the returned best future window and score when the clean window has already started.
- Stated ranked/top-N counts match the actual returned list.
- A past overlapping window cannot crowd out the best future overlapping window.
- Replan alternatives exclude past starts and the original session start before ranking and have contiguous ranks and matching explanation counts.

### M-2 — Local auth-disabled mode broken for owner-scoped frontend API calls (Medium)

**Root cause**
- All owner-scoped frontend API helpers passed `requireAuth: true` unconditionally, while `apiRequest` rejected with `401 UNAUTHENTICATED` before calling `fetch` when no token existed.
- In the documented local auth-disabled setup (Cognito env vars empty), no token can be obtained, even though the backend intentionally falls back to `LOCAL_OWNER_SUB` for non-deployed local execution.
- Existing page tests mocked the API module, so they never exercised the real client/auth gate.

**Fix**
- Added `isAuthRequired()` in `frontend/src/auth/config.ts`:
  - `true` when Cognito is configured, or when `import.meta.env.PROD` is true;
  - `false` only for non-production builds without Cognito configuration.
- Re-exported `isAuthRequired` from `frontend/src/auth/index.ts`.
- Updated `frontend/src/api/index.ts` so all owner-scoped helpers use `requireAuth: isAuthRequired()`: practice session create/list/get/replan/confirm/history, ground creation, and notification subscribe/unsubscribe.
- Preserved public endpoints without auth gating; backend auth and fail-closed behavior were not weakened or changed.

**Regression coverage**
- Real `apiRequest` path with empty Cognito environment and no token reaches `fetch` for practice-session calls without an `Authorization` header.
- With Cognito configured and no token, protected helpers reject client-side before `fetch`.
- Signed-in calls attach `Authorization: Bearer <token>`.

### L-1 — Frontend IST date/display consistency (Low)

**Root cause**
- `defaultPlanDate` used browser-local `Date` getters, `formatDate` rendered in the browser locale/timezone without a timezone label, and `formatWindow` mixed IST times with raw ISO end dates for next-day windows.

**Fix**
- Centralized fixed `+05:30` IST helpers in `frontend/src/utils/format.ts`: `toIstParts`, `formatIst`, `formatDate`, `formatWindow`, and `defaultPlanDate`.
- `PracticeSessionsPage.tsx` uses these helpers for displayed timestamps, windows, and the default “tomorrow” planning date.
- Same-day windows render as readable IST ranges; cross-midnight windows include the readable end date and IST label.

**Regression coverage**
- New `frontend/src/test/format.test.ts` covers UTC-to-IST conversion, explicit IST labels, same-day and cross-midnight window formatting, and IST tomorrow derivation across the browser/IST midnight boundary.

### L-2 — Unaligned start-time input accepted by UI (Low)

**Root cause**
- The time input allowed arbitrary minutes, while backend scoring requires exact hourly forecast slot boundaries. Unaligned starts created sessions that immediately evaluated as `incomplete`.

**Fix**
- Frontend: validate start time against `:00` or `:30` IST, set the time input `step={1800}`, add inline help text, and show a clear validation alert before any API call for unaligned times such as `07:15`.
- Backend: when a ground has usable forecast slots, `create_session` now reads the stored forecast series before creating anything and validates `planned_start` against the stored slot grid using the shared aligned-horizon helper. Misaligned starts return `400 PLANNED_START_NOT_ALIGNED` with `details.required_minute_in_ist` and `details.required_minute_in_utc`; no session is stored.
- The UI allows `:00` or `:30` IST because stored grids may be `:00` UTC (mock/fixture data → `:30` IST) or `:30` UTC (Open-Meteo local-hour timestamps → `:00` IST). The backend validates the actual stored grid.
- When no forecast or no usable slots exist, alignment is not enforced and the session is created with an `unavailable` evaluation, preserving prior no-forecast behavior.

**Regression coverage**
- Backend rejects unaligned minute and second values with `PLANNED_START_NOT_ALIGNED` and stores no session.
- Backend enforces a stored `:30` UTC grid (expects `:00` IST), accepts an aligned start, and evaluates it.
- Backend allows an unaligned start when no forecast exists and reports `unavailable`.
- Frontend blocks unaligned `07:15` without calling the API; the manual-entry test now uses aligned `07:30`.

### L-3 — Replan version-conflict recovery and evaluation race (Low)

**Root cause**
- On `SESSION_VERSION_CONFLICT`, the UI kept the stale replan panel and its old `session_version`; refreshing the list alone did not make retrying confirmation safe.
- Evaluation requests had no request-id guard, so out-of-order responses could overwrite the active panel with a result for another session.

**Fix**
- On `SESSION_VERSION_CONFLICT` during confirmation, the page clears the stale replan panel, selected alternative, reason, and replan error; increments the request id; reloads sessions; and shows an action error instructing the user to evaluate fresh alternatives again with the refreshed version.
- Added a `replanRequestId` ref guard: each evaluation increments the id, and superseded responses/errors/finally state updates are ignored. Cancel and conflict handling also invalidate in-flight evaluations.
- Server-side CAS/version enforcement remains authoritative; the frontend change only makes recovery clear and prevents mismatched UI state.

**Regression coverage**
- Conflict test verifies stale panel removal, session list refresh, refreshed version display, re-evaluation, and confirmation with the fresh `expected_version`.
- Race test resolves a newer evaluation first and confirms a later obsolete response does not overwrite the active panel.

### L-4 — Operational documentation stale (Low)

Updated `README.md`, `backend/docs/API.md`, and `backend/docs/DATABASE.md` to document Phase 6.2 endpoints, auth/local-mode behavior, alignment rules, CAS/version confirmation, recommendations-table reuse, keys, no TTL, access patterns, and L-5 scale notes.

### L-5 — Unbounded embedded replay history / unpaginated lists (Low, documented only)

**Root cause**
- Each session embeds full `replan_history` records including full `WindowEvaluation` snapshots, growing toward DynamoDB’s 400 KB item limit under repeated replanning.
- Session list and replan-history endpoints have no pagination or limits.

**Action taken**
- Documented only as a future scaling follow-up in this report, `backend/docs/DATABASE.md`, `README.md`, and `backend/docs/PHASE_6_2_IMPLEMENTATION_REPORT.md`.
- No new table, key-schema redesign, infrastructure change, or pagination implementation was made in Phase 6.2.

---

## 2. Files Changed

### Backend
| File | Remediation change |
| --- | --- |
| `backend/app/services/practice_window_engine.py` | Pre-ranking `min_start_exclusive` / `exclude_starts` filtering; shared aligned-horizon use. |
| `backend/app/services/practice_session_service.py` | Passes future/excluded-start filters to the engine; replan excludes original start; coherent final explanations/counts/ranks; stored-grid `PLANNED_START_NOT_ALIGNED` validation before session storage. |
| `backend/tests/test_practice_sessions.py` | Added 6 regression tests for M-1 and L-2. |

### Frontend
| File | Remediation change |
| --- | --- |
| `frontend/src/auth/config.ts` | Added `isAuthRequired()` (configured Cognito or production). |
| `frontend/src/auth/index.ts` | Re-exported `isAuthRequired`. |
| `frontend/src/api/index.ts` | Applied `requireAuth: isAuthRequired()` to all owner-scoped helpers, including practice-session APIs and existing owner-scoped calls. |
| `frontend/src/utils/format.ts` | Centralized fixed-IST formatting helpers and IST default planning date. |
| `frontend/src/pages/PracticeSessionsPage.tsx` | Uses IST helpers; aligned start-time validation/step/help; conflict recovery and panel refresh; request-id guard for concurrent evaluations. |
| `frontend/src/test/apiClient.test.ts` | Real client/auth tests for local auth-disabled calls, configured-auth missing-token rejection, and bearer attachment. |
| `frontend/src/test/format.test.ts` | New IST formatting/date tests. |
| `frontend/src/test/practiceSessionsPage.test.tsx` | Updated/added alignment UX, conflict recovery, race guard, and IST display tests. |

### Documentation
| File | Change |
| --- | --- |
| `README.md` | Phase 6.2 feature/data-model/API/auth/testing/docs overview; table reuse and L-5 note; local auth-disabled frontend behavior. |
| `backend/docs/API.md` | Auth/local behavior, Phase 6.2 endpoint tables, request/response rules, alignment, version confirmation, error codes. |
| `backend/docs/DATABASE.md` | Recommendations-table reuse, item schema, `practice_session#<owner_sub>` partition, `session_id` sort key, no TTL, conditional writes/access patterns, L-5 item-size note. |
| `backend/docs/PHASE_6_2_IMPLEMENTATION_REPORT.md` | Updated remediation status, fixes, files, security, test results, L-5 follow-up, readiness and post-review summary. |
| `backend/docs/PHASE_6_2_REMEDIATION_REPORT.md` | This report. |

### Explicitly not changed
- `backend/infrastructure/template.yaml` — `git diff` empty; no AWS resource changes.
- `backend/tests/test_dynamodb_history_filter_pagination.py` — pre-existing untracked Phase 6.1 test left untouched.
- No files were staged or committed.

---

## 3. Tests Added and Updated

### Backend (`backend/tests/test_practice_sessions.py`)
Added 6 tests:
1. `test_create_session_rejects_unaligned_start_and_does_not_store`
2. `test_create_session_alignment_uses_stored_forecast_grid`
3. `test_create_session_without_forecast_allows_unaligned_start_and_reports_unavailable`
4. `test_recommendations_exclude_started_windows_before_ranking_and_explanation_matches`
5. `test_started_window_cannot_crowd_out_future_overlapping_window`
6. `test_replan_alternatives_exclude_past_and_original_start_before_ranking`

No backend tests were removed.

### Frontend
- `frontend/src/test/apiClient.test.ts`:
  - updated protected-helper test to configure Cognito and assert no network call for missing token;
  - added local auth-disabled practice-session call test using the real `apiRequest` path and checking no `Authorization` header;
  - added signed-in bearer-token test for practice-session calls.
- `frontend/src/test/format.test.ts` (new): 4 tests covering IST parts, IST formatting, same-day/cross-midnight windows, and IST tomorrow date.
- `frontend/src/test/practiceSessionsPage.test.tsx`:
  - added IST timestamp display assertion;
  - replaced stale-conflict test with conflict recovery + refresh + fresh version re-evaluation;
  - added out-of-order evaluation response guard test;
  - added unaligned start block/no-API-call test;
  - updated manual time test to use aligned `07:30` IST.

No tests were removed.

---

## 4. Exact Verification Results

Run from `backend/` and `frontend/` on 2026-12-17 after all remediation changes:

| Check | Command | Result |
| --- | --- | --- |
| Backend practice-session + DynamoDB tests | `python -m pytest -q tests/test_practice_sessions.py tests/test_practice_sessions_dynamodb.py` | **23 passed, 1 warning** in 3.64s |
| Full backend suite excluding known broken Phase 6.1 file | `python -m pytest -q --ignore=tests/test_dynamodb_history_filter_pagination.py` | **358 passed, 1 warning** in 19.35s |
| Frontend practice-session page tests | `npm run test:run -- src/test/practiceSessionsPage.test.tsx` | **15 passed (1 file)** |
| Full frontend test suite | `npm run test:run` | **76 passed (12 files)** |
| Frontend lint | `npm run lint` | **Passed** (oxlint, no errors) |
| Frontend production build | `npm run build` | **Passed** (`tsc -b && vite build`, 2862 modules transformed) |
| Known pre-existing broken test | `python -m pytest -q tests/test_dynamodb_history_filter_pagination.py` | **Collection error:** `IndentationError: unexpected indent` at line 1521 (untouched pre-existing file) |

The backend warning is the pre-existing Starlette/httpx TestClient deprecation warning. Plain `python -m pytest -q` remains blocked solely by the untouched pre-existing `test_dynamodb_history_filter_pagination.py` collection error. No AWS/SAM deployment or live AWS checks were run during remediation.

---

## 5. Security Impact

- **Backend enforcement unchanged:** owner identity still comes only from verified Cognito `sub` (or `LOCAL_OWNER_SUB` only when non-deployed and auth disabled). Deployed auth failures remain fail-closed (`401`, `503 AUTH_PROVIDER_UNAVAILABLE`, `503 AUTH_NOT_CONFIGURED`).
- **Frontend gate corrected without weakening production:** `isAuthRequired()` requires a token whenever Cognito is configured **or** the build is production. Only non-production builds without Cognito configuration can call owner-scoped helpers without a token, matching the backend’s local development fallback. The backend remains the enforcement point.
- **Owner isolation and privacy preserved:** session reads/writes remain owner-partition scoped; cross-owner ids return `404`; request bodies forbid `owner_sub` injection; `owner_sub` is not returned.
- **Concurrency integrity preserved:** server-side optimistic version check and conditional DynamoDB writes still reject stale/duplicate confirmations. The frontend conflict recovery and request-id guard improve UX and prevent mismatched panels but are not relied on for authorization or mutation safety.
- **Error handling:** `PLANNED_START_NOT_ALIGNED` is a validation error returned before session storage; it does not disclose owner/session internals.
- **No secrets / no live AWS:** tests use mocked fetch, local fixtures, and moto only; no credentials or tokens are logged or returned, and no AWS resources were touched.

---

## 6. Documentation Updated

- `backend/docs/API.md`: authentication/local-mode behavior; practice-session endpoint table; recommendations, create/list/get/replan/confirm/history request and response rules; start-grid alignment and `PLANNED_START_NOT_ALIGNED`; version-confirmation conflict behavior; session error code table.
- `backend/docs/DATABASE.md`: recommendations-table reuse with `practice_session#<owner_sub>` partition and `session_id` sort key; no `expires_at`/TTL on session items; session item schema; conditional create/CAS update; owner-scoped access patterns; L-5 item-size/unpaginated-history note.
- `README.md`: practice-session features, component/data-model summary, local auth-disabled frontend guidance, API table with session endpoints, auth/ownership/concurrency notes, updated test results, documentation index, and L-5 follow-up note.
- `backend/docs/PHASE_6_2_IMPLEMENTATION_REPORT.md`: corrected start alignment rules, M-1 engine behavior, frontend L-1/L-2/L-3 behavior, remediation files, security notes, latest exact results, L-5 follow-up subsection, readiness, and post-review remediation summary.
- `backend/docs/PHASE_6_2_REMEDIATION_REPORT.md`: this remediation record.

---

## 7. Remaining Limitations and Follow-up

1. **L-5 scaling follow-up (not implemented):** embedded `replan_history` can approach DynamoDB’s 400 KB item limit, and session list/replan-history endpoints are unpaginated. Future work should separate history items or store summarized history, add pagination/limits, preserve immutable decision and owner-scoping behavior, and add item-size/pagination tests.
2. **Pre-existing broken Phase 6.1 test:** `backend/tests/test_dynamodb_history_filter_pagination.py` remains untracked and untouched with an `IndentationError` at line 1521, preventing a plain full-suite `pytest -q` collection. It must be fixed or explicitly disposed of in a separate Phase 6.1 follow-up; Phase 6.2 results use `--ignore` and do not claim plain collection is green.
3. **No live AWS verification:** DynamoDB persistence was verified with moto/mocked credentials only; no Lambda/API Gateway/Cognito/DynamoDB deployment or integration check was performed by constraint. Local build/test success is not a substitute for live AWS verification.
4. **No manual browser/backend smoke test recorded:** frontend behavior is verified through jsdom tests and production build, not a manual end-to-end browser run against a local backend.
5. **Grid alignment design:** UI accepts both `:00` and `:30` IST because stored grids differ (`:00` UTC fixtures vs `:30` UTC Open-Meteo local hours); the backend `PLANNED_START_NOT_ALIGNED` check remains the authoritative grid validator.
6. **Review non-blocking observations unchanged:** planning-horizon validation remains keyed to `planned_start`, stale/incomplete alternatives remain explicitly flagged rather than blocked, and replacement mismatch error precedence was not refactored because it was non-blocking and outside the requested findings.

---

## 8. Readiness and Merge Recommendation

**Ready for re-review.** All actionable Phase 6.2 review findings are remediated:

- **M-1:** fixed with pre-ranking filtering and explanation/count/rank consistency, with backend regression tests.
- **M-2:** fixed with conditional frontend auth gate and real client/auth path tests, without weakening backend fail-closed enforcement.
- **L-1, L-2, L-3, L-4:** fixed with frontend/backend tests and documentation updates.
- **L-5:** documented as a future scaling follow-up only; no infrastructure/schema redesign attempted.
- **Constraints:** `template.yaml` untouched; pre-existing broken Phase 6.1 test left untouched and disclosed; no tests removed; no AWS/deployment/credentials; no staging/commit.

**Recommendation:** Approve the Phase 6.2 remediation and proceed to re-review/merge. The pre-existing untracked `test_dynamodb_history_filter_pagination.py` collection failure remains a separate Phase 6.1 follow-up and must be resolved before claiming an unqualified plain full-backend-suite green run.

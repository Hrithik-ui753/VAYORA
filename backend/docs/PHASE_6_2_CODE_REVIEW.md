# Phase 6.2 — Independent Code Review

**Project:** VAYORA (Clear Air Window)  
**Scope reviewed:** Phase 6.2 practice session planning, duration-aware window recommendations, explainable/confirmed replanning, session and replan history, backend/frontend implementation, and tests.  
**Date:** 2026-12-17  
**Review type:** Independent, read-only review of the actual working tree (not limited to implementation-report claims).  
**Reviewer constraints respected:** No application source changes, no deployment, no AWS access, no `template.yaml` changes, no Phase 6.3 work, no test removal, no suppression of failures. DynamoDB behavior verified with moto/mocks only.

---

## 1. Verdict

**CHANGES REQUIRED**

No **Critical** or **High** severity defects were found, and the security/ownership model, DynamoDB conditional-write design, and deterministic scoring reuse are sound overall. However, two **Medium** defects should be fixed before merge:

1. Recommendation/replan output can show a **stale, incorrect explanation** (claiming a best window and score that are not in the returned windows, and claiming "top 5" when fewer are returned), and filtering out past windows happens **after** top-N non-overlap selection, which can omit future alternatives.
2. The **documented frontend local auth-disabled mode is broken** for all owner-scoped practice session endpoints: the frontend requires a Cognito token unconditionally while the backend intentionally permits local non-deployed access.

Five **Low** findings (frontend timezone/date consistency, unaligned time input UX, replan conflict/race handling, stale operational docs, and unbounded session item/list growth) should also be addressed, with the first three in the same or an immediate follow-up change.

---

## 2. Files and Artifacts Inspected

### Context and reports
- `backend/docs/PHASE_6_0_PROJECT_AUDIT.md`
- `backend/docs/PHASE_6_1_IMPLEMENTATION_REPORT.md`
- `backend/docs/PHASE_6_1_CODE_REVIEW.md` (only a 6-line "Remaining limitations" fragment; not a complete Phase 6.1 review)
- `backend/docs/PHASE_6_2_IMPLEMENTATION_REPORT.md`
- `README.md` (auth/local-mode guidance and project structure)
- `backend/docs/API.md`, `backend/docs/DATABASE.md` (checked for session API/table documentation and key examples)

### Backend source
- `backend/app/models/practice_session.py`
- `backend/app/models/air_quality.py`
- `backend/app/services/practice_session_service.py`
- `backend/app/services/practice_window_engine.py`
- `backend/app/services/scoring.py`
- `backend/app/services/data_validator.py`
- `backend/app/services/confidence_engine.py`
- `backend/app/services/intelligence_service.py`
- `backend/app/services/ingestion_service.py`
- `backend/app/services/ranking_engine.py`
- `backend/app/services/auth.py`
- `backend/app/services/notification_service.py` (owner/auth-related behavior and constants)
- `backend/app/api/routes.py`
- `backend/app/api/auth.py`
- `backend/app/errors.py`
- `backend/app/main.py`
- `backend/app/config.py`
- `backend/app/container.py`
- `backend/app/utils/datetime_utils.py`
- `backend/app/repositories/base.py`
- `backend/app/repositories/memory_repository.py`
- `backend/app/repositories/dynamodb_repository.py`
- `backend/app/repositories/history.py`
- `backend/infrastructure/template.yaml` (diff verified empty; no changes)

### Backend tests
- `backend/tests/test_practice_sessions.py` (775 lines)
- `backend/tests/test_practice_sessions_dynamodb.py` (280 lines)
- `backend/tests/conftest.py`
- `backend/tests/test_dynamodb_repository.py` (diff inspected)
- `backend/tests/test_dynamodb_history_filter_pagination.py` (collection failure reproduced; not modified)

### Frontend source and tests
- `frontend/src/pages/PracticeSessionsPage.tsx`
- `frontend/src/api/index.ts`
- `frontend/src/api/client.ts`
- `frontend/src/auth/AuthContext.tsx`
- `frontend/src/auth/cognito.ts`
- `frontend/src/auth/config.ts`
- `frontend/src/routes/index.tsx`
- `frontend/src/layouts/AppShell.tsx`
- `frontend/src/types/index.ts` (diff)
- `frontend/src/utils/format.ts`
- `frontend/src/hooks/useAsync.ts`
- `frontend/src/components/ui/Button.tsx`
- `frontend/src/test/practiceSessionsPage.test.tsx` (573 lines)

---

## 3. Findings

### Critical
None.

### High
None.

### Medium

#### M-1 — Stale recommendation explanation and post-limit future-window filtering
**Severity:** Medium  
**Area:** Backend intelligence / recommendations / replanning  
**Paths and functions:**
- `backend/app/services/practice_session_service.py`:
  - `PracticeSessionService._predict_future_windows` (~lines 562–580)
  - `PracticeSessionService._build_recommendations` (~lines 501–560)
  - `PracticeSessionService._build_replan_evaluation` (~lines 758–873)

**Evidence (from actual code):**
- `_predict_future_windows` calls `window_engine.predict(..., limit=self.settings.default_window_limit, ...)` and **then** applies:
  ```python
  future_windows = [
      window for window in engine_result.best_windows if window.start > current
  ]
  ```
- `_build_recommendations` assigns `explanation = engine_result.explanation` and only appends the count of removed windows. It does not rebuild the explanation from `future_windows`.
- Therefore:
  1. The explanation still names the pre-filter best window, its score, and "the top 5 non-overlapping window(s) are shown" even when the best window was removed and/or fewer windows are returned.
  2. Top-N and non-overlap selection happen **before** past/current-start windows are excluded. Past windows can occupy the limit of 5 and crowd out future windows; future overlapping alternatives can be lost because non-overlap was computed against past windows too.
  3. Replan alternatives are derived from the same `future_windows` list, so alternative count and rank numbering can be incomplete or have gaps. The original session start is then excluded at line ~779.

**Reproduction (independent probe, `FIXED_NOW = 2026-12-16T06:00:00Z`):**
- 48-hour series with hour 0 clean (all pollutants at 0) and hours 1–47 at score ceilings.
- `get_recommendations("g1", duration_hours=1, now=FIXED_NOW)` returned **4 windows**, all starting after `now` (`07:00`, `08:00`, `09:00`, `10:00` UTC) with **`score = 0.0`** each.
- The returned explanation was:
  > "Best window starts 16 Dec 11:30 IST and ends 12:30 IST, scoring 100.00/100. Evaluated 48 usable hourly slot(s) across the next 48 hours and ranked 48 contiguous 1-hour window(s); the top 5 non-overlapping window(s) are shown as alternative practice slots. ... 1 window(s) that had already started were excluded from future planning recommendations."
- That "best window" and `100.00/100` score refer to the excluded hour-0 window, not any returned window.
- Replanning a session starting at `08:00 UTC` returned alternatives with ranks `2, 4, 5` (rank 1 was the excluded past window; rank 3 was the original session start), confirming gaps caused by post-selection filtering.

**Impact:** Users receive a self-contradictory explanation for the primary planning/replanning result. Potentially better future windows can be omitted, and the "top 5" contract is not met. This directly undermines the feature's explainability objective.

**Recommended fix:**
- Exclude already-started candidate windows **before** non-overlap/top-N ranking, or have the engine support a future-start lower bound and return the final ranked set.
- Rebuild `explanation` (and any count/rank wording) from the final filtered/ranked windows, or recompute with a dedicated explanation builder for the returned list.
- Renumber alternatives consistently (or preserve engine rank with explicit documentation) and add regression tests:
  - clean past window + polluted future windows → explanation matches returned best window and score;
  - returned count matches stated count;
  - future overlapping candidates are not crowded out by past windows;
  - replan alternative ranks/count are consistent.

---

#### M-2 — Local auth-disabled mode is broken for all practice session API calls
**Severity:** Medium  
**Area:** Frontend/backend integration (local development)  
**Paths and functions:**
- `frontend/src/api/index.ts` (~lines 89–130): `createPracticeSession`, `fetchPracticeSessions`, `fetchPracticeSession`, `evaluatePracticeSessionReplan`, `confirmPracticeSessionReplan`, `fetchPracticeSessionReplanHistory`
- `frontend/src/api/client.ts` (~lines 91–99): `apiRequest` auth gate
- `frontend/src/auth/cognito.ts`: `getAccessToken` (~lines 24–27)
- `frontend/src/auth/config.ts`: `getCognitoConfig` / `isAuthConfigured`
- `frontend/src/auth/AuthContext.tsx`
- `backend/app/api/routes.py` (~lines 42–57): `_require_session_owner`
- `README.md` (line 396 local setup guidance)

**Evidence:**
- Every owner-scoped practice session frontend function passes `requireAuth: true` unconditionally.
- `apiRequest` throws `ApiClientError` (status 401, `code: "UNAUTHENTICATED"`) before `fetch` whenever `requireAuth` is true and no token is available.
- When Cognito environment variables are empty (the documented local auth-disabled setup), `isAuthConfigured()` is false, Cognito sign-in is unavailable, and `getAccessToken()` returns `null`.
- The backend intentionally supports the same local setup: `_require_session_owner` returns `LOCAL_OWNER_SUB` when `auth_enabled` is false **and** `deployed` is false. It fails closed with 503 if deployed without auth.
- Result: on `/practice-sessions` in local mode, loading sessions, creating a session, evaluating replanning, confirming a replan, and loading replan history all fail client-side with a 401 before reaching the backend.
- `frontend/src/test/practiceSessionsPage.test.tsx` mocks `../api` and auth config (`getCognitoConfig: () => null`), so it never exercises the real API client/auth seam and does not detect this.

**Impact:** The new feature cannot be used in the documented local auth-disabled development mode. Production (auth configured) is not affected, and the backend authorization design is not weakened.

**Recommended fix:**
- Make auth requirement conditional on actual auth configuration, e.g. pass `requireAuth: isAuthConfigured()` from API functions or have the client distinguish local mode from auth-enabled mode; keep the backend fail-closed behavior unchanged.
- Apply the same treatment consistently to other owner-scoped endpoints that share this pattern (`createGround`, notification subscription calls) so local mode is coherent.
- Add at least one test that exercises the real `apiRequest` path with no token and auth disabled (expecting a network call without an `Authorization` header), plus a signed-in test asserting the bearer token is attached. Keep production/auth-enabled behavior requiring a token.

---

### Low

#### L-1 — Frontend timezone/date display inconsistencies
**Severity:** Low  
**Paths:**
- `frontend/src/pages/PracticeSessionsPage.tsx`: `formatWindow` (~89–93), `defaultPlanDate` (~95–98), `ConfidenceSummary` (~133), freshness display (~168), session rows (~285/290)
- `frontend/src/utils/format.ts`: `formatDate` (~1–12)

**Evidence:**
- `defaultPlanDate` derives "tomorrow" from browser-local `Date` getters, not IST, even though the UI labels the time as IST and the backend uses IST-aware planning semantics.
- `formatDate` renders `fetched_at`, `updated`, and other timestamps in the browser locale/timezone with no timezone label, while planning/ISO-derived displays (`formatIst`) use fixed `+05:30` and "IST".
- `formatWindow` combines an IST start time with `endParts.date` raw `YYYY-MM-DD` for next-day end dates, which is visually inconsistent with the readable IST formatting used elsewhere.

**Impact:** Users outside IST or near midnight can see mixed timezone labeling and confusing date boundaries.

**Recommended fix:** Centralize IST formatting helpers (using a fixed `+05:30` offset or `Asia/Kolkata`), derive default dates in IST, label all displayed timestamps consistently, and render next-day end dates in the same human-readable format.

---

#### L-2 — Unaligned minute values accepted by UI but unscorable by backend
**Severity:** Low  
**Paths:**
- `frontend/src/pages/PracticeSessionsPage.tsx` (~line 639): `type="time"` start input
- `backend/app/services/practice_session_service.py`: `_evaluate_window` (~245, ~366–367)

**Evidence:**
- The frontend time input allows arbitrary minutes. The frontend test itself submits `07:15`.
- Backend evaluation requires exact hourly-aligned forecast slots; with a probe start of `FIXED_NOW + 2h15m` and duration 2, the evaluation returned `status=incomplete` with explanation:
  > "cannot be scored because 2 of 2 required hourly forecast slot(s) are missing. Missing data was not filled in."
- The UI offers no alignment hint or pre-submit warning; the session is accepted as planned but evaluates as incomplete with missing data.

**Impact:** Users can create plans that are immediately unscorable without understanding why, increasing confusing "incomplete" results.

**Recommended fix:** Restrict the UI start time to aligned hours (`00` minutes; e.g. `step=3600` and/or a select of hours), add inline help, and either normalize/reject unaligned starts at API validation with a clear error code or explicitly warn before creation. Add a test for unaligned input UX/validation.

---

#### L-3 — Replan version-conflict recovery and concurrent evaluation race
**Severity:** Low  
**Paths:** `frontend/src/pages/PracticeSessionsPage.tsx`:
- `apiErrorMessage` conflict text (~116–118)
- `onEvaluateReplan` (~490–506)
- `onConfirmReplan` (~515–539)
- "Refresh sessions" button (~840–842)

**Evidence:**
- On `SESSION_VERSION_CONFLICT`, the message asks the user to "Refresh the session list and try again," but the refresh button only reloads the session list (`sessionsState.reload`). The open replan panel and its `evaluation.session_version` remain stale; retrying confirm with the unchanged payload continues to conflict until the user cancels and re-evaluates.
- `onEvaluateReplan` stores a single `evaluatingId` and unconditionally sets `replan` when the promise resolves. Evaluations for two sessions clicked in quick succession can resolve out of order and overwrite the panel with a result for a different session; the earlier request is not ignored or aborted.

**Impact:** Confusing recovery from a legitimate concurrent-update conflict and possible stale/mismatched replan panel state.

**Recommended fix:** On conflict, reload sessions and either clear the replan panel or automatically re-evaluate the selected session to obtain a fresh `session_version`; point the message to the behavior. Guard async evaluation with a request id/AbortController or ignore responses whose session no longer matches the active selection; test out-of-order resolution and conflict recovery.

---

#### L-4 — Operational API/database documentation not updated for Phase 6.2
**Severity:** Low  
**Paths:**
- `backend/docs/API.md`
- `backend/docs/DATABASE.md`
- `README.md`

**Evidence:**
- A search for `practice-sessions`, `practice_session`, `practice session`, and `practice_session#` finds no references in `backend/docs/API.md`, `backend/docs/DATABASE.md`, or `README.md`.
- The DynamoDB reuse of the recommendations table (`recommendation_key = practice_session#<owner_sub>`, `computed_at = session_id`, no `expires_at`) is documented only in the untracked `PHASE_6_2_IMPLEMENTATION_REPORT.md`.
- `backend/docs/DATABASE.md` still lists recommendation key examples only for `city:`, `practice:`, and `comparison:` and describes the table solely as recommendations cache.

**Impact:** Operators and future developers lack authoritative API/table documentation; reliance on an implementation report increases maintenance and operational risk.

**Recommended fix:** Add practice session endpoints/models/error codes to `API.md`; document the recommendations-table reuse, item schema, key prefix, absence of TTL, ownership scoping, and conditional version updates in `DATABASE.md`; update README feature/API overview as appropriate.

---

#### L-5 — Unbounded embedded `replan_history` and unpaginated session list/history
**Severity:** Low (design/scale limitation)  
**Paths:**
- `backend/app/models/practice_session.py`: session/replan-history serialization
- `backend/app/repositories/dynamodb_repository.py`: `_practice_session_item`, `list_practice_sessions`, `update_practice_session`
- `backend/app/services/practice_session_service.py`: `list_sessions`, `get_replan_history`

**Evidence:**
- Each session item embeds the full `replan_history`, including full `WindowEvaluation` snapshots per replan. Item size grows with every confirmed replan and can eventually approach the DynamoDB 400 KB item limit.
- `list_practice_sessions` and `get_replan_history` are returned in full without pagination/limits; session responses also include nested history where viewed.

**Impact:** Low for typical usage, but repeated replanning or large histories can produce oversized items/responses and inefficient list reads.

**Recommended fix:** Plan for migration to separate history items/partition or store summarized history with pagination, and add pagination/limits to session list and history endpoints. At minimum document the limit and operational risk now.

---

### Non-blocking observations and minor API notes

- **Max horizon validation scope:** evaluation validates the planning horizon against `planned_start`; an end time just beyond the horizon is not explicitly rejected. Since planning durations are 1–6 hours and the horizon is checked at start, this is a minor boundary consideration; confirm intended semantics.
- **Stale/incomplete alternatives:** Stale or incomplete windows are flagged and report `score = null`/reduced confidence, but can still be selected/confirmed. This appears intentional (flagged rather than blocked) but should remain clearly communicated in UX/policy.
- **Confirm mismatch error precedence:** when `replacement_start` matches no alternative and `alternative_window_id` is supplied, the code appears to fall through to a conflict-style response rather than a direct 400 validation error in some paths. Minor API ergonomics; verify expected status/code with tests.
- **Pre-existing broken test file:** `backend/tests/test_dynamodb_history_filter_pagination.py` has an `IndentationError` at line 1521 (`raw_pages = _ordered_raw_pages(`) and blocks plain `pytest -q` collection. It is untracked/pre-existing Phase 6.1 work, is not modified by this review, and was ignored for the full-suite verification below. Note also that `PHASE_6_1_CODE_REVIEW.md` says this regression module "was deleted," which conflicts with the broken untracked file present in the working tree. This should be resolved separately from Phase 6.2 (fix or deliberately remove it; do not silently leave the suite uncollectable).

---

## 4. Verification Performed (Independent)

### Backend tests

| Command (run from `backend/`) | Result |
| --- | --- |
| `.venv\Scripts\python.exe -m pytest -q tests/test_practice_sessions.py tests/test_practice_sessions_dynamodb.py` (root `.venv`) | **17 passed**, 1 warning (Starlette/httpx deprecation) in ~7.5s |
| `.venv\Scripts\python.exe -m pytest -q --ignore=tests/test_dynamodb_history_filter_pagination.py` | **352 passed**, 1 warning in ~13.5s |
| `.venv\Scripts\python.exe -m pytest -q tests/test_dynamodb_history_filter_pagination.py` | **Collection error:** `IndentationError: unexpected indent` at line 1521 (`raw_pages = _ordered_raw_pages(`) — pre-existing untracked file, not modified |
| Plain `pytest -q` | Blocked by the same collection error; not green without excluding that file |

### Frontend tests/checks

| Command (run from `frontend/`) | Result |
| --- | --- |
| `npm run test:run -- src/test/practiceSessionsPage.test.tsx` | **13 passed** (1 file) in ~3.4s |
| `npm run test:run` | **68 passed** (11 files) in ~7.9s |
| `npm run lint` | Passed (oxlint, no errors) |
| `npm run build` | Passed (`tsc -b && vite build`, 2862 modules transformed) |

### Additional independent checks
- `git diff -- backend/infrastructure/template.yaml`: empty — no infrastructure changes.
- Existing recommendation key formats verified in `intelligence_service.py`: `comparison:<digest>`, `practice:<ground_id>:<horizon>:<window_length>:<top_n>`, `city:<city>` — no collision with `practice_session#<owner_sub>` prefix.
- DynamoDB repository reviewed for scans and TTL behavior: application code uses GetItem/Query/PutItem; session records omit `expires_at`, so table TTL does not delete them.
- Independent probes reproduced M-1 and L-2 behavior (described in findings above).

---

## 5. Security Assessment

**No Critical/High security defects found.** Verified favorably:

- **Ownership resolution and fail-closed behavior:** All private practice session routes (`recommendations` is read-only ground-scoped; create/list/get/replan/confirm/history are owner-scoped) use `_require_session_owner`. Auth-enabled requests require a valid verified bearer identity (`sub`). Missing/invalid token → 401; provider failure → 503; deployed without auth config → 503 (`AUTH_NOT_CONFIGURED`); local fallback (`LOCAL_OWNER_SUB`) only applies when `auth_enabled` is false and `deployed` is false.
- **No client-controlled ownership:** Create/confirm request models use `extra="forbid"`, preventing `owner_sub` injection. Ownership is derived only from the verified identity/local constant.
- **Owner scoping in storage:** Session partition is `practice_session#<owner_sub>` and session ID lookups are validated/scoped; cross-owner access (get/list/replan/confirm/history) returns 404 rather than leaking existence. `owner_sub` is excluded from API views.
- **Concurrency integrity:** DynamoDB create uses a conditional expression; update uses version CAS (`attribute_exists(computed_at) AND #version = :expected_version`) and conditional failure maps to 409 `SESSION_VERSION_CONFLICT`. Concurrent duplicate confirmations fail safely (one 409/conflict). Service version increments align with repository expected-version semantics.
- **No broad reads / no TTL deletion:** No table `Scan` in application repository code; reads are keyed queries/get-items. Session items omit `expires_at`, preventing accidental table TTL cleanup. Table reuse avoids new AWS resources and `template.yaml` is unchanged.
- **Data minimization / logging:** Error envelope avoids returning session/owner internals; token values, passwords, and emails are not logged. Auth verifier checks algorithm/issuer/expiry/token use/client id per existing implementation.
- **Frontend auth seam:** In auth-enabled/deployed mode, the API client attaches `Authorization: Bearer ...` and gates owner endpoints; backend remains the enforcement point. The local-mode defect M-2 is a development usability/integration bug, not an authorization bypass (it over-restricts rather than under-restricts; backend fails closed in deployment).

Residual security notes are limited to operational hygiene (documentation of table reuse and future pagination/growth limits) and are captured as Low findings.

---

## 6. Intelligence, Scoring, and Time Handling Assessment

Verified favorably against actual code:

- **Reuse of established engines:** Practice session evaluation and recommendations reuse `PracticeWindowEngine`, existing scoring ceilings/weights, confidence engine, data validator, and freshness/staleness rules rather than introducing a parallel scoring model. No machine learning or safety claims are made.
- **Missing data integrity:** Exact hourly slots are required; missing slots produce `incomplete` with `score = null` and an explicit explanation; missing pollutants are re-normalized rather than zero-filled. Probe confirmed no invented score for missing slots.
- **Freshness/staleness and source honesty:** Stale forecasts are detected and flagged; forecast data is described as modelled, not measured; observed CPCB AQI remains separate and is not mixed into forecast-only window scores; mock data is warned about.
- **Determinism and explainability:** Score deltas and comparisons are deterministic; original window is not modified during evaluation; confirmation performs a fresh evaluation and requires explicit confirmation; alternatives are restricted to the same ground and duration.
- **Datetime safety:** Backend timestamps require timezone-aware values, reject naive datetimes, normalize/compare in UTC, and format IST using fixed `+05:30` as intended for the product domain. Frontend timestamp presentation inconsistencies are Low finding L-1.

The main gap here is presentation/selection correctness in M-1: the reuse is sound, but post-filter explanation and list construction are not synchronized.

---

## 7. Test Coverage Gaps Observed

- No backend test asserts that recommendation/replan explanation text matches the final future-filtered window list or that future candidates are not crowded out by past windows (allowed M-1 to pass).
- Frontend tests mock both the API module and auth config, so they do not exercise the real token/auth-required path in either configured or local auth-disabled modes (allowed M-2 to pass).
- Frontend time input tests use unaligned times without asserting alignment behavior (L-2).
- No test covers conflict recovery refreshing an already-open replan evaluation, or out-of-order evaluation responses (L-3).

---

## 8. Remaining Limitations of This Review

- Local/static review only; no live AWS calls, no deployment, and no live DynamoDB verification. DynamoDB behavior was verified via moto/mocks and code inspection. Real-table pagination/item-size behavior and IAM/runtime configuration outside `template.yaml` were not exercised end-to-end.
- `backend/docs/PHASE_6_1_CODE_REVIEW.md` is only a partial 6-line fragment, so this review could not rely on a complete historical 6.1 review record.
- The pre-existing broken `backend/tests/test_dynamodb_history_filter_pagination.py` file prevents a plain full-suite pytest run; it was neither modified nor removed, and full-suite results are reported with `--ignore` for that file.
- UI behavior was inspected statically and through existing jsdom tests, not manually exercised in a real browser against a running backend.
- The review did not attempt to prove scaling limits at realistic DynamoDB item sizes; M-1 and L-5 are design-level risks based on code and bounded probes.

---

## 9. Merge Recommendation

**Do not merge yet — changes required.**

1. **Fix M-1 before merge:** Make future filtering precede ranking/top-N/non-overlap selection (or otherwise produce a coherent final list), and regenerate explanation/counts from the final returned windows. Add regression tests for explanation coherence, count, and replan alternatives.
2. **Fix M-2 before merge:** Make frontend practice session API calls usable in the documented local auth-disabled mode without weakening deployed auth enforcement; add a non-mocked client/auth test.
3. **Recommended in the same or immediate follow-up:** L-1 (IST consistency), L-2 (hour alignment UX/validation), L-3 (conflict recovery and async race guard), and L-4 (update API/DATABASE/README docs for Phase 6.2).
4. **Plan follow-up:** L-5 (pagination/size strategy for embedded replan history and session lists).
5. **Separately resolve** the pre-existing broken untracked `test_dynamodb_history_filter_pagination.py` so the full backend suite collects cleanly; do not hide it in Phase 6.2 delivery claims.

Once M-1 and M-2 are fixed and verified (including new regression tests and a plain full backend collection), the security design and core deterministic planning/replanning architecture are suitable to approve.

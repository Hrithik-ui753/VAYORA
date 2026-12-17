# Phase 6.3.1 — Product Usability, Data Authenticity & Interaction Remediation Audit

**Project:** VAYORA (Clear Air Window)  
**Date:** 2026-12-17  
**Scope:** Read-only audit of the current frontend working tree (Phase 6.3 baseline plus uncommitted Phase 6.3 changes) before Phase 6.3.1 edits.  
**Out of scope / untouched:** Phase 6.4, backend production code, API contracts, DynamoDB schema, Cognito configuration, AWS resources, `backend/infrastructure/template.yaml`, and the known uncollectable Phase 6.1 backend test.

**Baseline verified before this audit (working tree, nothing staged/committed):**
- `frontend`: `npm run test:run` → **17 test files / 110 tests passed**.
- No tracked changes under `backend/app`, `backend/tests`, `backend/infrastructure/template.yaml`, `frontend/package.json`, or lockfiles. Existing tracked modifications are the prior Phase 6.3 frontend work plus prior Phase 6.3 docs/test additions.
- Existing Phase 6.3 deliverables preserved: `PHASE_6_3_UX_AUDIT.md`, `PHASE_6_3_IMPLEMENTATION_REPORT.md`, `PHASE_6_3_CODE_REVIEW.md`.
- No live AWS or external data was accessed; all findings are from static inspection of the repository and local test runs.

**Audit inputs reviewed:** all files under `frontend/src` (api client/index, auth, routes, layout, shared UI, pages, hooks, utils, data fixtures, tests), `frontend/package.json`, `README.md`, and the Phase 6.3 audit/report/review plus Phase 5/6 backend route definitions for source tracing.

---

## 1. Executive summary

The Phase 6.3 baseline already has strong data-authenticity protections in many places:
- Observed CPCB AQI is displayed separately from modelled forecasts on dashboard, ground detail, air quality, compare, and recommendations surfaces.
- Missing observed/forecast values are shown as `—` / `Unavailable` / explicit unavailable copy, never as `0`.
- Stale forecasts, empty ground lists, no-match filters, API errors, and partial dashboard failures are handled explicitly.
- Tokens are held only in memory; no token is written to `localStorage` or `sessionStorage`.
- Production pages contain no hardcoded environmental fallback values. The landing page synthetic preview is explicitly labelled `Demo data` / `Illustrative synthetic demo only`, and `frontend/src/data/demo.ts` is not imported by production code.

However, the Phase 6.3.1 review still finds **4 High**, **7 Medium**, and **5 Low** issues that materially affect protected access/logout behavior, card interaction semantics, partial-data resilience, default-city authenticity, and dashboard hierarchy.

| Severity | Count | Summary |
|---|---:|---|
| High | 4 | No protected-route enforcement; no account/profile menu; expired/401 sessions not handled; ground detail total failure on auxiliary API error |
| Medium | 7 | Grounds list fails when compare fails; dead unreachable ground detail panel; hardcoded `Bengaluru` default in recommendations; informational-only KPI cards; dashboard redundancy/hierarchy; logout/history state; dead `GroundsPage` selection state / weak card navigation |
| Low | 5 | Ground detail compare link drops ground id; `data/demo.ts` unused synthetic fixture quarantine; compare single-ground seeding; inconsistent local-mode messaging; preserved-labelled landing preview |

---

## 2. Findings

### 2.1 Authentication, session, logout & navigation

| ID | Severity | Finding | Evidence / affected files | Required remediation |
|---|---|---|---|---|
| A1 | High | **No route-level protection.** Every app route is public in `routes/index.tsx`. Logout appears to work only because `AppShell.handleSignOut` calls `navigate("/login")`; direct URLs, in-app links, browser back/forward, or expired sessions still render protected pages when Cognito/production auth is required. | `frontend/src/routes/index.tsx` (all routes flat and public); `frontend/src/layouts/AppShell.tsx` lines 129–133; `frontend/src/auth/config.ts` (`isAuthRequired()`). | Add a `ProtectedRoute` route guard for all app pages except `/` and `/login`. When `isAuthRequired()` is true, require a valid in-memory token; redirect to `/login` with `replace` and preserve intended `from` path. In local development where auth is not required, allow access and label the session clearly as local mode. |
| A2 | High | **No visible profile/account menu.** Signed-in state is a raw email line plus a direct Sign out button; local mode shows plain `Local mode` text and a `Sign in` link. Requirement explicitly calls for a visible profile/account menu with logout and clear local-mode identity. No fake account may appear in local mode. | `frontend/src/layouts/AppShell.tsx` lines 137–141, 189–221, 254–272, 327–352. | Add an accessible `AccountMenu` used in desktop sidebar and mobile navigation/topbar: trigger shows avatar/initials and identity/status; panel shows signed-in email, session note, and `Sign out` action (button), with `aria-expanded`, `aria-haspopup`, Escape/outside-click handling, focus return. In local auth-disabled mode show `Local mode` and `Authentication disabled — no account is signed in` with no email/fake user. Keep direct navigation safe. |
| A3 | High/Medium | **Expired tokens and API 401s do not update auth state.** `AuthContext.isAuthenticated` is only set at mount/sign-in; `getAccessToken()` can start returning `null` after expiry while UI still shows authenticated controls and protected pages stay rendered. `apiRequest` throws 401 to pages but does not notify auth. Login page has no expired-session explanation. | `frontend/src/auth/AuthContext.tsx`; `frontend/src/auth/cognito.ts` (`getAccessToken`, `expiresAt`); `frontend/src/api/client.ts` lines 153–162; `frontend/src/pages/LoginPage.tsx`. | Add active expiry checking in `AuthContext` (interval + window focus/visibility check) and an unauthorized callback from `apiRequest` on HTTP 401. On expiry/401: clear in-memory tokens/email, mark `sessionExpired`, increment a session key to remount protected content, and redirect to `/login` with reason `expired`; show an explicit `Session expired` alert on login. Never write tokens to browser storage. Keep 403/404/422 as normal errors. |
| A4 | Medium | **Logout does not clear/isolate private page state or guarantee safe browser back.** `signOut` clears Cognito tokens and `userEmail`, but page-level in-memory state (loaded recommendations/practice previews, expanded rows, filters) is not explicitly isolated by session; redirect uses push navigation, and without route guard browser Back can re-render protected UI if state says authenticated. | `frontend/src/auth/AuthContext.tsx` lines 30–34; `frontend/src/layouts/AppShell.tsx` line 132; `frontend/src/hooks/useAsync.ts` (state lives in page components); `frontend/src/pages/RecommendationsPage.tsx` (expanded/compare/practice caches). | Use replace navigation on logout; key protected outlet by session version so page state is discarded on login/logout/expiry; document that the app has no persistent private API cache; ensure only non-sensitive sidebar layout preference uses `localStorage` (already the sole non-auth storage use). Add tests for safe back behavior/blocked protected route after logout and clear of email/private state. |
| A5 | Low | **Inconsistent local-mode copy across shell/login.** `AppShell` says `Local mode`; `LoginPage` says "Public planning pages remain available" even in a production build where auth is required but unconfigured; shell labels are plain text with no clear no-account statement. | `frontend/src/layouts/AppShell.tsx` lines 137–141; `frontend/src/pages/LoginPage.tsx` lines 47–53, 100–103; `frontend/src/auth/config.ts` lines 21–25. | Distinguish three explicit states everywhere: signed-in Cognito session, sign-in required (configured or production required), and local development mode (auth disabled/no account). In production with missing Cognito config, fail closed with a configuration error rather than claiming public pages are available. |

### 2.2 Data authenticity, partial failure & defaults

| ID | Severity | Finding | Evidence / affected files | Required remediation |
|---|---|---|---|---|
| B1 | High | **Ground detail fails completely if any auxiliary request fails.** `Promise.all([fetchGround, fetchAirQuality, fetchPracticeWindows, fetchGrounds])` followed by `fetchCompare` means an air-quality, practice-window, grounds-list, or compare failure hides the registered ground, overview, map, and navigation. | `frontend/src/pages/GroundDetailPage.tsx` lines 19–36; error state lines 62–80. | Treat `fetchGround` as the only critical request (404/error shows ground error). Use `Promise.allSettled`/isolated try-catch for air quality, practice windows, grounds/compare. Render available sections and show explicit per-section failure/unavailable states (`Air quality unavailable`, `Practice windows unavailable`, `Comparison unavailable`) with retry for the whole page. Preserve observed/forecast separation and stale warnings. |
| B2 | Medium | **Grounds list fails completely when compare fails.** `fetchGrounds` succeeds, then `await fetchCompare` throws and blanks the entire list; registered grounds are hidden by a score-service outage. | `frontend/src/pages/GroundsPage.tsx` lines 23–39. | Isolate comparison loading with `Promise.allSettled`/try-catch (as air quality already is). Render ground list with score `—`/unavailable and a page-level warning that scores are unavailable; keep sorting unavailable-scores-last behavior. |
| B3 | Medium | **Hardcoded default city `Bengaluru` in recommendations.** Initial state and empty-submit fallback submit `"Bengaluru"`, and the input placeholder suggests it. This invents a city unrelated to registered grounds and triggers an implicit request on mount. | `frontend/src/pages/RecommendationsPage.tsx` lines 23–24, 29, 128, 139. | Remove all hardcoded `Bengaluru` defaults. Start with an empty city and no automatic request; require explicit user city entry with validation and an empty state before first search. Clear previous city selection/expanded/practice state when the city changes. |
| B4 | Low | **Ground detail compare action drops context.** "Compare this ground" navigates to `/compare` without `grounds=<id>`; Compare page currently ignores a single selected id and falls back to all grounds, so the clicked ground is not prioritized. | `frontend/src/pages/GroundDetailPage.tsx` line 293; `frontend/src/pages/ComparePage.tsx` lines 14–20. | Link to `/compare?grounds=${ground.ground_id}` and, in Compare page, when exactly one valid requested id is supplied, seed comparison with that ground followed by other registered grounds up to 10. Preserve existing behavior for zero or 2+ requested ids. |
| B5 | Low | **Unused synthetic data fixture `data/demo.ts`.** It contains explicitly labelled synthetic/mock values and is not imported anywhere in production or tests. It is safe today but could be mistakenly imported later. | `frontend/src/data/demo.ts`; no references found outside the file. | Keep as documented synthetic fixture (do not delete useful layout-review data), explicitly mark it as non-production/test-only in documentation/report; do not import it in production paths. No environmental values are displayed from it. |
| B6 | Low | **Landing demo preview is synthetic.** It displays illustrative ground/score/air-quality examples. However, it is explicitly labelled `Demo data` and `Illustrative synthetic demo only`, and covered by existing landing tests. | `frontend/src/pages/LandingPage.tsx`; `frontend/src/components/ui/DemoBadge.tsx`; `frontend/src/test/landingPage.test.tsx`. | No production change needed; preserve explicit demo labels and never reuse those values on operational pages. |

### 2.3 Usability, hierarchy, clickable affordances & dead controls

| ID | Severity | Finding | Evidence / affected files | Required remediation |
|---|---|---|---|---|
| C1 | Medium | **Dead/unreachable `GroundsPage` detail panel state.** `selected` state is initialised `null`; `setSelected` is only called with `null` in the panel close button and never selects anything. The panel (including duplicated map iframe and fields) can never render. | `frontend/src/pages/GroundsPage.tsx` lines 50, 96, 311–367. | Remove the unreachable `selected` state and dead panel entirely (dedicated `GroundDetailPage` is the single detail destination). Keep filter/sort state and tests intact. |
| C2 | Medium | **Dashboard KPI cards look like panels but are informational only.** Ground Intelligence Score, Observed CPCB AQI, Modelled forecast, and Practice opportunities display values without direct navigation; only the score card has a small text link. Ground cards also rely on small text links rather than clear card-level navigation. | `frontend/src/pages/DashboardPage.tsx` lines 334–432; `frontend/src/pages/GroundsPage.tsx` lines 251–305. | Make KPI cards actionable via semantic links: score → `/grounds/{id}`, observed/forecast → `/air-quality?ground={id}`, practice opportunities → `/practice-windows?ground={id}` (generic routes when no focus ground). Use one stretched-link visual affordance per card, keyboard focus ring, hover/focus-within styling, and no nested interactive elements. Make ground cards whole-card navigable through a single stretched semantic detail link with accessible name, plus a separate `Compare` link with correct context; add focus-visible styles. |
| C3 | Medium | **Dashboard is overlong and duplicates information.** It repeats trust/observed/forecast metadata in multiple cards, repeats quick actions in header and bottom card, has both "Ground intelligence shortlist" and "Smart recommendation explanation" plus separate chart, notification summary, and backend health sections. Priority content (current conditions, score, freshness, recommended windows, warnings, quick actions) is diluted. | `frontend/src/pages/DashboardPage.tsx` lines 303–861 (≈560 JSX lines including duplicated trust/notification/explanation/actions). | Reorganise/simplify: header with mode/time/primary actions; four actionable KPI cards; consolidated warnings/errors + environmental focus; best window + timeline; ranking shortlist + quick actions; ranking chart; single compact data-freshness/trust + backend-status section. Remove duplicate "Smart recommendation explanation" and "Notification summary" cards (covered by shortlist and notifications quick action), while preserving every Phase 6.3 authenticity label, source/timestamp metadata, observable test intent, and accessibility landmark/live region. |
| C4 | Low | **Some navigation controls use inconsistent focus/name patterns.** Sidebar/mobile links already have good focus styles and drawer trap; account controls do not exist. Ground card title text is not a link; compare link is ambiguous across multiple cards. | `frontend/src/layouts/AppShell.tsx`; `frontend/src/pages/GroundsPage.tsx`. | Account menu trigger/panel with visible focus styles and keyboard handling; ground card link includes ground name in accessible name; compare link includes `aria-label` or nearby context and carries ground id. |

### 2.4 Preserved prior behavior / regression guardrails

| ID | Severity | Verified existing behavior to preserve | Affected tests/files |
|---|---|---|---|
| P1 | Guardrail | Observed CPCB AQI and modelled forecast are never mixed; missing observed/forecast remains `—`/`Unavailable`/explicit copy, never `0`; stale forecast warnings include source/freshness/timestamp. | `dashboardPage.test.tsx`, `groundDetailPage.test.tsx`, `airQualityPage.test.tsx`, `comparePage.test.tsx` |
| P2 | Guardrail | Phase 6.2 practice sessions workflows: IST alignment, `:00`/`:30` planning slots, validation, replan conflict recovery, request race protection, remaining sessions; deterministic/rule-based wording. | `practiceSessionsPage.test.tsx`, `practiceWindowsPage.test.tsx` |
| P3 | Guardrail | Cognito in-memory tokens only; no `localStorage`/`sessionStorage` tokens; no password/token logging; refresh expiry. | `cognitoSecurity.test.ts`, `apiClient.test.ts` |
| P4 | Guardrail | No backend/infrastructure/dependency edits; backend authorization remains enforcement point; no Phase 6.4 work. | repository status/diff checks |

---

## 3. UI metric → API → backend source → real/mock status → action

This table traces every production UI value back to its API/backend source. Mock status is determined by the backend `meta.data_mode` and any explicit payload flags (e.g. `is_mock`), not by frontend fallback values.

| UI value / surface | Frontend component | API module / endpoint | Backend route / source | Real vs mock status | Current handling & Phase 6.3.1 action |
|---|---|---|---|---|---|
| Backend health/status/data mode/forecast provider | Dashboard "Backend connection"; mode text across pages | `fetchHealth()` → `GET /health` | `backend/app/api/routes.py` (`/health`) → runtime config/container | Real runtime status; `data_mode`/`mock_mode` reported by backend | Displayed as backend status, separate from environmental freshness. Keep compact in combined freshness/system card; preserve `ok` / `Backend unavailable`. |
| Registered grounds list | Dashboard, Grounds, Ground detail actions, Notifications, Practice windows, Practice sessions, Compare | `fetchGrounds(city?)` → `GET /grounds` | `routes.py` `list_grounds` → ground repository (DynamoDB or memory repository in local/mock) | Real registered records when backed by DynamoDB; mock/local sample data when backend runs memory/mock mode (`data_mode` indicates) | Displayed with city/address/id; empty state explicitly avoids fabricating city. No change to contract. |
| Ground overview, coordinates, station | Ground detail, Grounds cards | `fetchGround(id)` → `GET /grounds/{id}`; grounds list for cards | `routes.py` `get_ground` / ground repository | Registered data; coordinates/station may be absent | Missing coordinates show `Unavailable`; no map iframe. Keep. Isolate from auxiliary failures. |
| Observed CPCB AQI (value, station, age, status, source, timestamp, mock flag) | Dashboard observed KPI/trust, Ground detail "Observed CPCB AQI", Air quality page, Compare column, Grounds cards | `fetchAirQuality(id)` → `GET /air-quality/{id}` | `routes.py` `get_air_quality` → intelligence/air-quality service → ingested CPCB observation or explicit mock provider | Observed CPCB scale data; may be live/ingested or explicitly synthetic (`is_mock`/`data_mode: mock`); unavailable is represented as `available:false, record:null` | Never treated as zero; shown separately from forecast; `is_mock` warning on ground detail; source/age/status displayed. Keep and add partial-failure coverage. |
| Modelled forecast (slot count, source, fetched/age/status, stale) | Dashboard forecast KPI/trust, Ground detail, Air quality page, Grounds cards | `fetchAirQuality(id)` (same response) | `routes.py` `get_air_quality` → Open-Meteo provider or mock provider | Modelled regional forecast, **never observed AQI**; may be stale/unavailable | Stale warning + source/fetched timestamp; unavailable explicit. Keep. |
| Ground Intelligence Score / rank / confidence / forecast-only / limitations | Dashboard score KPI/chart/shortlist, Ground detail, Grounds cards, Compare, Recommendations | `fetchCompare(ids)` → `GET /grounds/compare?ground_ids=...`; `fetchRecommendations(city)` → `GET /recommendations?city=...` | `routes.py` `compare_grounds` / `get_recommendations` → intelligence/recommendations service using confidence engine | Deterministic rule-based comparative score (not ML, not medical); availability may be false/score null | Missing score shows `—`/`Not available`/`Unavailable`; unavailable sorted last; never zero. Keep. Add compare-failure isolation on GroundsPage and ground detail. |
| Practice windows (best windows, hourly timeline/scores, confidence, warnings, coverage) | Dashboard best window/timeline, Practice windows page, Recommendations expand, Ground detail preview | `fetchPracticeWindows(id, params)` → `GET /practice-windows/{id}`; recommendations may nest `best_window` | `routes.py` `get_practice_windows` / `get_recommendations` → practice-window service on forecast slots | Derived from modelled forecast slots; unavailable/stale/partial slots explicit | IST formatting, `:00`/`:30` alignment, missing slots not zero, low-confidence timeline styling preserved. Add ground detail partial-failure state; dashboard simplified without dropping timeline/coverage/test hooks. |
| City recommendations (ranked grounds, best window, explanation, limitations) | Recommendations page; Dashboard shortlist | `fetchRecommendations(city)` → `GET /recommendations?city=...` | `routes.py` `get_recommendations` → intelligence service | Comparative planning output; may be empty; never a safety rating | **Issue:** hardcoded Bengaluru default and auto-request. Remove default; require user-entered city; no request/empty prompt until submitted. Keep explanation/limitations/verification fields. |
| Practice session list, recommendations, create, replan, history | Practice sessions page | `fetchPracticeSessions`, `fetchPracticeSessionRecommendations`, `createPracticeSession`, `evaluatePracticeSessionReplan`, `confirmPracticeSessionReplan`, `fetchPracticeSessionReplanHistory` | `routes.py` practice-session endpoints → practice-session service/repository | Real user-owned sessions when auth required; local owner fallback in local dev | No changes to workflows/contracts; preserve Phase 6.2 tests and auth requirements. |
| Notification subscribe/unsubscribe + status | Notifications page | `subscribeNotifications` (`POST /notifications/subscribe`), `unsubscribeNotifications` (`DELETE /notifications/subscribe/{id}`) | `routes.py` notification endpoints → notification/SNS service | Subscription lifecycle state; SNS confirmation required | No changes; auth-required behavior preserved. |
| Login/session user email | Login page, AppShell account menu | Direct Cognito `InitiateAuth` (`USER_PASSWORD_AUTH`), in-memory tokens | Amazon Cognito (not backend API); backend verifies JWT | Real Cognito session only when configured; local mode has no account | Never persist tokens; add account menu, protected routes, expiry/401 handling, local-mode no-account copy, session-expired message, post-login redirect to intended route. |
| Landing illustrative demo values | Landing page only | None (local illustrative constants inside page) | Synthetic illustrative content | Explicitly labelled `Demo data` / `Illustrative synthetic demo only`; not operational | Preserve labels; do not reuse on production/data pages. `data/demo.ts` remains unreferenced synthetic fixture. |

---

## 4. Proposed Phase 6.3.1 implementation plan

1. **Auth/session foundation**
   - Extend `AuthContext` with `isRequired`, `sessionExpired`, `sessionKey`, proactive expiry check (interval + focus/visibility + unauthorized callback), and session reset that discards page state by keying the protected outlet.
   - Add `setUnauthorizedHandler` in `api/client.ts`; call on HTTP 401 only.
   - Add `ProtectedRoute` in `routes/index.tsx`; protect all app routes except `/` and `/login`; redirect to `/login` with `replace` and safe `from`; allow local-dev unconfigured mode while clearly showing local mode.
   - Update `LoginPage`: local-mode message with no fake account; production-required-without-config fail-closed error; session-expired alert; navigate back to safe `from` or `/dashboard`.
   - Add accessible `AccountMenu` component (desktop sidebar + mobile surfaces): signed-in email, mode status, Sign out; local mode states no account; keyboard/escape/outside-click/focus handling.
   - Update `AppShell` to use `AccountMenu`, replace logout navigation with `replace`, keep mobile drawer focus trap/landmarks.

2. **Data resilience and authenticity**
   - `GroundDetailPage`: critical ground fetch only; `succeeded`/isolated auxiliary fetches; per-section unavailable/error states; compare link with ground id; stale/observed behavior preserved.
   - `GroundsPage`: isolate compare failure; show list + warning; remove dead `selected` state/panel; improve card semantics/navigation accessibility.
   - `ComparePage`: seed a single requested ground plus remaining grounds; preserve 0/2+ selection behavior.
   - `RecommendationsPage`: remove `Bengaluru` hardcoding and auto-fetch; explicit city entry/validation/empty state; reset city-scoped state; keep all explanation/compare/practice behaviors.

3. **Dashboard hierarchy & interaction**
   - Reorganise into clear priority order; make four KPI cards actionable links with stretched-link semantics/focus rings; combine/trim redundant trust/notification/explanation sections while keeping all source, timestamp, freshness, confidence, stale/unavailable, accessibility, and error-state metadata tests require.

4. **Tests and verification**
   - Update only tests whose selectors/expectations intentionally change (account menu, protected routes, compare href, recommendations explicit city, dashboard card links/labels).
   - Add focused Phase 6.3.1 tests: account menu open/close/sign-out/clear; local-mode no fake account; protected route redirect + post-login return + safe back behavior; expired session/401 handling; ground detail partial failures; grounds compare partial failure; no dead controls; recommendations no default/fetch until submit; dashboard KPI link navigation; ground card navigation; compare single-ground seeding.
   - Run `npm run test:run`, `npm run lint`, `npm run build` in `frontend/`; confirm no backend/infrastructure/package diffs.
   - Write `PHASE_6_3_1_IMPLEMENTATION_REPORT.md` and `PHASE_6_3_1_CODE_REVIEW.md`.

---

## 5. Constraints and non-goals

- Do **not** modify backend production code, API contracts, DynamoDB schema, Cognito configuration, notifications/SNS behavior, or `backend/infrastructure/template.yaml`.
- Do **not** access AWS, deploy, add dependencies, fabricate data, or start Phase 6.4.
- Do **not** delete/weaken existing tests or modify the known broken Phase 6.1 backend test. Intentional selector updates for newly required UI (account menu, protected routes, explicit recommendation city, actionable KPI/ground links) are allowed and will be documented.
- Preserve local auth-disabled mode behavior without inventing an account; preserve Cognito/backend authorization enforcement.
- Preserve Phase 6.1/6.2/6.3 behavior: IST and slot alignment, practice-session replan race/conflict flows, observed/forecast separation, unavailable-never-zero, stale warnings, focus/drawer accessibility.

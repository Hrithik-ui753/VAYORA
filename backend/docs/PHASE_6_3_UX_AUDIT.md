# Phase 6.3 — Frontend UX, Accessibility & Product Polish Audit

**Project:** VAYORA (Clear Air Window)  
**Date:** 2026-12-17  
**Scope:** Read-only audit of the React/Vite frontend before Phase 6.3 implementation. No backend logic, API contract, Cognito authentication/authorization, DynamoDB repository/schema, `backend/infrastructure/template.yaml`, or AWS resource was changed for this audit.

**Inputs reviewed:** complete `frontend/src` tree, `frontend/package.json`, `frontend/index.html`, root `README.md`, `backend/docs/PHASE_6_0_PROJECT_AUDIT.md`, `PHASE_6_1_IMPLEMENTATION_REPORT.md`, `PHASE_6_2_IMPLEMENTATION_REPORT.md`, and `PHASE_6_2_FINAL_VERIFICATION.md`. Existing frontend baseline verified locally: **76 tests passed (12 files)**, lint clean.

**Preserved VAYORA identity and patterns:** dark ink/nav with green accent, white panel cards on `#f6f7f9` surface, Instrument Serif display headings, Inter body text, tabular numerals, `Card`/`CardHeader`, `Button`, `Badge`, `Input`, `EmptyState`, Tailwind design tokens in `src/index.css`, lazy-loaded routes, and the sidebar/mobile-drawer `AppShell`.

**Phase 6.2 fixes explicitly preserved:** fixed IST formatting helpers in `src/utils/format.ts`; `:00`/`:30` IST start-time alignment with `step={1800}` and pre-submit validation; backend `PLANNED_START_NOT_ALIGNED` handling; replan conflict recovery that clears stale panels, refreshes sessions and requires fresh evaluation; `replanRequestId` out-of-order response guard; and `isAuthRequired()` owner-scoped request gating.

---

## 1. Executive summary

The frontend is functional, responsive in broad layout terms, and already has loading/error/empty-state components, typed API helpers, accessible labels on many controls, focus-visible styling, a mobile navigation drawer with Escape handling, and strong Phase 6.2 session/replan behavior. The main Phase 6.3 gaps are product hierarchy and communication rather than missing pages:

1. The dashboard does not clearly present the Ground Intelligence Score, the specific ground whose environmental readings are shown, or source/freshness metadata for observed versus modelled data.
2. Accessibility has several concrete gaps: collapsed sidebar links lose accessible names, the mobile drawer has no focus management/dialog semantics, there is no skip link, some status/error messages are not announced, and chart/timeline status can rely on color alone.
3. States are inconsistent between pages (plain text vs skeletons, unlabelled loading, missing retries, unformatted toast-like errors), and the air-quality chart uses browser-local time instead of IST.
4. Mobile tables/charts need safer overflow behavior and charts/timelines need non-color cues and text alternatives.
5. Onboarding explains the general product but not concretely what the Ground Intelligence Score is, how practice windows are ranked, why confidence/freshness matter, or that scoring is deterministic rule-based logic rather than a trained ML model.
6. The landing preview labels a time in UTC while the product's planning/display convention is IST.

---

## 2. Findings, priorities, affected files and proposed changes

| ID | Priority | Finding (evidence in current code) | Affected files | Proposed change |
| --- | --- | --- | --- | --- |
| UX-01 | P1 | Dashboard's top KPI row has no Ground Intelligence Score card; score appears only in the ranking chart/shortlist and best-window card. Environmental cards do not identify the evaluated ground and show limited source/fetched metadata. | `frontend/src/pages/DashboardPage.tsx` | Add a Ground Intelligence Score KPI with ground name, score/unavailable state, confidence and link to details; label environmental snapshot with the focus ground; show observed station/source/timestamp/age and forecast source/fetched/age/stale status; never substitute zero for missing data. |
| UX-02 | P1 | Dashboard fallback city is hardcoded as `"Bengaluru"` when no grounds exist, and recommendations are still requested for that fallback. | `frontend/src/pages/DashboardPage.tsx` | Remove the production fallback; derive city from registered grounds and show a clear no-grounds empty state without inventing a city or environmental data. |
| UX-03 | P1 | Dashboard has quick actions to grounds/compare/air quality/windows/recommendations/notifications, but no direct practice-session action and no prominent compare/plan shortcut near the title. | `frontend/src/pages/DashboardPage.tsx`, `frontend/src/pages/LandingPage.tsx` | Add prominent links to Compare grounds and Plan practice session on the dashboard; add Practice sessions to quick actions; add a plan-session CTA on the landing page. |
| UX-04 | P1 | Missing/stale environmental data is partly shown as text, but stale forecast data and unavailable observed data have no prominent warning treatment on the dashboard. | `frontend/src/pages/DashboardPage.tsx`, `frontend/src/pages/GroundDetailPage.tsx`, `frontend/src/pages/AirQualityPage.tsx` | Add explicit textual status badges and warning notices for unavailable/stale observed or forecast data; keep missing values as `—`/Unavailable and keep observed CPCB AQI and modelled forecasts visually and conceptually separate. |
| A11Y-01 | P1 | When the desktop sidebar is collapsed, nav links render only an `aria-hidden` icon; the remaining `title` is not a reliable accessible name. | `frontend/src/layouts/AppShell.tsx` | Add `aria-label` to nav links in collapsed state, `aria-current` via `NavLink`, and keep tooltip/title. |
| A11Y-02 | P1 | Mobile navigation drawer lacks dialog semantics, focus placement/containment, focus return, and background scroll lock; trigger has `aria-expanded` but no `aria-controls`. | `frontend/src/layouts/AppShell.tsx` | Add `aria-controls`, dialog/`aria-modal` labelling, focus the close control on open, trap Tab within the drawer, close on Escape/overlay, restore focus to the trigger, and lock body scroll while open. |
| A11Y-03 | P1 | No skip link to main content; `main` has no target id. | `frontend/src/layouts/AppShell.tsx`, `frontend/src/index.css` | Add a visible-on-focus "Skip to main content" link and `id="main-content"` on `main`. |
| A11Y-04 | P1 | Inputs use `focus:outline-none` with a low-opacity ring, weakening keyboard focus visibility; raw selects/textareas have inconsistent focus styling; duplicate select styling invites drift. | `frontend/src/components/ui/Input.tsx`, `frontend/src/components/ui/*`, all pages with raw `<select>`/`<textarea>` | Preserve the global high-contrast focus-visible outline, add a shared `Select` component with consistent styling, use shared `Textarea`, and keep visible focus rings on all controls. |
| A11Y-05 | P1 | Multiple error/status messages lack live-region roles: Notifications form/unsubscribe errors and success, Login errors, and several loading indicators are plain text. | `frontend/src/pages/NotificationsPage.tsx`, `LoginPage.tsx`, `ComparePage.tsx`, `AirQualityPage.tsx`, all loading views | Use `role="alert"` for errors, `role="status"`/`aria-live="polite"` for async successes and loading summaries, and semantic `aria-busy` on pending regions. |
| A11Y-06 | P1 | Timelines communicate low-confidence/missing status by color alone (green vs amber). Dashboard timeline has no legend at all. Practice-window timeline bars are very narrow on mobile and the legend relies on color swatches. | `frontend/src/pages/DashboardPage.tsx`, `frontend/src/pages/PracticeWindowsPage.tsx`, `frontend/src/index.css` | Add a text legend, a color-independent pattern/border cue for low-confidence/missing bars, minimum timeline width inside an overflow container, and accessible labels. |
| A11Y-07 | P1 | Compare table has no caption/`scope` attributes and can squeeze columns on small screens instead of scrolling cleanly. Unavailable scores render an empty progress bar that can look like zero. | `frontend/src/pages/ComparePage.tsx` | Add a screen-reader caption, `scope="col"` headers, `min-w` inside existing `overflow-x-auto`, render "Not available" mode for unavailable rows, and omit the score bar when score is null. |
| A11Y-08 | P2 | Recommendations expand button lacks `aria-expanded`/`aria-controls`; city input has only an aria-label and no visible label; compare/expand icons are not hidden from assistive tech. | `frontend/src/pages/RecommendationsPage.tsx` | Add `aria-expanded`/`aria-controls` with a region id, a visible linked city label, `aria-hidden` on decorative icons, and live loading/error status. |
| UX-05 | P1 | Air-quality forecast chart x-axis uses `toLocaleTimeString(undefined, ...)` (browser timezone), inconsistent with the product's fixed IST convention; unavailable forecast still renders an empty chart; air-quality error lacks a retry control. | `frontend/src/pages/AirQualityPage.tsx` | Format chart labels using centralized IST helpers (`toIstParts`), label times as IST, show an explicit empty state when forecast slots are unavailable, add retry, observed timestamp/source, freshness badge and accessible chart summary. |
| UX-06 | P1 | Practice Windows page lacks a no-grounds state, error retry on the practice-window request, and factor labels show raw keys; ground search label is not programmatically associated. | `frontend/src/pages/PracticeWindowsPage.tsx` | Add no-grounds empty state, retry action, humanized factor labels, programmatic label association, accessible loading and consistent button styling. |
| UX-07 | P2 | Grounds page has no result-count announcement after filtering, tiny clear-search target, and sort direction accessible name does not state current direction. | `frontend/src/pages/GroundsPage.tsx` | Add a polite result count, larger/clearer clear-search button, descriptive sort-direction label, accessible loading/retry, and consistent select component. |
| UX-08 | P2 | Loading views are inconsistent (plain text vs skeleton); page fallback is plain "Loading..."; retry controls are sometimes bare text links. | `frontend/src/components/ui/*`, all pages | Add shared `LoadingState` / semantic loading summaries, use `Button` for retries, and keep skeleton containers `aria-hidden` with a screen-reader status. |
| UX-09 | P2 | Notifications and Login lack browser autocomplete/required attributes and live-region announcements; login error is not tied to fields; dashboard/health/current-time displays use browser-local formatting rather than IST. | `frontend/src/pages/NotificationsPage.tsx`, `LoginPage.tsx`, `DashboardPage.tsx` | Add `autoComplete`, `required` where appropriate, advertised error/status regions, sign-in guidance, and fixed-IST timestamps for dashboard/current/health times. |
| UX-10 | P2 | AppShell always shows "Sign in", even when authenticated; sign-out exists in `AuthContext` but is not reachable in navigation (Phase 6.0 UX-2 follow-up). | `frontend/src/layouts/AppShell.tsx` | Use existing `useAuth()` to show signed-in identity/sign-out or sign-in link, with no change to Cognito or authorization behavior. |
| UX-11 | P2 | Landing page onboarding does not explicitly explain the Ground Intelligence Score, how practice windows are ranked, why confidence/freshness matter, or that scoring is deterministic/rule-based and not trained ML; demo preview says `UTC`. | `frontend/src/pages/LandingPage.tsx` | Add concise onboarding/explainer content for each concept, explicitly state deterministic rule-based scoring and planning-aid limitations, and label preview time in IST as illustrative demo data. |
| UX-12 | P2 | ErrorBoundary uses hardcoded slate/emerald colors instead of VAYORA tokens and has no focus-visible classes; fallback does not expose an alert role. | `frontend/src/components/ErrorBoundary.tsx` | Restyle with existing tokens, add focus-visible classes and `role="alert"` while keeping tests and safe generic messaging. |
| UX-13 | P2 | PracticeSessions replan panel is not identified as a labelled region; raw textarea styling is inconsistent; small touch targets exist on `sm` buttons and icon-only controls. | `frontend/src/pages/PracticeSessionsPage.tsx`, `frontend/src/components/ui/Button.tsx` | Add a labelled replan region, shared `Textarea`/`Select`, slightly larger small-button target, and preserve all Phase 6.2 conflict/race/alignment/IST behavior. |
| UX-14 | P3 | Auth expiry feedback exists only as generic 401 wording inside forms/pages; no proactive UI sync when in-memory token expires. | `frontend/src/pages/PracticeSessionsPage.tsx`, `NotificationsPage.tsx`, `LoginPage.tsx` | Keep existing 401 handling and make the message clearly mention sign-in/expiry without changing auth contracts; document proactive token-expiry sync as a future hardening item if not needed for this phase. |
| UX-15 | P3 | Long IDs/emails can wrap awkwardly in narrow cards; tables/charts need explicit overflow wrappers. | `frontend/src/pages/*`, `frontend/src/index.css` | Add safe wrapping for long technical values and verify all tables/charts remain within card overflow containers. |

---

## 3. What should not change

- Do not alter API request/response shapes, endpoint paths, auth-required semantics, backend validation, or DynamoDB behavior.
- Do not change `backend/infrastructure/template.yaml`, deploy, or call AWS/live services.
- Do not replace the deterministic heuristic scoring/confidence engines with claims of trained ML or statistical probability.
- Do not blend observed CPCB AQI and modelled forecasts into one scale or show missing values as zero.
- Do not remove the existing Phase 6.2 planner/replanner workflow, conflict recovery, request-ID guard, aligned-start validation, or IST helpers.
- Do not weaken or delete existing tests; add focused tests for new behavior.

---

## 4. Proposed implementation order

1. Shared accessible primitives and tokens (`Button`, `Input`, `Select`, `LoadingState`, `ErrorBoundary`, CSS pattern classes).
2. AppShell navigation/accessibility and authenticated navigation UX.
3. Dashboard information hierarchy, trust/freshness communication and warnings.
4. Air quality, practice windows, compare, grounds, ground detail, recommendations, notifications, login and landing polish.
5. Practice-session accessibility refinements without changing backend contract or Phase 6.2 logic.
6. Tests, lint, production build, implementation report, and independent code review.

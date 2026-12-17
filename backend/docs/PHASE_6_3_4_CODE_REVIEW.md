# Phase 6.3.4 — Code Review

**Project:** VAYORA (Clear Air Window)  
**Date:** 2026-12-17  
**Review type:** Post-implementation review pass, performed separately from the implementation edits and before final validation.  
**Scope reviewed:** Phase 6.3.4 frontend changes only — historical types, API function, hook, provenance badge, historical utils/charts/section, practice context card, page integrations, fixtures/tests.

---

## 1. Verdict

**Approved — no open critical or high-priority issues.**  
Critical/high issues found during the review were resolved before the final validation run. Remaining items are documented limitations or low-priority test/design notes.

---

## 2. Findings and resolutions

| # | Severity | Area | Finding | Resolution | Status |
|---|---|---|---|---|---|
| 1 | High | `useHistoricalConditions` | The hook marked the new request key as current synchronously when the effect started. While the request was still pending, `loading` became false and `data` null, briefly showing an "unavailable" UI instead of loading. This also weakened loading semantics during ground/horizon switches. | Replaced state with an explicit request lifecycle (`loading`/`success`/`error`). Loading is now derived from key mismatch or pending status; only resolved/rejected responses set the key. Added tests for initial loading and loading during ground switch. | Resolved |
| 2 | High | Practice context | The heat context item could be built from a `indeterminate` heat level combined with a zero hot-day streak even when forecast/historical heat evidence was unavailable, presenting experimental context when data was missing. | Gated heat context on available heat evidence (expected practice period, previous 24h, forecast conditions or evaluated streak days) and accepted only valid low/moderate/high levels. Added an unavailable-heat test assertion. | Resolved |
| 3 | Medium | Chart tooltips | Aggregate chart tooltips identified only the relative window label and values; they lacked explicit analysis period ranges. | Observed AQI tooltip and sr-only list now show trend window `start → end` from the API trend window. Rainfall tooltip shows period from `historical_data.windows` when available. No fields were invented: rainfall windows in the API do not expose start/end themselves, so the coverage-window metadata is used only as a lookup. | Resolved |
| 4 | Medium | Forecast timeline | If forecast slots existed but only some matched the generated hourly grid, the timeline generator could drop valid off-grid slots from the chart. | Changed grid acceptance to require all unique slot timestamps to match the generated positions; otherwise fallback preserves the sorted provided slots without inventing data. Missing positions remain gaps. | Resolved |
| 5 | Low | Lint / React effect | Synchronous `setState` inside `useEffect` produced an `oxlint` `react(set-state-in-effect)` warning. | Removed synchronous state writes from the effect; state is only updated asynchronously by request resolution/rejection and derived during render. Lint now reports 0 warnings/0 errors. | Resolved |
| 6 | Low | Audit naming | Audit plan mentioned a `HistoricalPracticeContext` component; implementation uses `PracticeContextCard`. | Documented the naming in the implementation report; component behaviour matches the planned context surface. | Documented |
| 7 | Low | Existing tests | New section introduced duplicate exact text for "Unavailable", "Observed CPCB AQI", and "Modelled forecast", making some old unscoped selectors ambiguous. | Scoped the Coordinates assertion and changed card-title assertions to heading roles; added historical integration tests rather than weakening original checks. | Resolved |
| 8 | Info | Backend contract | Frontend audit needed to confirm no contract defect existed. | Endpoint, response fields and envelopes matched the audited schema. No backend correction was required; no backend application files were modified. | Verified |

---

## 3. Contract and data-integrity review

- **Existing API client reused:** `fetchHistoricalConditions` calls `apiRequest`; authentication/error conventions unchanged.
- **No invented fields:** All displayed fields are present in the audited backend schema. Optional chaining and `finiteNumber` guard partial/invalid payloads. Aggregate tooltip periods come from actual `historical_data.windows` or trend window fields.
- **Observed vs forecast separation:** Observed CPCB AQI and modelled forecast pollutant concentrations are in separate table rows/cards and never combined in a chart or average. Rainfall/wind/heating history are labelled modelled forecast history. Forecast chart is labelled modelled forecast.
- **Missing/invalid data:** `NaN`, `Infinity`, non-numeric strings and null/undefined values format as Unavailable; unavailable values are not converted to zero; wind direction missing is never `0°`; partial rainfall is not zero-filled.
- **Ground moisture honesty:** Actual ground moisture shows Not measured when unmeasured; irrigation metadata is labelled reported and not a measurement; regional humidity does not claim ground wetness.
- **Heat honesty:** Official heat index is shown as Not calculated; heat persistence is labelled experimental screening, not WBHT/WBGT/medical or safety advice.
- **Stale responses:** The hook active guard and request key prevent old ground/horizon responses from rendering after a switch or manual refresh.

---

## 4. Scoring and ranking integrity review

- `PracticeWindowsPage.tsx` change is limited to importing and rendering `PracticeContextCard`; no scoring, ranking, weighting, confidence or rejection code was touched.
- `GroundDetailPage.tsx` change is limited to importing/rendering `HistoricalConditionsSection` and adding an anchor link.
- Historical values are not passed to `PracticeWindows` scoring or recommendation functions.
- Practice context card explicitly states historical indicators do not change score, ranking, weights or confidence and are context only.
- Existing integration test verifies practice-window results still render unchanged alongside historical context.

---

## 5. Security and privacy review

- No new dependencies, API clients, endpoints, auth changes, storage or AWS configuration.
- No tokens or credentials logged or rendered.
- No `dangerouslySetInnerHTML` or unsanitised HTML injection.
- External link behaviour unchanged; historical section uses React text rendering.
- Loading/error/retry states keep error messages non-sensitive and consistent with existing client conventions.

---

## 6. Accessibility and UX review

- Section is a labelled region; headings form a clear hierarchy.
- Tables have captions and scoped headers; responsive horizontal overflow is provided.
- Charts have `role="img"` descriptive labels plus screen-reader-only value lists; forecast chart preserves gaps with `connectNulls={false}`.
- Loading state uses polite live region; skeleton is hidden from assistive tech.
- Retry/refresh buttons have accessible names and existing focus-visible styles.
- Native details/summary provides keyboard-operable expandable explanations.
- Tests cover keyboard details toggle, refresh, retry, chart roles/labels, sr-only lists, and responsive overflow classes.

---

## 7. Test review

- New tests cover the required scenarios: success, missing data, partial response, invalid values, API error mapping, loading, retry, stale ground switching, observed vs forecast separation, rainfall presentation, heat persistence, wind direction formatting, previous-night conditions, chart empty states, responsive layout assertions, accessibility/keyboard, and practice context card behaviour.
- Tests mock the existing API module entry point (`fetchHistoricalConditions`) rather than reaching the network, matching existing project test conventions.
- Tests do not assert fake environmental data or UI claims beyond the fixture; they assert unavailable states and separation explicitly.

---

## 8. Remaining limitations

- Backend provides no hourly observed weather/AQI series, so charts present supported aggregates and forecast hourly data only; documented in the implementation report and UI labels.
- Live browser visual review and device breakpoint checks were not performed; responsive verification is limited to DOM/class assertions in jsdom.
- Pre-existing broken backend test `backend/tests/test_dynamodb_history_filter_pagination.py` remains untouched as required.
- No backend contract corrections were needed, so no backend regression risk beyond the already existing uncommitted prior-phase work was introduced by this phase.

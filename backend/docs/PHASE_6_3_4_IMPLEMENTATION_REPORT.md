# Phase 6.3.4 — Historical Environmental Intelligence: Frontend Implementation Report

**Project:** VAYORA (Clear Air Window)  
**Date:** 2026-12-17  
**Scope:** Integrate the existing `GET /historical-conditions/{ground_id}?practice_horizon_hours=24` API into the React frontend, present historical environmental intelligence transparently, add practice-window context, and validate the result.  
**Phase discipline:** Audit first, implement second, test third, review last. No deployment, AWS/CloudFormation/SAM/Cognito/DynamoDB changes, scoring/ranking/weight/confidence changes, new dependencies, backend API contract changes, staging, commits, deletions, or Phase 6.4 work.

---

## 1. Summary

The frontend now consumes the existing historical environmental conditions endpoint through the existing API client and displays a dedicated **Historical environmental intelligence** section on ground details plus a compact **Historical environmental context** card on the practice-windows page. Observed CPCB AQI, modelled forecast history, current forecast weather, calculated indicators and experimental heuristics remain visibly separate. Missing, partial, invalid and unavailable data are shown honestly and never zero-filled or invented. Historical indicators are explanatory only and do not affect any score, ranking, weight, confidence calculation or practice-window rejection.

No backend API contract correction was required. No backend application files were changed in Phase 6.3.4.

---

## 2. Files changed

### Frontend source

| File | Change |
|---|---|
| `frontend/src/types/index.ts` | Added typed historical-conditions response interfaces matching the audited backend response, including coverage windows, AQI trends, dew/ground moisture context, wind/cloud windows, heat persistence, practice impact, data quality and provenance. |
| `frontend/src/api/index.ts` | Added `fetchHistoricalConditions(groundId, practiceHorizonHours = 24)` using the existing `apiRequest` client, encoded ground id and `practice_horizon_hours` query parameter. |
| `frontend/src/hooks/useHistoricalConditions.ts` | Added a dedicated hook with request-key and active guards for stale-response protection, loading/error/reload state, and 401/403/404/429/5xx error mapping through `historicalErrorInfo`. |
| `frontend/src/components/ui/ProvenanceBadge.tsx` | Added reusable trust labels: Observed data, Modelled forecast, Calculated indicator, Experimental estimate, Unavailable, Insufficient historical coverage. |
| `frontend/src/components/historical/historicalUtils.ts` | Added safe formatting and chart-data helpers: finite-number checks, metric/coverage/timestamp formatting, wind direction and transport formatting, trend labels, rainfall/AQI aggregate rows, forecast timeline gap preservation, and practice-context explanations. |
| `frontend/src/components/historical/HistoricalCharts.tsx` | Added three responsive Recharts charts: modelled forecast-history rainfall by overlapping rolling window, observed CPCB AQI trend summary (calculated from observations), and upcoming forecast temperature/dew-point line chart with gaps preserved (`connectNulls={false}`). |
| `frontend/src/components/historical/HistoricalConditionsSection.tsx` | Added the full ground-details historical section covering groups A–E, coverage/provenance, confidence limitations, expandable technical notes, separate dew/moisture outputs, and an experimental practice-impact outlook. |
| `frontend/src/components/historical/PracticeContextCard.tsx` | Added the compact practice-window historical context card with explanatory indicators, provenance badges, error/retry state, and a link to the full historical section. |
| `frontend/src/pages/GroundDetailPage.tsx` | Rendered `HistoricalConditionsSection` for the selected ground and added a **View historical conditions** anchor link (`#historical-conditions`). |
| `frontend/src/pages/PracticeWindowsPage.tsx` | Rendered `PracticeContextCard` using the selected ground and existing horizon value. No scoring, ranking, weighting, confidence or rejection logic was changed. |

### Frontend tests and fixtures

| File | Change |
|---|---|
| `frontend/src/test/fixtures.ts` | Added a realistic `makeHistoricalConditions` fixture and smaller historical fixture builders matching the audited schema. |
| `frontend/src/test/groundDetailPage.test.tsx` | Added `fetchHistoricalConditions` mock, updated ambiguous text assertions for the new section, and added an integration test for the historical section and anchor link. |
| `frontend/src/test/practiceWindowsPage.test.tsx` | Added `fetchHistoricalConditions` mock and an integration test confirming historical context displays without changing practice-window scores/behaviour. |
| `frontend/src/test/historicalConditions.test.tsx` | Added 14 targeted tests covering utilities, all five groups, provenance, charts, loading, errors, retry, missing/partial/invalid data, stale ground responses, keyboard/details/refresh, accessibility/responsive classes, and practice context. |

### Documentation

| File | Change |
|---|---|
| `backend/docs/PHASE_6_3_4_FRONTEND_AUDIT.md` | Read-only frontend and backend response audit completed before implementation. |
| `backend/docs/PHASE_6_3_4_IMPLEMENTATION_REPORT.md` | This implementation report. |
| `backend/docs/PHASE_6_3_4_CODE_REVIEW.md` | Post-implementation code review and resolution record. |
| `backend/docs/PHASE_6_3_4_VALIDATION_REPORT.md` | Validation commands, results and limitations. |

The audit plan referred to a `HistoricalPracticeContext` card; the delivered component is named `PracticeContextCard` and is functionally the same compact context surface.

---

## 3. API integration

- **Endpoint:** `GET /historical-conditions/{ground_id}?practice_horizon_hours=24` via `fetchHistoricalConditions` in `frontend/src/api/index.ts`.
- **Client:** Existing `apiRequest` / `ApiSuccess<T>` conventions only. No second API client was introduced.
- **Authentication:** Same public API convention as existing air-quality and microclimate endpoints; no Cognito/auth changes.
- **Practice horizon:** `PracticeContextCard` passes the page's selected horizon (`hours`: 6/12/24/48). Ground details uses the default 24.
- **Stale-response protection:** `useHistoricalConditions` keys state by `groundId:horizon:tick`; effect cleanup marks previous requests inactive. Old responses cannot populate a new ground/horizon, and old data is not displayed while the new request is loading.
- **No duplicate requests:** Effects depend only on ground id, horizon and manual reload tick. Changing unrelated practice-window controls (window length, limit) does not refetch historical context.
- **Error handling:** `historicalErrorInfo` maps 401 (sign in), 403 (access), 404 (not found), 429 (too many requests) and 5xx (service error) to clear titles/messages; retry reloads. Practice-window errors are isolated from historical-context errors and vice versa.
- **Partial/missing responses:** Components use optional chaining, finite-number validation and explicit unavailable states. A partial response renders available sections and honest unavailable placeholders without crashing or fabricating values.
- **Backend contract corrections:** None. No backend endpoint/model/service changes were made in this phase.

---

## 4. Data fields displayed

### A. Air quality history
- Latest observed CPCB AQI, station name, observation timestamp, source, source type, age, stale flag, warnings and mock-data flag.
- CPCB PM2.5, PM10 and NO2 sub-indices shown as sub-indices (not µg/m³), missing values as unavailable, never zero.
- Observed trend table for 24h/7d: observed CPCB AQI, observed PM2.5 sub-index, observed PM10 sub-index, earlier→recent mean, change, direction classification, sample count and period range.
- Separate modelled forecast PM2.5/PM10 concentration trend table (µg/m³), clearly labelled modelled forecast and never mixed with observed AQI.
- Overall direction, persistent pollution pattern threshold/runs, sudden-change counts and notes inside an expandable details block.
- Historical wind transport direction and direction-consistency context; causation note states weather history does not prove pollution cause.
- Observed data coverage by 24h/3d/7d/14d/30d windows, missing intervals, deduplicated snapshot counts and freshness.

### B. Rainfall history
- Previous 24h, 3d and 7d accumulation in mm from modelled forecast history (not observed rainfall).
- Availability, complete/partial coverage, coverage ratio/hours, sources, mock flag and warnings per window.
- Explicit note that 24h/3d/7d windows overlap and must not be added together.
- Bar chart with partial bars visually distinguished and no bar rendered for unavailable values.

### C. Wind and cloud conditions
- Previous 24h and 7d average wind speed, maximum hourly wind speed (explicitly not a gust measurement), cloud cover mean/max, wind-from direction and transport-toward direction.
- Both human-readable cardinal and degree labels; missing/invalid direction displays **Unavailable**, never 0°.
- Wind/cloud coverage, direction consistency index, warnings and regional modelled-history note.

### D. Heat persistence
- Previous 24h maximum, minimum and mean temperature with coverage and warnings.
- 3d/7d temperature trends (earlier/recent mean, change, direction, coverage, min/max).
- Consecutive hot days and hot nights with thresholds, current/longest streak, hot count, complete days and excluded incomplete days.
- Expected practice-period conditions (temperature, humidity, wind, cloud, precipitation coverage, hot hours).
- Current/upcoming forecast temperature and dew point chart with missing hours as gaps.
- Heat persistence level and basis, experimental indicator labels, thresholds and ground exposure metadata in expandable details.
- Official heat index shown as **Not calculated** with note; no WBGT or measured heat-stress index claimed.

### E. Previous-night conditions and dew intelligence
- Previous local night window, overnight min/max/mean temperature, mean/max relative humidity, minimum temperature–dew point spread, coverage, warnings and modelled-history note.
- Current regional modelled forecast conditions with temperature, humidity, dew point, spread, wind, cloud, precipitation, source and timestamp.
- Previous-24h wind and cloud context.
- Three separate dew/moisture outputs: regional atmospheric dew potential, ground-specific dew susceptibility (reported metadata only, no numerical score), and actual ground moisture.
- Actual ground moisture is shown as **Not measured** when no measurement exists; reported irrigation is explicitly not a measurement; UI does not infer that the ground is wet.
- Experimental practice-impact outlook (batting, bowling, fielding, general practice) inside a collapsed details block stating it does not affect scores or rankings and is not a medical/safety guarantee.

---

## 5. Charts

All charts use the existing `recharts` dependency and existing design tokens; no new dependency was added.

| Chart | Data source | Provenance and gap handling |
|---|---|---|
| Modelled forecast rainfall by rolling window (mm) | 24h/3d/7d `recent_rainfall` windows | Labelled modelled forecast history, not observed rainfall; partial bars use a warning colour; overlapping windows noted; unavailable bars are not drawn as zero; tooltip includes window period from `historical_data.windows` where available, coverage and value. |
| Observed CPCB AQI trend summary | `air_quality_trend.trends[24h/7d].observed_cpcb_aqi` earlier/recent halves | Labelled calculated from observed CPCB AQI on Indian CPCB scale; no forecast mixing; tooltip includes trend window start/end range and values; empty state when insufficient coverage. |
| Upcoming forecast temperature and dew point | `heat_persistence.forecast_conditions.hourly` and `expected_practice_period` bounds | Labelled modelled forecast, times in IST; `connectNulls={false}` so missing hours appear as gaps; no invented hourly values; empty state when no forecast data. |

Charts include titles/headings, units on axes, role="img" descriptive labels, responsive containers, horizontal overflow wrappers for narrow screens, tooltips with time/period and values, and screen-reader-only value lists.

---

## 6. Data trust and transparency

- Every section has provenance badges and notes distinguishing observed data, modelled forecast, calculated indicators and experimental estimates.
- Coverage table and provenance card show sources, latest timestamps/fetches, stale flags, mock-data warnings, deduplication counts and missing intervals for all five windows.
- Confidence is labelled heuristic and not a probability; no misleading confidence percentages are shown.
- Experimental heuristics (trend direction, heat persistence, dew screening, practice impact) are labelled experimental/calculated, with limitations in expandable `<details>` blocks.
- No incomplete record is turned into an apparently complete trend; missing values remain `Unavailable` or `Insufficient historical coverage`.

---

## 7. Practice-window integration

- `PracticeWindowsPage` shows a compact `PracticeContextCard` below planning controls and above window results.
- Context items explain: recent rainfall may affect surface recovery; persistent hot conditions may influence practice planning; wind conditions may affect bowling and fielding; previous-night humidity may contribute to atmospheric dew potential.
- Card text states these indicators do not change practice-window score, ranking, weights or confidence and do not prove actual ground conditions.
- When historical data is missing, the card says the context is unavailable rather than inventing values.
- No changes were made to practice-window scoring, ranking, weights, confidence, suitability logic or rejection rules. Historical values are not passed into the recommendation engine. No practice window is auto-rejected.

---

## 8. Accessibility and UX

- Semantic headings and labelled region (`aria-labelledby`) for the historical section.
- Coverage table has a caption and column/row scopes; horizontal overflow for mobile.
- Charts expose `role="img"` with descriptive labels plus `sr-only` lists of values and periods.
- Loading has `role="status"` / `aria-live="polite"` and skeleton placeholders hidden from assistive tech.
- Retry/refresh buttons have clear accessible names and existing focus-visible styles.
- Technical details use native `<details>/<summary>` for keyboard interaction.
- Unknown/missing/invalid values are displayed as Unavailable, never NaN/Infinity/zero substitutes.
- Layout uses existing Card/Grid/Tailwind tokens and responsive columns/overflow wrappers; no long explanatory paragraphs in primary views.

---

## 9. Known limitations

1. **No observed weather history in the backend:** historical rainfall, wind, cloud and temperature are modelled forecast-snapshot history and are labelled accordingly. No observed-weather history chart is claimed.
2. **No hourly historical series returned:** historical charts show supported aggregate summaries; only the upcoming forecast chart is hourly. Observed CPCB AQI chart shows earlier/recent half means, not an hourly observed series.
3. **No observed rainfall total:** rainfall is modelled forecast-history precipitation; 24h/3d/7d windows overlap and are not additive.
4. **No gust field:** maximum hourly wind speed is explicitly labelled as not a gust measurement.
5. **No official heat index/WBGT:** `official_heat_index` is null; heat persistence is an experimental screening heuristic, not a measured heat-stress index.
6. **No actual ground moisture measurements:** actual ground moisture remains Not measured; reported irrigation and regional humidity do not prove ground wetness.
7. **Regional weather is provider-grid model output:** ground-to-ground differences in weather history are not invented.
8. **Frontend tests use fixtures and mocked API:** visual/browser/device verification and live frontend-to-backend end-to-end verification were not performed in this phase; responsive checks are DOM/class assertions in jsdom.
9. **Pre-existing broken backend test preserved:** `backend/tests/test_dynamodb_history_filter_pagination.py` remains untouched and uncollectable; validation used the rest of the backend suite plus the prior targeted suite.

---

## 10. Constraints confirmation

- No AWS resources, CloudFormation/SAM templates, Cognito configuration or DynamoDB schemas were changed.
- No new AWS resources or dependencies were added.
- No fake environmental data was introduced; unavailable values remain unavailable.
- No claim of actual ground moisture or a trained ML model was added.
- The deterministic recommendation engine, scoring and ranking weights were not changed.
- No deployment occurred; no files were staged or committed; Phase 6.4 was not started.
- No existing functionality or unrelated files were deleted or modified as part of this phase (the working tree already contained prior-phase uncommitted work).

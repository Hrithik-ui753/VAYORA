# Phase 2.1 Dashboard QA and Code Review

## Issues discovered

- `chartData` converted a missing score to `0` with `s.score ?? 0`.
- The timeline converted a missing hourly value to `0` with `Number.isFinite(v) ? v : 0`.
- The top score card assumed `demoScores[0]` was the highest score.
- `bestStart` and `startHour` were recalculated on every render.
- `chartData` was rebuilt on every render.
- Actual responsive viewport testing was not available in the preview tool.

## Issues fixed

- `chartData` now keeps `s.score` without converting missing values to zero.
- The timeline now marks missing hourly values as unavailable instead of zero.
- The top score card now selects the highest score from the available demo scores.
- `chartData`, `topScore`, `bestStart`, and `startHour` now use `useMemo`.
- `startHour` now falls back to `0` when the demo window date is invalid.

## Files modified

- `frontend/src/pages/DashboardPage.tsx`

## Data integrity checks

- All 24 timeline hours render.
- Missing hourly values are not converted to zero.
- Observed CPCB AQI and modelled forecast data remain separate.
- Demo data is clearly labelled.
- Scores are described as comparative planning indicators, not medical safety ratings.

## Actual viewport sizes tested

- No real mobile or tablet viewports were tested.
- The preview browser viewport remained near 440px and could not be resized.
- Desktop layout was checked through the available preview.

## Remaining limitations

- Loading, empty and error states are not implemented because the dashboard uses static demo data.
- Mobile layouts at 360px, 390px, 768px, 1024px and 1440px still need testing on a real device or a working responsive viewport tool.

## Build and lint results

- `npm run build`: passed.
- `npm run lint`: passed. 0 warnings and 0 errors.
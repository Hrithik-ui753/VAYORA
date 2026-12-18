# Phase 6.3.15 Implementation Report

## Backend services
- `EnvironmentalCoverageService`
  - `assess_ground`
  - `assess_city`
  - `compare_grounds`
- `ForecastAccuracyService`
  - `evaluate_ground`
  - `evaluate_city`
  - `evaluation_history`
  - `accuracy_by_horizon`

## Coverage model
- Forecast coverage uses stored forecast slots over a bounded horizon.
- Observed coverage is separate and does not infer missing intervals without a guaranteed cadence.
- Historical coverage is separate and reports retained forecast snapshots and observations.
- Freshness is based on provider fetch or observation timestamps and stale-after thresholds.
- Trust is reported as dimension-level statuses plus a classification.

## Accuracy model
- Matches forecast snapshot records to observation records by ground, variable, timestamp tolerance and unit compatibility.
- Preserves forecast run time separately from forecast valid time.
- Calculates MAE, RMSE, MBE and MAPE only where appropriate.
- Requires 30 matched samples before publishing metrics.
- Reports insufficient data explicitly.
- Groups results by lead-time bins where data supports it.

## APIs
- `GET /environmental-coverage/{ground_id}`
- `GET /environmental-coverage?city={city}`
- `GET /environmental-coverage/compare?ground_ids=...`
- `GET /forecast-accuracy/{ground_id}`
- `GET /forecast-accuracy?city={city}`
- `GET /forecast-accuracy/{ground_id}/history`
- `GET /forecast-accuracy/{ground_id}/by-horizon`

## Frontend
- `/environmental-coverage`
- `/forecast-accuracy`
- Navigation entries added.
- Loading, error, retry and empty states included.

## Data integrity
- No observations are fabricated.
- Missing values remain null or unavailable.
- Forecasts and observations are not mixed.
- CPCB AQI and forecast concentrations are not compared.
- MAPE is omitted for zero observed values.
- Coverage and accuracy are separate from practice-window ranking.

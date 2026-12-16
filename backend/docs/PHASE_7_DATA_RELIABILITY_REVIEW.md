# Phase 7 - Data Reliability and Forecast Intelligence Review

Project: Clear Air Window backend
Scope: `app/services/`, `app/utils/`, `tests/`

## Summary

The existing ingestion, validation, scoring and recommendation implementation was
reviewed. No architecture rewrite was needed. The current code already separates
observed CPCB AQI from modelled forecast data, rejects invalid or missing
values, handles stale data, and isolates failures per ground and per source.

- Critical issues found: 0
- High issues found: 0
- Medium issues found: 0
- Low issues found: 0
- Code changes required: 0

## Findings by area

### 1. CPCB observed data validation

Existing behavior:
- Missing values stay `None`; zero is never substituted.
- Negative, non-numeric, non-finite and out-of-range CPCB values are rejected.
- Duplicate pollutant rows are ignored.
- The newest timestamp wins for the same station.
- Stale observations are reported and excluded from scoring.
- Observed CPCB AQI (Indian scale, 0-500) stays separate from forecast values.

Severity: None.

### 2. Open-Meteo forecast validation

Existing behavior:
- Local Open-Meteo timestamps are converted to UTC.
- Missing or malformed hourly timestamps are skipped.
- Missing pollutant values stay null.
- Missing forecast hours are reported.
- Provider timeouts, rate limits and server errors are retried.
- Non-JSON and structurally invalid responses raise `ProviderError`.
- Forecast data is labelled as modelled, not ground-level measurement.

Severity: None.

### 3. Ground Intelligence Score

Existing behavior:
- Components are re-normalized when a component is unavailable.
- Stale or invalid observed data is excluded.
- Forecast and observed scales are never mixed.
- Missing data is not scored as zero.
- Scores are documented as comparative planning indicators.

Severity: None.

### 4. Practice Window Predictor

Existing behavior:
- Windows are formed only from complete contiguous usable slots.
- Returned alternative windows are non-overlapping.
- Missing pollutant values lower confidence.
- Stale forecast data lowers confidence.
- Timezone alignment handles both UTC-hour and Asia/Kolkata-style slots.
- Recommendations are comparative and do not claim medical safety.

Severity: None.

### 5. Ingestion reliability

Existing behavior:
- One ground failure does not stop other grounds.
- Forecast failure does not prevent observed processing.
- Observed failure does not prevent alerts.
- Duplicate observed records are rejected.
- Failed ingestion does not overwrite previously stored records.
- The ingestion time budget skips remaining grounds before Lambda timeout.
- Provider rate limits and timeouts are retried by the HTTP client.

Severity: None.

## Regression tests added

- `tests/test_practice_window_engine.py`: returned practice windows are non-overlapping.

Existing tests already cover:
- Missing CPCB data.
- Stale CPCB data.
- Invalid AQI values.
- Missing forecast hours.
- Incorrect timestamps.
- Provider timeout.
- Provider malformed response.
- Duplicate ingestion.
- Partial ingestion failure.
- Forecast-only recommendations.
- Multiple grounds with different data availability.

## Remaining risks

- Live provider behavior can still change outside the application.
- Mock data must not be mistaken for live observations. The API marks mock data.
- Score ceilings and weights are product-design settings, not health standards.
- Forecast data is modelled and may not match a specific ground location.

## Data source limitations

- Open-Meteo values are regional modelled estimates, not ground-level sensor readings.
- CPCB values are published station sub-indices on the Indian CPCB AQI scale.
- Observed and forecast values use different units and scales and are never mixed.
- Missing values remain null and are never replaced with zero.

## Test results

- `sam validate --lint --template infrastructure/template.yaml`: valid SAM template, no lint errors.
- `sam build --template infrastructure/template.yaml`: build succeeded.
- `python -m pytest -q`: 218 passed, 1 warning.
- `python -m compileall -q app scripts tests`: passed.

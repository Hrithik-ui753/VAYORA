# Phase 6.3.15 Audit — Environmental Intelligence and Forecast Accuracy Engine

## Scope
Combined implementation of environmental coverage intelligence and forecast accuracy evaluation for registered cricket grounds.

## Existing architecture inspected
- Forecast storage: `ForecastSeries`, `ForecastSlot`, `ForecastSlotRecord`, `ForecastSnapshotRecord`.
- Observation storage: `ObservedAQIRecord` on the Indian CPCB AQI scale.
- Repositories: in-memory and DynamoDB, with paginated snapshot and observation queries.
- Ingestion: `IngestionService` stores current forecast slots and dated forecast snapshots; stores observed CPCB readings when available.
- Historical intelligence: `HistoricalConditionsService` already separates observed, forecast snapshot and historical forecast weather coverage.
- Existing APIs: air quality, history, historical conditions, comparison, practice windows, recommendations.

## Supported variables
Forecast variables:
- Pollutants: `pm2_5`, `pm10`, `ozone`, `nitrogen_dioxide` (µg/m³).
- Regional weather: `temperature_2m`, `relative_humidity_2m`, `dew_point_2m`, `wind_speed_10m`, `cloud_cover`, `precipitation`, `wind_direction_10m`.

Observed variables:
- `cpcb_aqi` (Indian CPCB AQI scale, 0-500).
- `pollutant_subindices`.

## Cadence and retention
- Forecast cadence: hourly slots, up to 48 hours.
- Forecast current TTL: 168 hours.
- Forecast snapshot retention: 30 days by default.
- Observed cadence: provider-dependent; no guaranteed cadence is assumed.
- Observed records: no TTL in the repository; retention is table/provider dependent.
- Historical query ranges are bounded and paginated.

## Matching capability
- Forecast snapshots preserve `forecast_at` and `forecast_run_at`.
- Observations preserve `observed_at`.
- A forecast can be matched to an observation only when both records exist, timestamps are within 30 minutes, units are compatible and measurement definitions are compatible.
- CPCB AQI is not compared with forecast pollutant concentrations because no forecast AQI variable exists.
- No observed weather variables are stored, so weather-variable accuracy is not evaluated.

## Missing sources
- CPCB/OGD observations are not configured in the validated environment.
- No observed weather source exists.
- No genuine matched historical observation data is available for accuracy metrics.

## Storage limitations
- Existing tables and repository abstractions are reused.
- No new AWS table is introduced.
- DynamoDB pagination remains query-based; no table scans are introduced.
- The known broken DynamoDB pagination test remains excluded.

# Historical Weather, Cumulative Air Quality, Dew & Heat Intelligence — Independent Code Review

**Project:** VAYORA (Clear Air Window)  
**Date:** 2026-12-17  
**Scope reviewed:** historical conditions service and helpers, extended weather model/validation/provider changes, container/route wiring, new tests and documentation deliverables.  
**Review mode:** independent code review pass against the requested requirements and data-quality constraints. No files were staged or committed. No AWS or live data was accessed.

---

## 1. Verdict

**APPROVE WITH LIMITATIONS.**

The implementation meets the requested backend capabilities and data-quality constraints. It reuses existing storage and microclimate infrastructure, adds one endpoint, keeps observed and modelled data separate, preserves missing values, deduplicates forecast snapshots, labels heuristics as experimental, avoids an official heat index, and does not alter authentication, dependencies or AWS infrastructure.

Residual limitations are documented in section 5. They do not block the requested deliverables.

---

## 2. Review findings fixed during implementation

| ID | Severity | Location | Finding | Resolution | Status |
|---|---|---|---|---|---|
| R-1 | High | `historical_conditions_service.py` | `_subindex` was used in `_air_quality_trend` but not imported, causing `NameError` for responses with observed AQI. | Added the missing import. All new API/service tests now pass. | Fixed / verified |
| R-2 | Medium | `historical_conditions_helpers.py` | `_collect_all` did not mark pagination truncation when a repository repeated a cursor. | Repeated cursors now set `truncated=true`; added a unit test. | Fixed / verified |
| R-3 | Medium | `historical_conditions_service.py` | Height confidence checked mock flags only in previous 24h or current series, ignoring mock snapshots elsewhere in the 7d window. | Added `snapshots_mock` detection across deduped snapshots; added a focused test. | Fixed / verified |
| R-4 | Medium | `historical_conditions_service.py` | Practice-impact confidence stayed medium when the latest observed CPCB AQI was stale. | Stale observed AQI is flagged in the air-quality signal and downgrades activity confidence to low with a basis note. | Fixed / verified |

Note: the test seeder was also changed to split historical seeding into 48-hour chunks because `DataValidator.validate_forecast_payload` enforces `max_slots=48`. This was a test-fixture issue, not a product defect.

---

## 3. Requirement-by-requirement review

| Requirement | Review result |
|---|---|
| 24h, 3d, 7d, 14d, 30d windows | Covered in `historical_data.windows` using half-open windows and hourly aligned grids. Each window reports expected hours, covered hours, coverage ratio, missing intervals, sources, timestamps and freshness. |
| Distinguish observations from historical forecasts | Separate sections (`observations`, `forecast_snapshots`, `historical_forecast_weather`) with explicit kind/note fields. Historical weather is labelled modelled forecast history, not observed weather. |
| No manufactured missing values | Missing values remain `null`; tests verify missing intervals and dry rainfall are unavailable, not zero. Partial rainfall sums are marked `complete=false`. |
| Historical forecast deduplication | Snapshots are deduplicated per target hour using the latest run at or before the target; later runs are excluded and counted. Verified by time-alignment/dedupe test. |
| Time alignment | Slot offset is derived from stored timestamps (`:00` or `:30`), and IST-local previous-night bounds align to the stored grid. Tests cover `:30` UTC slots. |
| Air quality trend intelligence | Includes current observed CPCB AQI/sub-indices, 24h/7d observed trends, modelled forecast PM2.5/PM10 trends, rainfall/wind/cloud context, wind transport direction, persistent runs, sudden changes and improving/deteriorating/stable/mixed direction. |
| No AQI mixing | Observed CPCB AQI and sub-indices are explicitly separated from modelled µg/m³ concentrations and never converted to US AQI. |
| No weather-only causation claim | `causation_note` and notes state that weather is context only and does not prove pollution cause. Wind transport is described as possible transport, not proof. |
| Dew and ground moisture | Current temperature/RH/dew point/spread, previous local night, recent rainfall, reported irrigation, wind/cloud history and ground characteristics are combined. Three outputs remain separate. Actual ground moisture stays `not_measured`; humidity does not imply grass wetness. |
| Heat persistence | Current/forecast temperature, previous-24h max/min, 3d/7d trends, consecutive hot days/nights, RH/wind/cloud and ground metadata are shown. Expected practice-period conditions are summarised. Incomplete days are excluded from streaks. |
| No official heat index | `official_heat_index` is always `null` with an explanatory note; calculated temperatures are not labelled as an official heat index. |
| Cricket practice impact | Separate batting, bowling, fielding and general-practice assessments; unique signals per activity combined by maximum severity; explanations and non-medical/non-safety limitations present. |
| Confidence and coverage | Section confidence and coverage are exposed; practice confidence downgrades for missing signals, mock data or stale observed AQI. |
| No artificial ground differences | Regional weather is provider-grid output and not modified per ground; test confirms identical evidence produces identical regional dew and heat results. |
| Reuse and scope constraints | Reuses repository lists and `MicroclimateService`; one new endpoint; no new AWS resources, dependencies, auth changes, deployment, staging or commits; no Phase 6.4 work. |

---

## 4. Edge-case review notes

- **Snapshot bucket mapping:** deduplication happens after bucket alignment, so multiple runs mapping to the same target hour select the latest eligible run. Runs after the target are excluded before selection.
- **Partial rainfall:** summation uses only present precipitation values and reports available/missing/expected hours. Empty precipitation windows return `available=false`, `accumulation_mm=null`.
- **Previous-night bounds:** uses most recent completed 18:00–06:00 Asia/Kolkata night; at local times before 06:00 the ongoing night is not treated as completed.
- **Hot streak logic:** incomplete local days break streaks and are reported separately; trailing incomplete boundary days do not create false hot days.
- **Practice impact double-counting:** dew, rainfall and irrigation are folded into one `dew_and_wetness` signal by maximum severity before activity-level combination, so the same wetness evidence is not summed twice.
- **Staleness:** stale records are kept and flagged rather than discarded; stale observed AQI lowers practice-impact confidence.

---

## 5. Residual limitations

1. **No observed weather history exists in storage.** All historical weather context is modelled forecast-snapshot history and is labelled as such.
2. **No actual ground moisture measurement exists.** Reported irrigation is metadata, not a measurement.
3. **Heuristics are experimental and unvalidated.** Thresholds are transparent screening rules, not official heat or health categories.
4. **Mixed slot grids:** if snapshots use multiple slot-minute offsets, the dominant stored offset defines the grid; this avoids double-counting but may merge slots from a non-dominant grid.
5. **Snapshot availability depends on existing ingestion and retention.** Older history is only available if snapshots were stored previously.
6. **No frontend UI integration.** The endpoint is display-ready, but no frontend pages were changed in this phase.
7. **Local verification only.** No live AWS, DynamoDB or external provider calls were made.
8. **Pre-existing broken test untouched:** `tests/test_dynamodb_history_filter_pagination.py` remains uncollectable due to an existing `IndentationError`.

---

## 6. Verification evidence

```bash
cd backend
python -m pytest -q \
  tests/test_historical_conditions.py \
  tests/test_historical_conditions_api.py \
  tests/test_data_validator.py \
  tests/test_microclimate.py \
  tests/test_open_meteo.py \
  tests/test_history_api.py \
  tests/test_history_repository.py \
  tests/test_dynamodb_repository.py
```

Result: **123 passed, 1 warning** (pytest-asyncio deprecation warning only).

- New tests: 23 (16 service/helper tests + 7 API/validation tests).
- Compilation: `py_compile` passed for all changed Python modules.
- Working tree: changes remain uncommitted and unstaged; no deployment, AWS changes, dependency changes or Phase 6.4 work.

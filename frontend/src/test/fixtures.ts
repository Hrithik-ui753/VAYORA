import type {
  AirQualityResponse,
  CityRecommendationsResult,
  Confidence,
  Ground,
  GroundScore,
  HealthResult,
  PracticeWindow,
  PracticeWindowsResult,
} from "../types";

export const meta = { request_id: "test-request", data_mode: "mock" as const, generated_at: "2026-01-01T00:00:00Z" };

export function makeGround(overrides: Partial<Ground> = {}): Ground {
  return {
    ground_id: "g1",
    ground_name: "Alpha Ground",
    city: "Bengaluru",
    latitude: 12.9716,
    longitude: 77.5946,
    address: "1 Stadium Road",
    nearest_monitoring_station_id: "station-1",
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

export function makeConfidence(overrides: Partial<Confidence> = {}): Confidence {
  return {
    confidence_level: "medium",
    confidence_score: 72,
    data_source: "forecast",
    sources: ["open_meteo"],
    last_updated: "2026-01-01T00:00:00Z",
    station_distance_km: null,
    limitations: ["Regional forecast may not represent the exact ground."],
    factors: { coverage: 0.8 },
    ...overrides,
  };
}

export function makeScore(overrides: Partial<GroundScore> = {}): GroundScore {
  return {
    ground_id: "g1",
    ground_name: "Alpha Ground",
    city: "Bengaluru",
    score: 78,
    rank: 1,
    available: true,
    forecast_only: true,
    pollutants_considered: ["pm2_5", "pm10"],
    data_freshness: {},
    observed_aqi: null,
    observed_scale: "CPCB",
    forecast_score: 78,
    station_distance_km: null,
    weights_used: { observed: 0.4, forecast: 0.3, freshness: 0.15, station_proximity: 0.15 },
    component_scores: {},
    source_information: ["open_meteo"],
    explanation: "Comparative planning score from forecast data.",
    limitations: ["Forecast-only score."],
    confidence: makeConfidence(),
    ...overrides,
  };
}

export function makeWindow(overrides: Partial<PracticeWindow> = {}): PracticeWindow {
  return {
    window_id: "w1",
    rank: 1,
    start: "2026-01-01T06:00:00Z",
    end: "2026-01-01T09:00:00Z",
    score: 82,
    hourly_slot_count: 3,
    pollutants_considered: ["pm2_5", "pm10"],
    explanation: "Better modelled conditions in this window.",
    warnings: [],
    confidence: makeConfidence(),
    ...overrides,
  };
}

export function makePracticeResult(overrides: Partial<PracticeWindowsResult> = {}): PracticeWindowsResult {
  return {
    ground_id: "g1",
    ground_name: "Alpha Ground",
    generated_at: "2026-01-01T00:00:00Z",
    horizon_hours: 24,
    window_hours: 3,
    available: true,
    best_windows: [makeWindow()],
    hourly_ranking: [
      {
        forecast_at: "2026-01-01T06:00:00Z",
        score: 82,
        rank: 1,
        pollutants_available: ["pm2_5", "pm10"],
        pollutants_missing: [],
        validation_status: "valid",
        is_low_confidence: false,
      },
    ],
    confidence: makeConfidence(),
    limitations: ["Forecast-only windows use modelled data."],
    explanation: "Three usable hours were found.",
    ...overrides,
  };
}

export function makeAirQuality(overrides: Partial<AirQualityResponse> = {}): AirQualityResponse {
  return {
    ground: makeGround(),
    observed: {
      available: false,
      usable_for_scoring: false,
      effective_status: "unavailable",
      record: null,
      data_age_minutes: null,
      warnings: [],
      note: "No current observed CPCB reading is available.",
    },
    forecast: {
      available: true,
      source: "Open-Meteo",
      source_type: "modelled",
      is_mock: true,
      fetched_at: "2026-01-01T00:00:00Z",
      timezone: "Asia/Kolkata",
      latitude: 12.9716,
      longitude: 77.5946,
      hourly_units: {},
      model_metadata: {},
      validation_status: "valid",
      effective_status: "fresh",
      is_stale: false,
      data_age_minutes: 10,
      returned_hours: 24,
      slot_count: 24,
      warnings: [],
      slots: [],
    },
    notes: ["Forecast values are modelled."],
    ...overrides,
  };
}

export function makeHealth(overrides: Partial<HealthResult> = {}): HealthResult {
  return {
    status: "ok",
    service: "clear-air-window",
    version: "1.0.0",
    environment: "test",
    data_mode: "mock",
    mock_mode: true,
    storage_backend: "memory",
    forecast_provider: "mock",
    observed_provider: "mock",
    observed_provider_configured: false,
    capabilities: {},
    time_utc: "2026-01-01T00:00:00Z",
    disclaimer: "Comparative planning indicators only.",
    ...overrides,
  };
}

export function makeRecommendations(overrides: Partial<CityRecommendationsResult> = {}): CityRecommendationsResult {
  return {
    city: "Bengaluru",
    generated_at: "2026-01-01T00:00:00Z",
    count: 1,
    grounds: [
      {
        ground_id: "g1",
        ground_name: "Alpha Ground",
        rank: 1,
        score: 78,
        available: true,
        planning_status: "good",
        forecast_only: true,
        best_window: makeWindow(),
        confidence: makeConfidence(),
        explanation: "Better forecast conditions.",
        limitations: ["Forecast-only result."],
      },
    ],
    notes: ["Rankings are comparative."],
    ...overrides,
  };
}
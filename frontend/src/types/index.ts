// Shared UI-level and backend response types.

export type DataMode = "mock" | "live" | "unknown";

export interface Meta {
  request_id: string;
  data_mode: DataMode;
  generated_at: string;
}

export interface ApiSuccess<T> {
  data: T;
  meta: Meta;
  message?: string;
}

export interface ApiError {
  error: {
    code: string;
    message: string;
    details: unknown;
  };
  meta: Meta;
}

export type ConfidenceLevel =
  | "high"
  | "medium"
  | "low"
  | "very_low"
  | "unknown";

export interface Confidence {
  confidence_level: ConfidenceLevel;
  confidence_score: number;
  data_source: string;
  sources: string[];
  last_updated: string | null;
  station_distance_km: number | null;
  limitations: string[];
  factors: Record<string, number | null>;
}

export type GrassDensity = "sparse" | "moderate" | "dense" | "artificial" | "bare";
export type OpenSkyExposure = "open" | "partially_obstructed" | "enclosed";
export type BuildingDensity = "low" | "medium" | "high";
export type TreeCover = "none" | "sparse" | "moderate" | "dense";
export type ShadeLevel = "none" | "partial" | "significant" | "heavy";
export type WindExposure = "sheltered" | "partially_sheltered" | "exposed";
export type IrrigationStatus = "irrigated" | "partially_irrigated" | "not_irrigated";
export type SoilDrainage = "poor" | "moderate" | "good" | "excessive";

export interface Ground {
  ground_id: string;
  ground_name: string;
  city: string;
  latitude: number;
  longitude: number;
  address: string;
  nearest_monitoring_station_id: string | null;
  created_at: string;
  updated_at: string;
  // Optional reported ground characteristics. Absent/null means not reported.
  grass_type?: string | null;
  grass_density?: GrassDensity | null;
  ground_elevation_m?: number | null;
  open_sky_exposure?: OpenSkyExposure | null;
  building_density?: BuildingDensity | null;
  tree_cover?: TreeCover | null;
  shade_level?: ShadeLevel | null;
  wind_exposure?: WindExposure | null;
  irrigation_status?: IrrigationStatus | null;
  last_irrigated_at?: string | null;
  soil_type?: string | null;
  soil_drainage?: SoilDrainage | null;
  surface_type?: string | null;
}

export interface GroundScore {
  ground_id: string;
  ground_name: string;
  city: string;
  score: number | null;
  rank: number | null;
  available: boolean;
  forecast_only: boolean;
  pollutants_considered: string[];
  data_freshness: Record<string, unknown>;
  observed_aqi: number | null;
  observed_scale: string | null;
  forecast_score: number | null;
  station_distance_km: number | null;
  weights_used: Record<string, number>;
  component_scores: Record<string, number | null>;
  source_information: string[];
  explanation: string;
  limitations: string[];
  confidence: Confidence;
}

export interface GroundComparisonResult {
  generated_at: string;
  forecast_only: boolean;
  grounds: GroundScore[];
  ranking: string[];
  weights_configured: Record<string, number>;
  notes: string[];
}

export interface PracticeWindow {
  window_id: string;
  rank: number;
  start: string;
  end: string;
  score: number;
  hourly_slot_count: number;
  pollutants_considered: string[];
  explanation: string;
  warnings: string[];
  confidence: Confidence;
}

export interface HourlySlotScore {
  forecast_at: string;
  score: number;
  rank: number;
  pollutants_available: string[];
  pollutants_missing: string[];
  validation_status: string;
  is_low_confidence: boolean;
}

export interface PracticeWindowsResult {
  ground_id: string;
  ground_name: string;
  generated_at: string;
  horizon_hours: number;
  window_hours: number;
  available: boolean;
  best_windows: PracticeWindow[];
  hourly_ranking: HourlySlotScore[];
  confidence: Confidence;
  limitations: string[];
  explanation: string;
}

export interface CityRecommendationItem {
  ground_id: string;
  ground_name: string;
  rank: number | null;
  score: number | null;
  available: boolean;
  planning_status: string;
  forecast_only: boolean;
  best_window: PracticeWindow | null;
  confidence: Confidence;
  explanation: string;
  limitations: string[];
}

export interface CityRecommendationsResult {
  city: string;
  generated_at: string;
  count: number;
  grounds: CityRecommendationItem[];
  notes: string[];
}

export interface HealthResult {
  status: string;
  service: string;
  version: string;
  environment: string;
  data_mode: DataMode;
  mock_mode: boolean;
  storage_backend: string;
  forecast_provider: string;
  observed_provider: string;
  observed_provider_configured: boolean;
  capabilities: Record<string, unknown>;
  time_utc: string;
  disclaimer: string;
}

export interface ObservedAQIRecord {
  ground_id: string;
  observed_at: string;
  fetched_at: string;
  station_id: string | null;
  station_name: string;
  city: string | null;
  latitude: number;
  longitude: number;
  station_distance_km: number | null;
  cpcb_aqi: number;
  pollutant_subindices: Record<string, number>;
  source: string;
  source_type: string;
  is_mock: boolean;
  validation_status: string;
  warnings: string[];
  expires_at: number | null;
}

export interface ObservedAQIResponse {
  available: boolean;
  usable_for_scoring: boolean;
  effective_status: string;
  record: ObservedAQIRecord | null;
  data_age_minutes: number | null;
  warnings: string[];
  note: string;
}

export interface ForecastSlot {
  forecast_at: string;
  pm2_5: number | null;
  pm10: number | null;
  ozone: number | null;
  nitrogen_dioxide: number | null;
  // Optional provider-grid regional weather. Never a ground-level measurement.
  temperature_2m?: number | null;
  relative_humidity_2m?: number | null;
  dew_point_2m?: number | null;
  wind_speed_10m?: number | null;
  cloud_cover?: number | null;
  validation_status: string;
  warnings: string[];
}

export interface ForecastSeriesResponse {
  available: boolean;
  source: string;
  source_type: string;
  is_mock: boolean;
  fetched_at: string;
  timezone: string;
  latitude: number;
  longitude: number;
  hourly_units: Record<string, string>;
  model_metadata: Record<string, unknown>;
  weather_provenance?: Record<string, unknown>;
  weather_available?: boolean;
  provider_grid?: Record<string, unknown>;
  location_resolution?: string | null;
  validation_status: string;
  effective_status: string;
  is_stale: boolean;
  data_age_minutes: number | null;
  returned_hours: number;
  slot_count: number;
  warnings: string[];
  slots: ForecastSlot[];
}

export interface AirQualityResponse {
  ground: Ground;
  observed: ObservedAQIResponse;
  forecast: ForecastSeriesResponse;
  notes: string[];
}

export type NotificationLifecycleState =
  | "PENDING_REGISTRATION"
  | "PENDING_CONFIRMATION"
  | "ACTIVE"
  | "UNSUBSCRIBING"
  | "INACTIVE"
  | "REGISTRATION_FAILED"
  | "CLEANUP_REQUIRED";

export interface NotificationSubscription {
  subscription_id: string;
  ground_id: string;
  email: string;
  score_change_threshold: number;
  active: boolean;
  created_at: string;
  updated_at: string;
  last_notified_at: string | null;
  last_notified_score: number | null;
  last_planning_status: string | null;
  last_alert_signature: string | null;
  version: number;
  lifecycle_state?: NotificationLifecycleState;
  sns_subscription_arn: string | null;
  can_unsubscribe?: boolean;
}

export interface NotificationSubscriptionRequest {
  ground_id: string;
  email: string;
  score_change_threshold?: number | null;
}

// ------------------------------------------------------------------ practice sessions (Phase 6.2)
export type PracticeType = "batting" | "bowling" | "fielding" | "general_practice";
export type SessionStatus = "planned" | "replanned";
export type WindowEvaluationStatus =
  | "available"
  | "stale"
  | "incomplete"
  | "unavailable"
  | "outside_forecast_horizon";

export interface ForecastFreshness {
  available: boolean;
  source: string | null;
  source_type: string | null;
  is_mock: boolean;
  fetched_at: string | null;
  data_age_minutes: number | null;
  stale_after_minutes: number;
  is_stale: boolean;
  validation_status: string;
  horizon_start: string | null;
  horizon_end: string | null;
  usable_slot_count: number;
}

export interface WindowEvaluation {
  ground_id: string;
  ground_name: string;
  duration_hours: number;
  start: string;
  end: string;
  available: boolean;
  status: WindowEvaluationStatus;
  score: number | null;
  confidence: Confidence;
  data_freshness: ForecastFreshness;
  missing_data: string[];
  stale_data: string[];
  warnings: string[];
  pollutants_considered: string[];
  explanation: string;
}

export interface PracticeWindowRecommendations {
  ground_id: string;
  ground_name: string;
  generated_at: string;
  duration_hours: number;
  horizon_hours: number;
  available: boolean;
  windows: PracticeWindow[];
  confidence: Confidence;
  data_freshness: ForecastFreshness;
  missing_data: string[];
  stale_data: string[];
  warnings: string[];
  limitations: string[];
  explanation: string;
  notes: string[];
}

export interface PracticeSessionCreateRequest {
  ground_id: string;
  planned_start: string;
  duration_hours: number;
  practice_type?: PracticeType;
}

export interface ReplanAlternative {
  alternative_id: string;
  rank: number;
  start: string;
  end: string;
  score: number;
  confidence: Confidence;
  data_freshness: ForecastFreshness;
  pollutants_considered: string[];
  warnings: string[];
  missing_data: string[];
  stale_data: string[];
  explanation: string;
  comparison_summary: string;
  score_delta_vs_original: number | null;
}

export interface ReplanRecord {
  replan_id: string;
  sequence: number;
  decided_at: string;
  selected_alternative_id: string | null;
  original_window: WindowEvaluation;
  replacement_window: WindowEvaluation;
  reason: string;
  comparison_summary: string;
  session_version_before: number;
}

export interface PracticeSession {
  session_id: string;
  ground_id: string;
  ground_name: string;
  planned_start: string;
  planned_end: string;
  original_planned_start: string;
  original_planned_end: string;
  duration_hours: number;
  practice_type: PracticeType;
  status: SessionStatus;
  version: number;
  created_at: string;
  updated_at: string;
  last_replanned_at: string | null;
  replan_count: number;
  replan_history: ReplanRecord[];
  planned_date: string;
  preferred_start_time: string;
}

export interface PracticeSessionList {
  count: number;
  sessions: PracticeSession[];
}

export interface CreatePracticeSessionResult {
  session: PracticeSession;
  evaluation: WindowEvaluation;
  recommendations: PracticeWindowRecommendations;
}

export interface ReplanEvaluation {
  session_id: string;
  ground_id: string;
  ground_name: string;
  evaluated_at: string;
  session_version: number;
  requires_confirmation: boolean;
  available: boolean;
  original_evaluation: WindowEvaluation;
  alternatives: ReplanAlternative[];
  no_alternative_reason: string | null;
  confidence: Confidence;
  data_freshness: ForecastFreshness;
  missing_data: string[];
  stale_data: string[];
  warnings: string[];
  limitations: string[];
  explanation: string;
  notes: string[];
}

export interface ReplanConfirmRequest {
  expected_version: number;
  replacement_start: string;
  alternative_window_id?: string | null;
  reason?: string | null;
}

export interface ConfirmReplanResult {
  session: PracticeSession;
  decision: ReplanRecord;
}

export interface ReplanHistoryResponse {
  session_id: string;
  ground_id: string;
  ground_name: string;
  status: SessionStatus;
  version: number;
  original_planned_start: string;
  original_planned_end: string;
  current_planned_start: string;
  current_planned_end: string;
  last_replanned_at: string | null;
  count: number;
  history: ReplanRecord[];
}

// ------------------------------------------------------------------ microclimate & dew intelligence
export type RegionalDewScreeningLevel = "near_saturation" | "elevated" | "low" | "indeterminate";
export type GroundSusceptibilityScreeningLevel =
  | "indeterminate"
  | "cautious_indicators_present"
  | "no_cautious_indicators_reported";

export interface MicroclimateConfidence {
  level: ConfidenceLevel;
  basis: string[];
}

export interface ScorePolicy {
  status: string;
  required_steps: string[];
  note: string;
}

export interface GroundCharacteristics {
  values: Record<string, string | number | null>;
  provided_fields: string[];
  missing_fields: string[];
  provided_count: number;
  missing_count: number;
  total_fields: number;
  source: string;
  updated_at: string;
}

export interface RegionalDewHourly {
  forecast_at: string;
  temperature_2m: number | null;
  relative_humidity_2m: number | null;
  dew_point_2m: number | null;
  dew_point_depression_c: number | null;
  wind_speed_10m: number | null;
  cloud_cover: number | null;
  screening_level: RegionalDewScreeningLevel;
  screening_basis: string[];
  slot_validation_status: string;
  slot_warnings: string[];
}

export interface RegionalDewPotential {
  assessment_type: string;
  ground_specific: boolean;
  available: boolean;
  screening_level: RegionalDewScreeningLevel;
  screening_label: string;
  summary: string;
  hours_evaluated: number;
  near_saturation_hours: number;
  elevated_hours: number;
  low_hours: number;
  indeterminate_hours: number;
  thresholds: Record<string, unknown>;
  hourly: RegionalDewHourly[];
  source: string | null;
  source_type: string | null;
  is_mock: boolean;
  weather_provenance: Record<string, unknown>;
  provider_grid: Record<string, unknown>;
  location_resolution: string;
  fetched_at: string | null;
  forecast_series_fetched_at: string | null;
  validation_status: string;
  effective_status: string;
  warnings: string[];
  note: string;
}

export type RegionalDewPotentialSummary = Omit<RegionalDewPotential, "hourly">;

export interface SusceptibilityFactor {
  field: string;
  label: string;
  value: string | number | null;
  status: "reported" | "not_provided";
  role: string;
  cautious_indicator_present: boolean;
  interpretation: string;
  source: string | null;
}

export interface GroundDewSusceptibility {
  assessment_type: string;
  status: "limited" | "qualitative_assessment_available";
  assessment_limited: boolean;
  screening_level: GroundSusceptibilityScreeningLevel;
  screening_summary: string;
  cautious_indicators_present: string[];
  cautious_evidence_fields_missing: string[];
  factors: SusceptibilityFactor[];
  provided_fields: string[];
  missing_fields: string[];
  missing_data_explanation: string;
  numerical_score: null;
  score_status: string;
  score_policy: ScorePolicy;
  confidence: MicroclimateConfidence;
  note: string;
}

export interface FutureDataSource {
  source: string;
  label: string;
  status: string;
  intended_use: string;
  required_fields: string[];
}

export interface GroundMoisture {
  assessment_type: string;
  measured: boolean;
  status: string;
  value: number | null;
  unit: string | null;
  observations: unknown[];
  measurement_count: number;
  last_measured_at: string | null;
  source: string | null;
  warnings: string[];
  note: string;
  supported_future_sources: FutureDataSource[];
  confidence: MicroclimateConfidence;
}

export interface MicroclimateConfidenceSections {
  regional_dew_potential: MicroclimateConfidence;
  ground_dew_susceptibility: MicroclimateConfidence;
  ground_moisture: MicroclimateConfidence;
}

export interface MicroclimateResponse {
  ground: Ground;
  generated_at: string;
  horizon_hours: number;
  ground_characteristics: GroundCharacteristics;
  regional_dew_potential: RegionalDewPotential;
  ground_dew_susceptibility: GroundDewSusceptibility;
  ground_moisture: GroundMoisture;
  confidence: MicroclimateConfidenceSections;
  numerical_score_policy: ScorePolicy;
  provenance: Record<string, unknown>;
  notes: string[];
}

export interface MicroclimateMissingInformation {
  ground_characteristics: string[];
  ground_dew_observations: string[];
  ground_moisture_measurements: string[];
  regional_weather: string[];
}

export interface MicroclimateComparisonItem {
  ground: Ground;
  ground_id: string;
  ground_name: string;
  city: string;
  weather_group_key: string;
  shares_regional_weather_with: string[];
  ground_characteristics: GroundCharacteristics;
  regional_dew_potential: RegionalDewPotentialSummary;
  ground_dew_susceptibility: GroundDewSusceptibility;
  ground_moisture: GroundMoisture;
  confidence: MicroclimateConfidenceSections;
  missing_information: MicroclimateMissingInformation;
  numerical_score: null;
  score_status: string;
}

export interface SharedRegionalWeatherGroup {
  weather_group_key: string;
  ground_ids: string[];
  shared_regional_weather: boolean;
  regional_weather_available: boolean;
  weather_values_identical: boolean;
  regional_weather_source: string | null;
  regional_weather_source_type: string | null;
  regional_weather_is_mock: boolean | null;
  regional_weather_fetched_at: string | null;
  location_resolution: string | null;
  provider_grid: Record<string, unknown>;
  weather_provenance: Record<string, unknown>;
  regional_screening_summary: RegionalDewPotentialSummary;
  per_ground_regional_screening: Array<{
    ground_id: string;
    available: boolean;
    screening_level: RegionalDewScreeningLevel;
    screening_label: string;
    hours_evaluated: number;
    near_saturation_hours: number;
    elevated_hours: number;
  }>;
  note: string;
}

export interface MicroclimateComparisonResult {
  generated_at: string;
  horizon_hours: number;
  count: number;
  cities: string[];
  same_city: boolean;
  grounds: MicroclimateComparisonItem[];
  shared_regional_weather_groups: SharedRegionalWeatherGroup[];
  comparison_basis: string;
  numerical_score_policy: ScorePolicy;
  notes: string[];
}

// ------------------------------------------------------------------ historical environmental intelligence
export type HistoricalWindowLabel = "24h" | "3d" | "7d" | "14d" | "30d";

export interface HistoricalCoverageInterval {
  start: string;
  end: string;
  hours: number;
}

export interface HistoricalObservationWindow {
  kind: string;
  record_count: number;
  expected_hours: number;
  covered_hours: number;
  coverage_ratio: number | null;
  missing_intervals: HistoricalCoverageInterval[];
  oldest_observed_at: string | null;
  latest_observed_at: string | null;
  latest_fetched_at: string | null;
  data_age_minutes: number | null;
  effective_status: string;
  is_stale: boolean;
  sources: string[];
  source_types: string[];
  contains_mock_data: boolean;
  validation_statuses: string[];
  observed_variables: string[];
  warnings: string[];
  note: string;
}

export interface HistoricalPollutantCoverage {
  present_hours: number;
  missing_hours: number;
  coverage_ratio: number | null;
}

export interface HistoricalForecastSnapshotWindow {
  kind: string;
  raw_snapshot_count: number;
  deduped_target_hour_count: number;
  excluded_runs_after_target: number;
  expected_hours: number;
  covered_hours: number;
  coverage_ratio: number | null;
  missing_intervals: HistoricalCoverageInterval[];
  oldest_forecast_at: string | null;
  latest_forecast_at: string | null;
  latest_forecast_run_at: string | null;
  latest_fetched_at: string | null;
  data_age_minutes: number | null;
  effective_status: string;
  is_stale: boolean;
  sources: string[];
  source_types: string[];
  contains_mock_data: boolean;
  pollutant_coverage: Record<string, HistoricalPollutantCoverage>;
  warnings: string[];
  note: string;
}

export interface HistoricalWeatherVariableCoverage {
  present_hours: number;
  missing_hours: number;
  coverage_ratio: number | null;
  unit: string | null;
}

export interface HistoricalForecastWeatherWindow {
  kind: string;
  expected_hours: number;
  hours_with_any_weather: number;
  coverage_ratio: number | null;
  missing_intervals: HistoricalCoverageInterval[];
  variables: Record<string, HistoricalWeatherVariableCoverage>;
  source: string | null;
  source_type: string | null;
  is_mock: boolean;
  latest_forecast_at: string | null;
  latest_fetched_at: string | null;
  is_stale: boolean;
  warnings: string[];
  observed_weather_available: boolean;
  note: string;
}

export interface HistoricalDataWindow {
  window: HistoricalWindowLabel;
  start: string;
  end: string;
  expected_hours: number;
  observations: HistoricalObservationWindow;
  forecast_snapshots: HistoricalForecastSnapshotWindow;
  historical_forecast_weather: HistoricalForecastWeatherWindow;
}

export interface HistoricalTimeAlignment {
  reference_time: string;
  slot_minute: number;
  slot_second: number;
  slot_offset_source: string;
  window_definition: string;
}

export interface HistoricalData {
  windows: Record<HistoricalWindowLabel, HistoricalDataWindow>;
  time_alignment: HistoricalTimeAlignment;
  notes: string[];
}

export interface HistoricalCurrentObservation {
  available: boolean;
  observed_at: string | null;
  fetched_at: string | null;
  station_name: string | null;
  station_id: string | null;
  station_distance_km: number | null;
  cpcb_aqi: number | null;
  pm2_5_subindex: number | null;
  pm10_subindex: number | null;
  no2_subindex: number | null;
  pollutant_subindices: Record<string, number>;
  scale: string;
  source: string | null;
  source_type: string | null;
  is_mock: boolean;
  effective_status: string;
  is_stale: boolean;
  data_age_minutes: number | null;
  warnings: string[];
  note: string;
}

export interface HistoricalValueTrend {
  available: boolean;
  direction: string;
  sample_count: number;
  earlier_mean?: number | null;
  recent_mean?: number | null;
  change?: number | null;
  percent_change?: number | null;
  first_value?: number | null;
  last_value?: number | null;
  first_at?: string | null;
  last_at?: string | null;
  label: string;
  scale: string;
  experimental?: boolean;
  note: string;
}

export interface HistoricalRainfallWindow {
  available: boolean;
  accumulation_mm: number | null;
  available_hours: number;
  expected_hours: number;
  missing_hours: number;
  complete: boolean;
  coverage_ratio: number | null;
  sources: string[];
  is_mock: boolean;
  warnings: string[];
  note: string;
}

export interface HistoricalRainfall {
  "24h": HistoricalRainfallWindow;
  "3d": HistoricalRainfallWindow;
  "7d": HistoricalRainfallWindow;
}

export interface HistoricalWindDirection {
  available: boolean;
  sample_count: number;
  dominant_direction_deg: number | null;
  dominant_direction_cardinal: string | null;
  transport_toward_deg: number | null;
  transport_toward_cardinal: string | null;
  direction_consistency: number | null;
  note: string;
}

export interface HistoricalWindCloudWindow {
  available: boolean;
  expected_hours: number;
  wind_speed_available_hours: number;
  wind_speed_mean_kmh: number | null;
  wind_speed_max_kmh: number | null;
  cloud_cover_available_hours: number;
  cloud_cover_mean_percent: number | null;
  cloud_cover_max_percent: number | null;
  wind_direction: HistoricalWindDirection;
  sources: string[];
  is_mock: boolean;
  warnings: string[];
  note: string;
}

export interface HistoricalWindCloud {
  "24h": HistoricalWindCloudWindow;
  "7d": HistoricalWindCloudWindow;
}

export interface HistoricalWeatherSlot {
  available: boolean;
  forecast_at: string | null;
  temperature_2m: number | null;
  relative_humidity_2m: number | null;
  dew_point_2m: number | null;
  dew_point_depression_c: number | null;
  wind_speed_10m: number | null;
  wind_direction_10m: number | null;
  cloud_cover: number | null;
  precipitation: number | null;
  validation_status: string;
  warnings: string[];
  source: string | null;
  source_type: string | null;
  is_mock: boolean;
  fetched_at: string | null;
  note: string;
}

export interface HistoricalPreviousNight {
  available: boolean;
  start: string;
  end: string;
  definition: string;
  expected_hours: number;
  covered_hours: number;
  missing_hours: number;
  coverage_ratio: number | null;
  min_temperature_c: number | null;
  max_temperature_c: number | null;
  mean_temperature_c: number | null;
  mean_relative_humidity_2m: number | null;
  max_relative_humidity_2m: number | null;
  min_dew_point_depression_c: number | null;
  sources: string[];
  is_mock: boolean;
  warnings: string[];
  note: string;
}

export interface HistoricalDewContext {
  current_conditions: HistoricalWeatherSlot;
  previous_night: HistoricalPreviousNight;
  recent_rainfall: HistoricalRainfall;
  recent_wind_and_cloud: HistoricalWindCloud;
  note: string;
}

export interface HistoricalReportedIrrigation {
  available: boolean;
  irrigation_status: string | null;
  last_irrigated_at: string | null;
  hours_since_last_irrigated: number | null;
  source: string;
  is_report: boolean;
  is_measurement: boolean;
  note: string;
}

export interface HistoricalRegionalDewPotential extends RegionalDewPotential {
  historical_context: HistoricalDewContext;
}

export interface HistoricalGroundDewSusceptibility extends GroundDewSusceptibility {
  reported_irrigation: HistoricalReportedIrrigation;
  ground_characteristics: GroundCharacteristics;
}

export interface HistoricalGroundMoisture extends GroundMoisture {
  reported_irrigation_is_not_a_measurement: boolean;
}

export interface HistoricalDewConfidence {
  regional_atmospheric_dew_potential: MicroclimateConfidence;
  ground_specific_dew_susceptibility: MicroclimateConfidence;
  actual_ground_moisture: MicroclimateConfidence;
  historical_context: MicroclimateConfidence;
}

export interface HistoricalDewAndGroundMoisture {
  regional_atmospheric_dew_potential: HistoricalRegionalDewPotential;
  ground_specific_dew_susceptibility: HistoricalGroundDewSusceptibility;
  actual_ground_moisture: HistoricalGroundMoisture;
  ground_characteristics: GroundCharacteristics;
  confidence: HistoricalDewConfidence;
  contains_mock_data: boolean;
  experimental: boolean;
  validation_status: string;
  notes: string[];
}

export interface HistoricalTrendWindow {
  window: string;
  start: string;
  end: string;
  expected_hours: number;
  observed_record_count: number;
  observed_cpcb_aqi: HistoricalValueTrend;
  observed_pm2_5_subindex: HistoricalValueTrend;
  observed_pm10_subindex: HistoricalValueTrend;
  modelled_forecast_pm2_5: HistoricalValueTrend;
  modelled_forecast_pm10: HistoricalValueTrend;
  recent_rainfall: HistoricalRainfallWindow;
  recent_wind_and_cloud: HistoricalWindCloudWindow;
}

export interface HistoricalPersistentRun {
  start: string;
  end: string;
  count: number;
  max_cpcb_aqi: number;
}

export interface HistoricalPersistentPatterns {
  available: boolean;
  threshold_cpcb_aqi: number;
  threshold_note: string;
  run_count: number;
  longest_run_count: number;
  runs: HistoricalPersistentRun[];
  scale: string;
  note: string;
}

export interface HistoricalSuddenChangeEvent {
  from_at: string;
  to_at: string;
  from_value: number;
  to_value: number;
  change: number;
  percent_change: number | null;
}

export interface HistoricalSuddenChanges {
  available: boolean;
  event_count: number;
  events: HistoricalSuddenChangeEvent[];
  truncated: boolean;
  percent_threshold: number;
  absolute_threshold: number;
  note: string;
}

export interface HistoricalAirQualityTrend {
  current_observations: HistoricalCurrentObservation;
  trends: {
    "24h": HistoricalTrendWindow;
    "7d": HistoricalTrendWindow;
  };
  direction: string;
  direction_basis: string;
  direction_note: string;
  persistent_pollution_patterns: HistoricalPersistentPatterns;
  sudden_changes: {
    observed_cpcb_aqi_7d: HistoricalSuddenChanges;
    modelled_forecast_pm2_5_7d: HistoricalSuddenChanges;
  };
  wind_transport: HistoricalWindDirection;
  causation_note: string;
  contains_mock_data: boolean;
  experimental: boolean;
  validation_status: string;
  notes: string[];
}

export interface HistoricalPrevious24h {
  available: boolean;
  expected_hours: number;
  covered_hours: number;
  missing_hours: number;
  coverage_ratio: number | null;
  max_temperature_c: number | null;
  min_temperature_c: number | null;
  mean_temperature_c: number | null;
  sources: string[];
  is_mock: boolean;
  warnings: string[];
  note: string;
}

export interface HistoricalTemperatureTrend {
  available: boolean;
  direction: string;
  sample_count: number;
  expected_hours: number;
  coverage_ratio: number | null;
  mean_temperature_c: number | null;
  min_temperature_c: number | null;
  max_temperature_c: number | null;
  earlier_mean_temperature_c: number | null;
  recent_mean_temperature_c: number | null;
  change_c: number | null;
  percent_change: number | null;
  experimental: boolean;
  note: string;
}

export interface HistoricalDailyTemperature {
  date: string;
  hours_with_temperature: number;
  complete: boolean;
  max_temperature_c: number | null;
  min_temperature_c: number | null;
}

export interface HistoricalStreak {
  kind: string;
  threshold_c: number;
  rule: string;
  complete_days_evaluated: number;
  incomplete_days: string[];
  hot_count: number;
  current_streak: number;
  longest_streak: number;
  days: HistoricalDailyTemperature[];
}

export interface HistoricalHotStreaks {
  window: string;
  hot_day_threshold_c: number;
  hot_night_threshold_c: number;
  complete_day_min_hours: number;
  hot_days: HistoricalStreak;
  hot_nights: HistoricalStreak;
  experimental: boolean;
  note: string;
}

export interface HistoricalWeatherSummaryVariable {
  present_hours: number;
  missing_hours: number;
  coverage_ratio: number | null;
  unit: string | null;
  mean: number | null;
  min: number | null;
  max: number | null;
  total?: number | null;
  direction?: HistoricalWindDirection;
}

export interface HistoricalWeatherSummary {
  hours_expected: number;
  hours_with_any_weather: number;
  variables: Record<string, HistoricalWeatherSummaryVariable>;
  precipitation_total_mm: number | null;
  precipitation_complete: boolean;
  wind_direction: HistoricalWindDirection;
}

export interface HistoricalForecastConditions {
  horizon_hours: number;
  available: boolean;
  hours_expected: number;
  hours_with_weather: number;
  summary: HistoricalWeatherSummary;
  daily_temperature_extremes: HistoricalDailyTemperature[];
  hot_days: HistoricalStreak;
  hot_nights: HistoricalStreak;
  hourly: HistoricalWeatherSlot[];
  note: string;
}

export interface HistoricalExpectedPracticePeriod {
  horizon_hours: number;
  start: string;
  end: string;
  available: boolean;
  hours_expected: number;
  hours_with_weather: number;
  hours_with_temperature: number;
  temperature_min_c: number | null;
  temperature_max_c: number | null;
  temperature_mean_c: number | null;
  relative_humidity_mean_percent: number | null;
  relative_humidity_max_percent: number | null;
  wind_speed_mean_kmh: number | null;
  wind_speed_max_kmh: number | null;
  cloud_cover_mean_percent: number | null;
  precipitation_total_mm: number | null;
  precipitation_available_hours: number;
  precipitation_complete: boolean;
  hot_hours_count: number;
  warm_night_hours_count: number;
  forecast_hot_days: HistoricalStreak;
  forecast_hot_nights: HistoricalStreak;
  heat_persistence_level: string;
  heat_persistence_basis: string[];
  experimental: boolean;
  note: string;
}

export interface HistoricalGroundExposure {
  values: Record<string, string | number | null>;
  provided_fields: string[];
  missing_fields: string[];
  source: string;
  note: string;
}

export interface HistoricalHeatPersistence {
  current_conditions: HistoricalWeatherSlot;
  previous_24h: HistoricalPrevious24h;
  temperature_trends: {
    "3d": HistoricalTemperatureTrend;
    "7d": HistoricalTemperatureTrend;
  };
  consecutive_hot_days_and_nights: HistoricalHotStreaks;
  forecast_conditions: HistoricalForecastConditions;
  expected_practice_period: HistoricalExpectedPracticePeriod;
  heat_persistence_level: string;
  heat_persistence_basis: string[];
  thresholds: Record<string, string | number>;
  official_heat_index: null;
  heat_index_note: string;
  ground_exposure_and_surface: HistoricalGroundExposure;
  confidence: MicroclimateConfidence;
  contains_mock_data: boolean;
  experimental: boolean;
  validation_status: string;
  notes: string[];
}

export interface HistoricalPracticeFactor {
  signal: string;
  label: string;
  level: string;
  basis: string;
  source: string | null;
  observed: boolean;
  scale?: string | null;
  stale?: boolean;
  note?: string;
}

export interface HistoricalPracticeActivity {
  activity: string;
  impact_level: string;
  experimental: boolean;
  heuristic: boolean;
  validation_status: string;
  not_medical_or_safety_guarantee: boolean;
  factors: HistoricalPracticeFactor[];
  explanation: string;
  limitations: string[];
  confidence: MicroclimateConfidence;
}

export interface HistoricalCricketPracticeImpact {
  batting: HistoricalPracticeActivity;
  bowling: HistoricalPracticeActivity;
  fielding: HistoricalPracticeActivity;
  general_practice: HistoricalPracticeActivity;
  signals: Record<string, HistoricalPracticeFactor>;
  experimental: boolean;
  validation_status: string;
  notes: string[];
}

export interface HistoricalDataQuality {
  observed_vs_forecast: string;
  aqi_scale: string;
  missing_values: string;
  forecast_not_observation: string;
  double_counting: string;
  regional_vs_ground: string;
  heuristic_label: string;
  official_heat_index: string;
  causation: string;
  confidence: MicroclimateConfidence;
}

export interface HistoricalProvenance {
  observations: {
    sources: string[];
    source_types: string[];
    contains_mock_data: boolean;
    record_count: number;
    latest_observed_at: string | null;
    latest_fetched_at: string | null;
  };
  forecast_snapshots: {
    sources: string[];
    source_types: string[];
    contains_mock_data: boolean;
    raw_record_count: number;
    deduped_target_hours: number;
    excluded_runs_after_target: number;
    duplicate_target_hour_runs: number;
    forecast_run_times: string[];
    latest_forecast_at: string | null;
    latest_forecast_run_at: string | null;
    latest_fetched_at: string | null;
  };
  current_forecast: {
    source: string;
    source_type: string;
    is_mock: boolean;
    fetched_at: string;
    validation_status: string;
    weather_provenance: Record<string, unknown>;
  } | null;
  ground_metadata: {
    source: string;
    updated_at: string;
  };
  ground_measurements: {
    status: string;
    note: string;
  };
  truncation: {
    observations_truncated: boolean;
    forecast_snapshots_truncated: boolean;
  };
}

export interface HistoricalConditionsResponse {
  ground: Ground;
  generated_at: string;
  windows: HistoricalWindowLabel[];
  practice_horizon_hours: number;
  historical_data: HistoricalData;
  air_quality_trend: HistoricalAirQualityTrend;
  dew_and_ground_moisture: HistoricalDewAndGroundMoisture;
  heat_persistence: HistoricalHeatPersistence;
  cricket_practice_impact: HistoricalCricketPracticeImpact;
  data_quality: HistoricalDataQuality;
  provenance: HistoricalProvenance;
  notes: string[];
}

// ------------------------------------------------------------------ nearby place discovery (Phase 6.3.5)
export type PlaceProviderName = "none" | "overpass" | "overpass_osm";
export type PlaceProviderStatus =
  | "available"
  | "no_results"
  | "partial"
  | "unavailable"
  | "not_configured";
export type PlaceClassification =
  | "confirmed_cricket"
  | "likely_cricket"
  | "general_sports"
  | "unverified";
export type PlaceKind =
  | "cricket_ground"
  | "cricket_stadium"
  | "cricket_academy"
  | "cricket_practice_nets"
  | "cricket_training_facility"
  | "sports_complex"
  | "athletic_field"
  | "sports_club"
  | "other";
export type PlaceRegistrationStatus =
  | "discovered_externally"
  | "ground_details_verified"
  | "registered_in_vayora";
export type PlaceEnvironmentalStatus = "not_checked" | "available" | "unavailable";

export interface PlaceProvider {
  name: PlaceProviderName;
  status: PlaceProviderStatus;
  reason: string | null;
  attribution: string;
  warnings: string[];
}

export interface PlaceEnvironmentalIntelligence {
  status: PlaceEnvironmentalStatus;
  reason: string | null;
  note: string;
}

export interface DiscoveredPlace {
  place_id: string;
  provider: string;
  source_id: string;
  osm_type?: "node" | "way" | "relation" | null;
  osm_id?: string | null;
  name: string;
  latitude: number;
  longitude: number;
  address: string | null;
  city: string | null;
  district: string | null;
  classification: PlaceClassification;
  kind: PlaceKind;
  classification_reasons: string[];
  types: string[];
  source_url: string | null;
  attribution: string;
  distance_km: number | null;
  is_registered: boolean;
  matched_ground_id: string | null;
  registration_status: PlaceRegistrationStatus;
  environmental_intelligence: PlaceEnvironmentalIntelligence;
  limitations: string[];
}

export interface NearbyPlacesResult {
  latitude: number;
  longitude: number;
  radius_km: number;
  count: number;
  provider: PlaceProvider;
  search_terms: string[];
  places: DiscoveredPlace[];
  coverage_note: string;
  notes: string[];
}

export interface PlaceEnvironmentStation {
  station_id: string | null;
  station_name: string;
  distance_km: number | null;
  city: string | null;
}

export interface PlaceEnvironmentObservation {
  available: boolean;
  record: object | null;
  warnings: string[];
  note: string;
}

export interface PlaceEnvironmentForecast {
  available: boolean;
  slot_count: number;
  is_mock: boolean;
  source: string | null;
  fetched_at: string | null;
  warnings: string[];
}

export interface PlaceEnvironmentResult {
  latitude: number;
  longitude: number;
  status: "available" | "unavailable";
  reason: string | null;
  station: PlaceEnvironmentStation | null;
  observed: PlaceEnvironmentObservation | null;
  forecast: PlaceEnvironmentForecast | null;
  note: string;
}

export type DiscoveryReportType = "incorrect_classification" | "missing_ground" | "other";

export interface DiscoveryReportRequest {
  provider: string;
  place_id: string;
  report_type: DiscoveryReportType;
  details: string;
}

export interface DiscoveryReportResult {
  accepted: true;
  report_type: DiscoveryReportType;
  note: string;
}
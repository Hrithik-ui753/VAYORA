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
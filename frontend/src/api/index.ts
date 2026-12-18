import { apiRequest } from "./client";
import { isAuthRequired } from "../auth/config";
import type {
  AirQualityResponse,
  CityRecommendationsResult,
  ConfirmReplanResult,
  CreatePracticeSessionResult,
  DiscoveryReportRequest,
  DiscoveryReportResult,
  Ground,
  GroundComparisonResult,
  HealthResult,
  HistoricalConditionsResponse,
  MicroclimateComparisonResult,
  MicroclimateResponse,
  NearbyPlacesResult,
  NotificationSubscription,
  NotificationSubscriptionRequest,
  PlaceEnvironmentResult,
  PracticeSession,
  PracticeSessionCreateRequest,
  PracticeSessionList,
  PracticeWindowRecommendations,
  PracticeWindowsResult,
  ReplanConfirmRequest,
  ReplanEvaluation,
  ReplanHistoryResponse,
} from "../types";
import type { SearchRadiusKm } from "../utils/geo";

export async function fetchHealth() {
  return apiRequest<HealthResult>("/health");
}

export async function fetchGrounds(city?: string) {
  const params = city ? `?city=${encodeURIComponent(city)}` : "";
  return apiRequest<{ count: number; city: string | null; grounds: Ground[] }>(`/grounds${params}`);
}

export async function fetchGround(groundId: string) {
  return apiRequest<Ground>(`/grounds/${encodeURIComponent(groundId)}`);
}

export async function fetchCompare(groundIds: string[]) {
  const params = `?ground_ids=${encodeURIComponent(groundIds.join(","))}`;
  return apiRequest<GroundComparisonResult>(`/grounds/compare${params}`);
}

export async function fetchAirQuality(groundId: string, hours = 24) {
  return apiRequest<AirQualityResponse>(`/air-quality/${encodeURIComponent(groundId)}?hours=${hours}`);
}

export async function fetchMicroclimate(groundId: string, hours = 48) {
  return apiRequest<MicroclimateResponse>(
    `/microclimate/${encodeURIComponent(groundId)}?hours=${hours}`
  );
}

export async function fetchMicroclimateCompare(groundIds: string[], hours = 48) {
  const params = new URLSearchParams({
    ground_ids: groundIds.join(","),
    hours: String(hours),
  });
  return apiRequest<MicroclimateComparisonResult>(`/microclimate/compare?${params.toString()}`);
}

export async function fetchHistoricalConditions(groundId: string, practiceHorizonHours = 24) {
  const params = new URLSearchParams({
    practice_horizon_hours: String(practiceHorizonHours),
  });
  return apiRequest<HistoricalConditionsResponse>(
    `/historical-conditions/${encodeURIComponent(groundId)}?${params.toString()}`
  );
}

export async function fetchPracticeWindows(
  groundId: string,
  params: { hours?: number; windowHours?: number; limit?: number } = {}
) {
  const q = new URLSearchParams();
  if (params.hours !== undefined) q.set("hours", String(params.hours));
  if (params.windowHours !== undefined) q.set("window_hours", String(params.windowHours));
  if (params.limit !== undefined) q.set("limit", String(params.limit));
  const qs = q.toString();
  return apiRequest<PracticeWindowsResult>(`/practice-windows/${encodeURIComponent(groundId)}${qs ? `?${qs}` : ""}`);
}

export async function fetchRecommendations(city: string) {
  return apiRequest<CityRecommendationsResult>(`/recommendations?city=${encodeURIComponent(city)}`);
}

// Externally discovered places are fetched separately from registered grounds.
// Only the device coordinates held in page memory are sent; allowed radii are 5, 10, 25 and 50 km.
export async function fetchNearbyPlaces(params: {
  latitude: number;
  longitude: number;
  radiusKm: SearchRadiusKm;
}) {
  const q = new URLSearchParams({
    latitude: String(params.latitude),
    longitude: String(params.longitude),
    radius_km: String(params.radiusKm),
  });
  return apiRequest<NearbyPlacesResult>(`/places/nearby?${q.toString()}`, {
    timeoutMs: 90000,
  });
}

// Environmental context for one discovered place is requested explicitly, never preloaded.
export async function fetchPlaceEnvironment(params: {
  latitude: number;
  longitude: number;
  name?: string;
}) {
  const q = new URLSearchParams({
    latitude: String(params.latitude),
    longitude: String(params.longitude),
  });
  if (params.name) q.set("name", params.name);
  return apiRequest<PlaceEnvironmentResult>(`/places/environment?${q.toString()}`);
}

export interface GeocodeResult {
  display_name: string | null;
  latitude: number;
  longitude: number;
  type: string | null;
  importance: number | null;
  city: string | null;
  country: string | null;
}

export async function fetchGeocodeSearch(q: string) {
  const params = new URLSearchParams({ q });
  return apiRequest<{ query: string; results: GeocodeResult[] }>(
    `/geocode/search?${params.toString()}`
  );
}

export async function reportDiscoveryIssue(payload: DiscoveryReportRequest) {
  return apiRequest<DiscoveryReportResult>("/places/reports", {
    method: "POST",
    body: payload,
  });
}

export async function subscribeNotifications(payload: NotificationSubscriptionRequest) {
  return apiRequest<NotificationSubscription>("/notifications/subscribe", {
    method: "POST",
    body: payload,
    requireAuth: isAuthRequired(),
  });
}

export async function unsubscribeNotifications(groundId: string) {
  return apiRequest<NotificationSubscription>(`/notifications/subscribe/${encodeURIComponent(groundId)}`, {
    method: "DELETE",
    requireAuth: isAuthRequired(),
  });
}

export async function createGround(payload: Record<string, unknown>) {
  return apiRequest<Ground>("/grounds", {
    method: "POST",
    body: payload,
    requireAuth: isAuthRequired(),
  });
}

export async function fetchPracticeSessionRecommendations(groundId: string, durationHours: number) {
  const q = new URLSearchParams({
    ground_id: groundId,
    duration_hours: String(durationHours),
  });
  return apiRequest<PracticeWindowRecommendations>(
    `/practice-sessions/recommendations?${q.toString()}`
  );
}

export async function createPracticeSession(payload: PracticeSessionCreateRequest) {
  return apiRequest<CreatePracticeSessionResult>("/practice-sessions", {
    method: "POST",
    body: payload,
    requireAuth: isAuthRequired(),
  });
}

export async function fetchPracticeSessions() {
  return apiRequest<PracticeSessionList>("/practice-sessions", { requireAuth: isAuthRequired() });
}

export async function fetchPracticeSession(sessionId: string) {
  return apiRequest<PracticeSession>(
    `/practice-sessions/${encodeURIComponent(sessionId)}`,
    { requireAuth: isAuthRequired() }
  );
}

export async function evaluatePracticeSessionReplan(sessionId: string) {
  return apiRequest<ReplanEvaluation>(
    `/practice-sessions/${encodeURIComponent(sessionId)}/replan`,
    { method: "POST", requireAuth: isAuthRequired() }
  );
}

export async function confirmPracticeSessionReplan(
  sessionId: string,
  payload: ReplanConfirmRequest
) {
  return apiRequest<ConfirmReplanResult>(
    `/practice-sessions/${encodeURIComponent(sessionId)}/replan/confirm`,
    { method: "POST", body: payload, requireAuth: isAuthRequired() }
  );
}

export async function fetchPracticeSessionReplanHistory(sessionId: string) {
  return apiRequest<ReplanHistoryResponse>(
    `/practice-sessions/${encodeURIComponent(sessionId)}/replan-history`,
    { requireAuth: isAuthRequired() }
  );
}

export async function fetchDiscoveredFacilities(status?: string) {
  const params = status ? `?status=${encodeURIComponent(status)}` : "";
  return apiRequest<{ count: number; facilities: any[] }>(`/grounds/discovered${params}`);
}

export async function fetchAdminDiscoveredFacilities(status?: string) {
  const params = status ? `?status=${encodeURIComponent(status)}` : "";
  return apiRequest<{ count: number; facilities: any[] }>(`/admin/grounds/discovered${params}`, {
    requireAuth: isAuthRequired(),
  });
}

export async function verifyDiscoveredFacility(discoveryId: string, notes?: string) {
  return apiRequest<any>(`/admin/grounds/discovered/${encodeURIComponent(discoveryId)}/verify`, {
    method: "POST",
    body: { notes },
    requireAuth: isAuthRequired(),
  });
}

export async function rejectDiscoveredFacility(discoveryId: string, notes?: string) {
  return apiRequest<any>(`/admin/grounds/discovered/${encodeURIComponent(discoveryId)}/reject`, {
    method: "POST",
    body: { notes },
    requireAuth: isAuthRequired(),
  });
}

export async function requestDiscoveredFacilityInfo(discoveryId: string, notes?: string) {
  return apiRequest<any>(`/admin/grounds/discovered/${encodeURIComponent(discoveryId)}/request-information`, {
    method: "POST",
    body: { notes },
    requireAuth: isAuthRequired(),
  });
}

export async function registerDiscoveredFacility(discoveryId: string, payload: Record<string, unknown>) {
  return apiRequest<any>(`/admin/grounds/discovered/${encodeURIComponent(discoveryId)}/register`, {
    method: "POST",
    body: payload,
    requireAuth: isAuthRequired(),
  });
}

export async function fetchEnvironmentalCoverage(groundId: string, params: { forecastHorizonHours?: number; historicalRangeDays?: number } = {}) {
  const q = new URLSearchParams();
  if (params.forecastHorizonHours !== undefined) q.set("forecast_horizon_hours", String(params.forecastHorizonHours));
  if (params.historicalRangeDays !== undefined) q.set("historical_range_days", String(params.historicalRangeDays));
  const qs = q.toString();
  return apiRequest<any>(`/environmental-coverage/${encodeURIComponent(groundId)}${qs ? `?${qs}` : ""}`);
}

export async function fetchEnvironmentalCoverageCity(city: string, params: { forecastHorizonHours?: number; historicalRangeDays?: number } = {}) {
  const q = new URLSearchParams({ city });
  if (params.forecastHorizonHours !== undefined) q.set("forecast_horizon_hours", String(params.forecastHorizonHours));
  if (params.historicalRangeDays !== undefined) q.set("historical_range_days", String(params.historicalRangeDays));
  return apiRequest<any>(`/environmental-coverage?${q.toString()}`);
}

export async function fetchEnvironmentalCoverageCompare(groundIds: string[], params: { forecastHorizonHours?: number; historicalRangeDays?: number } = {}) {
  const q = new URLSearchParams({ ground_ids: groundIds.join(",") });
  if (params.forecastHorizonHours !== undefined) q.set("forecast_horizon_hours", String(params.forecastHorizonHours));
  if (params.historicalRangeDays !== undefined) q.set("historical_range_days", String(params.historicalRangeDays));
  return apiRequest<any>(`/environmental-coverage/compare?${q.toString()}`);
}

export async function fetchForecastAccuracy(groundId: string, params: { variable?: string; start?: string; end?: string; forecastHorizon?: number } = {}) {
  const q = new URLSearchParams();
  if (params.variable) q.set("variable", params.variable);
  if (params.start) q.set("start", params.start);
  if (params.end) q.set("end", params.end);
  if (params.forecastHorizon !== undefined) q.set("forecast_horizon", String(params.forecastHorizon));
  const qs = q.toString();
  return apiRequest<any>(`/forecast-accuracy/${encodeURIComponent(groundId)}${qs ? `?${qs}` : ""}`);
}

export async function fetchForecastAccuracyCity(city: string, params: { variable?: string; start?: string; end?: string; forecastHorizon?: number } = {}) {
  const q = new URLSearchParams({ city });
  if (params.variable) q.set("variable", params.variable);
  if (params.start) q.set("start", params.start);
  if (params.end) q.set("end", params.end);
  if (params.forecastHorizon !== undefined) q.set("forecast_horizon", String(params.forecastHorizon));
  return apiRequest<any>(`/forecast-accuracy?${q.toString()}`);
}

export async function fetchForecastAccuracyHistory(groundId: string, params: { variable?: string; start?: string; end?: string; limit?: number; cursor?: string; forecastHorizon?: number } = {}) {
  const q = new URLSearchParams();
  if (params.variable) q.set("variable", params.variable);
  if (params.start) q.set("start", params.start);
  if (params.end) q.set("end", params.end);
  if (params.limit !== undefined) q.set("limit", String(params.limit));
  if (params.cursor) q.set("cursor", params.cursor);
  if (params.forecastHorizon !== undefined) q.set("forecast_horizon", String(params.forecastHorizon));
  const qs = q.toString();
  return apiRequest<any>(`/forecast-accuracy/${encodeURIComponent(groundId)}/history${qs ? `?${qs}` : ""}`);
}

export async function fetchForecastAccuracyByHorizon(groundId: string, params: { variable?: string; start?: string; end?: string } = {}) {
  const q = new URLSearchParams();
  if (params.variable) q.set("variable", params.variable);
  if (params.start) q.set("start", params.start);
  if (params.end) q.set("end", params.end);
  const qs = q.toString();
  return apiRequest<any>(`/forecast-accuracy/${encodeURIComponent(groundId)}/by-horizon${qs ? `?${qs}` : ""}`);
}
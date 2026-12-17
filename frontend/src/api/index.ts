import { apiRequest } from "./client";
import { isAuthRequired } from "../auth/config";
import type {
  AirQualityResponse,
  CityRecommendationsResult,
  ConfirmReplanResult,
  CreatePracticeSessionResult,
  Ground,
  GroundComparisonResult,
  HealthResult,
  HistoricalConditionsResponse,
  MicroclimateComparisonResult,
  MicroclimateResponse,
  NotificationSubscription,
  NotificationSubscriptionRequest,
  PracticeSession,
  PracticeSessionCreateRequest,
  PracticeSessionList,
  PracticeWindowRecommendations,
  PracticeWindowsResult,
  ReplanConfirmRequest,
  ReplanEvaluation,
  ReplanHistoryResponse,
} from "../types";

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
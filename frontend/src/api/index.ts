import { apiRequest } from "./client";
import type {
  AirQualityResponse,
  CityRecommendationsResult,
  Ground,
  GroundComparisonResult,
  HealthResult,
  NotificationSubscription,
  NotificationSubscriptionRequest,
  PracticeWindowsResult,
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
    requireAuth: true,
  });
}

export async function unsubscribeNotifications(groundId: string) {
  return apiRequest<NotificationSubscription>(`/notifications/subscribe/${encodeURIComponent(groundId)}`, {
    method: "DELETE",
    requireAuth: true,
  });
}

export async function createGround(payload: Record<string, unknown>) {
  return apiRequest<Ground>("/grounds", { method: "POST", body: payload, requireAuth: true });
}
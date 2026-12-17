// Central API client for the VAYORA backend.
// Base URL comes from VITE_API_BASE_URL. No production URL is hardcoded.

export type DataMode = "mock" | "live" | "unknown";

export interface ApiMeta {
  request_id: string;
  data_mode: DataMode;
  generated_at: string;
}

export interface ApiSuccess<T> {
  data: T;
  meta: ApiMeta;
  message?: string;
}

export interface ApiErrorBody {
  error: {
    code: string;
    message: string;
    details: unknown;
  };
  meta?: ApiMeta;
}

export class ApiClientError extends Error {
  code: string;
  status: number;
  details: unknown;
  meta?: ApiMeta;

  constructor(params: { code: string; message: string; status: number; details?: unknown; meta?: ApiMeta }) {
    super(params.message);
    this.name = "ApiClientError";
    this.code = params.code;
    this.status = params.status;
    this.details = params.details ?? null;
    this.meta = params.meta;
  }
}

const DEFAULT_TIMEOUT_MS = 15000;

export function getApiBaseUrl(): string {
  const raw = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim();
  if (raw) return raw.replace(/\/+$/, "");
  // Local development keeps a convenience default. Production builds must set
  // VITE_API_BASE_URL explicitly instead of silently calling localhost.
  if (import.meta.env.DEV) return "http://127.0.0.1:8000";
  return "";
}

function newRequestId(): string {
  try {
    return crypto.randomUUID();
  } catch {
    return `${Date.now()}-${Math.random().toString(16).slice(2)}`;
  }
}

// Token getter is injected by the auth module to avoid circular imports.
let tokenGetter: (() => string | null) | null = null;
export function setTokenGetter(getter: () => string | null): void {
  tokenGetter = getter;
}

// Unauthorized handler is injected by the auth module so an expired/invalid
// session can clear in-memory state and return the user to sign-in safely.
let unauthorizedHandler: (() => void) | null = null;
export function setUnauthorizedHandler(handler: (() => void) | null): void {
  unauthorizedHandler = handler;
}

export interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  timeoutMs?: number;
  signal?: AbortSignal;
  headers?: Record<string, string>;
  // Protected endpoints require a valid in-memory token before any request is sent.
  requireAuth?: boolean;
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<ApiSuccess<T>> {
  const { method = "GET", body, timeoutMs = DEFAULT_TIMEOUT_MS, signal, headers = {}, requireAuth = false } = options;

  const baseUrl = getApiBaseUrl();
  if (!baseUrl) {
    throw new ApiClientError({
      code: "CONFIGURATION_ERROR",
      message: "VITE_API_BASE_URL is not configured for this build.",
      status: 0,
      details: null,
    });
  }
  const url = `${baseUrl}${path.startsWith("/") ? path : `/${path}`}`;
  const token = tokenGetter ? tokenGetter() : null;
  if (requireAuth && !token) {
    throw new ApiClientError({
      code: "UNAUTHENTICATED",
      message: "Authentication is required. Sign in to continue.",
      status: 401,
      details: null,
    });
  }

  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), timeoutMs);
  if (signal) {
    if (signal.aborted) controller.abort();
    else signal.addEventListener("abort", () => controller.abort(), { once: true });
  }

  const requestHeaders: Record<string, string> = {
    Accept: "application/json",
    "X-Request-ID": newRequestId(),
    ...headers,
  };
  if (body !== undefined) requestHeaders["Content-Type"] = "application/json";
  if (token) requestHeaders["Authorization"] = `Bearer ${token}`;

  let response: Response;
  try {
    response = await fetch(url, {
      method,
      headers: requestHeaders,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal: controller.signal,
    });
  } catch (err) {
    clearTimeout(timeout);
    if ((err as Error)?.name === "AbortError") {
      throw new ApiClientError({
        code: "REQUEST_TIMEOUT",
        message: "The request timed out. Please try again.",
        status: 0,
        details: null,
      });
    }
    throw new ApiClientError({
      code: "NETWORK_ERROR",
      message: "Unable to reach the API. Check your connection and API URL.",
      status: 0,
      details: err instanceof Error ? err.message : String(err),
    });
  }
  clearTimeout(timeout);

  const text = await response.text();
  let parsed: unknown = null;
  if (text) {
    try {
      parsed = JSON.parse(text);
    } catch {
      parsed = null;
    }
  }

  if (!response.ok) {
    if (response.status === 401) {
      try {
        unauthorizedHandler?.();
      } catch {
        // Never let auth cleanup mask the API error returned to the caller.
      }
    }
    const bodyErr = (parsed as ApiErrorBody | null) ?? null;
    throw new ApiClientError({
      code: bodyErr?.error?.code ?? `HTTP_${response.status}`,
      message: bodyErr?.error?.message ?? `Request failed with status ${response.status}.`,
      status: response.status,
      details: bodyErr?.error?.details ?? null,
      meta: bodyErr?.meta,
    });
  }

  const success = parsed as ApiSuccess<T> | null;
  if (!success || typeof success !== "object" || !("data" in success)) {
    throw new ApiClientError({
      code: "INVALID_RESPONSE",
      message: "The API returned an unexpected response.",
      status: response.status,
      details: parsed,
    });
  }
  return success;
}
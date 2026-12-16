import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { apiRequest, setTokenGetter } from "../api/client";
import { createGround } from "../api";

function mockResponse(status: number, body: unknown, ok = status >= 200 && status < 300) {
  return {
    ok,
    status,
    text: async () => (body === null ? "" : JSON.stringify(body)),
  } as Response;
}

describe("apiRequest", () => {
  beforeEach(() => {
    setTokenGetter(() => "secret-token");
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("returns data on success", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(mockResponse(200, { data: { ok: true }, meta: { request_id: "r1", data_mode: "mock", generated_at: "now" } })));
    const result = await apiRequest<{ ok: boolean }>("/health");
    expect(result.data.ok).toBe(true);
  });

  it("sends bearer token", async () => {
    const fetchMock = vi.fn().mockResolvedValue(mockResponse(200, { data: {}, meta: { request_id: "r", data_mode: "mock", generated_at: "now" } }));
    vi.stubGlobal("fetch", fetchMock);
    await apiRequest("/health");
    expect(fetchMock).toHaveBeenCalledWith(expect.any(String), expect.objectContaining({
      headers: expect.objectContaining({ Authorization: "Bearer secret-token" }),
    }));
  });

  it("omits authorization when no token", async () => {
    setTokenGetter(() => null);
    const fetchMock = vi.fn().mockResolvedValue(mockResponse(200, { data: {}, meta: { request_id: "r", data_mode: "mock", generated_at: "now" } }));
    vi.stubGlobal("fetch", fetchMock);
    await apiRequest("/health");
    const headers = fetchMock.mock.calls[0][1].headers;
    expect(headers.Authorization).toBeUndefined();
  });

  it("does not send a protected request without a token", async () => {
    setTokenGetter(() => null);
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    await expect(apiRequest("/notifications/subscribe", { method: "POST", body: {}, requireAuth: true })).rejects.toMatchObject({
      status: 401,
      code: "UNAUTHENTICATED",
    });
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("does not call protected API helper without a token", async () => {
    setTokenGetter(() => null);
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    await expect(createGround({ ground_name: "Demo" })).rejects.toMatchObject({
      status: 401,
      code: "UNAUTHENTICATED",
    });
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("throws 401 envelope", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(mockResponse(401, { error: { code: "UNAUTHENTICATED", message: "Authentication is required.", details: null } })));
    await expect(apiRequest("/x")).rejects.toMatchObject({ status: 401, code: "UNAUTHENTICATED" });
  });

  it("throws 403 envelope", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(mockResponse(403, { error: { code: "FORBIDDEN", message: "Forbidden.", details: null } })));
    await expect(apiRequest("/x")).rejects.toMatchObject({ status: 403, code: "FORBIDDEN" });
  });

  it("throws 404 envelope", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(mockResponse(404, { error: { code: "NOT_FOUND", message: "Missing.", details: null } })));
    await expect(apiRequest("/x")).rejects.toMatchObject({ status: 404, code: "NOT_FOUND" });
  });

  it("throws 422 envelope", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(mockResponse(422, { error: { code: "VALIDATION_ERROR", message: "Invalid.", details: [] } })));
    await expect(apiRequest("/x")).rejects.toMatchObject({ status: 422, code: "VALIDATION_ERROR" });
  });

  it("throws 500 envelope", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(mockResponse(500, { error: { code: "INTERNAL_ERROR", message: "Server error.", details: null } })));
    await expect(apiRequest("/x")).rejects.toMatchObject({ status: 500, code: "INTERNAL_ERROR" });
  });

  it("throws network error", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    await expect(apiRequest("/x")).rejects.toMatchObject({ code: "NETWORK_ERROR", status: 0 });
  });

  it("throws timeout", async () => {
    vi.stubGlobal("fetch", vi.fn().mockImplementation((_url, init) => new Promise((_resolve, reject) => {
      init.signal.addEventListener("abort", () => {
        const err = new Error("Aborted");
        err.name = "AbortError";
        reject(err);
      });
    })));
    await expect(apiRequest("/x", { timeoutMs: 1 })).rejects.toMatchObject({ code: "REQUEST_TIMEOUT", status: 0 });
  });

  it("throws malformed response", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      text: async () => "not json",
    } as Response));
    await expect(apiRequest("/x")).rejects.toMatchObject({ code: "INVALID_RESPONSE" });
  });

  it("does not expose token in error message", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("secret-token leaked")));
    try {
      await apiRequest("/x");
    } catch (err) {
      expect((err as Error).message).not.toContain("secret-token");
    }
  });
});
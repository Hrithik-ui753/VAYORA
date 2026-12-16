import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  getCognitoConfig: vi.fn(),
}));

vi.mock("../auth/config", () => ({
  getCognitoConfig: mocks.getCognitoConfig,
}));

import { clearTokens, getAccessToken, getIdToken, refreshSession, signIn } from "../auth/cognito";

function authResponse(overrides: Record<string, unknown> = {}) {
  return {
    ok: true,
    status: 200,
    text: async () =>
      JSON.stringify({
        AuthenticationResult: {
          AccessToken: "access-token-secret",
          IdToken: "id-token-secret",
          RefreshToken: "refresh-token-secret",
          ExpiresIn: 3600,
          ...overrides,
        },
      }),
  } as Response;
}

describe("Cognito client security", () => {
  const config = {
    region: "ap-south-1",
    userPoolId: "ap-south-1_TestPool",
    appClientId: "client123",
    domain: "",
  };

  beforeEach(() => {
    clearTokens();
    mocks.getCognitoConfig.mockReset();
    mocks.getCognitoConfig.mockReturnValue(config);
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
    clearTokens();
  });

  it("keeps tokens in memory and uses the access token for API requests", async () => {
    const storageSet = vi.spyOn(Storage.prototype, "setItem");
    const consoleSpies = (["log", "info", "warn", "error", "debug"] as const).map((method) =>
      vi.spyOn(console, method).mockImplementation(() => undefined)
    );
    const fetchMock = vi.fn().mockResolvedValue(authResponse());
    vi.stubGlobal("fetch", fetchMock);

    await signIn("user@example.com", "super-secret-password");

    expect(getAccessToken()).toBe("access-token-secret");
    expect(getIdToken()).toBe("id-token-secret");
    expect(getAccessToken()).not.toBe(getIdToken());
    expect(storageSet).not.toHaveBeenCalled();
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
    for (const spy of consoleSpies) {
      const calls = JSON.stringify(spy.mock.calls);
      expect(calls).not.toContain("super-secret-password");
      expect(calls).not.toContain("access-token-secret");
      expect(calls).not.toContain("id-token-secret");
      expect(spy).not.toHaveBeenCalled();
    }
  });

  it("returns no access token after expiry", async () => {
    let now = 1_000_000;
    const dateNow = vi.spyOn(Date, "now").mockImplementation(() => now);
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(authResponse({ ExpiresIn: 60 })));

    await signIn("user@example.com", "password");
    expect(getAccessToken()).toBe("access-token-secret");

    now += 61_000;
    expect(getAccessToken()).toBeNull();
    expect(getIdToken()).toBeNull();
    dateNow.mockRestore();
  });

  it("clears in-memory tokens on logout", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(authResponse()));
    await signIn("user@example.com", "password");
    expect(getAccessToken()).not.toBeNull();
    clearTokens();
    expect(getAccessToken()).toBeNull();
    expect(getIdToken()).toBeNull();
  });

  it("fails with a clear setup error when Cognito is not configured", async () => {
    mocks.getCognitoConfig.mockReturnValue(null);
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    await expect(signIn("user@example.com", "password")).rejects.toThrow("Authentication is not configured.");
    expect(fetchMock).not.toHaveBeenCalled();
    expect(getAccessToken()).toBeNull();
  });

  it("does not log password or tokens on failed login", async () => {
    const consoleSpies = (["log", "info", "warn", "error", "debug"] as const).map((method) =>
      vi.spyOn(console, method).mockImplementation(() => undefined)
    );
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 400,
        text: async () => JSON.stringify({ message: "Incorrect username or password." }),
      } as Response)
    );
    await expect(signIn("user@example.com", "super-secret-password")).rejects.toThrow(
      "Incorrect username or password."
    );
    for (const spy of consoleSpies) {
      const calls = JSON.stringify(spy.mock.calls);
      expect(calls).not.toContain("super-secret-password");
      expect(spy).not.toHaveBeenCalled();
    }
  });

  it("refreshes the access token in memory and updates expiry", async () => {
    let now = 1_000_000;
    const dateNow = vi.spyOn(Date, "now").mockImplementation(() => now);
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(authResponse({ ExpiresIn: 30 })));
    await signIn("user@example.com", "password");

    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        authResponse({ AccessToken: "refreshed-access-token", IdToken: undefined, ExpiresIn: 120 })
      )
    );
    now += 31_000;
    const refreshed = await refreshSession();
    expect(refreshed?.accessToken).toBe("refreshed-access-token");
    expect(getAccessToken()).toBe("refreshed-access-token");
    dateNow.mockRestore();
  });
});
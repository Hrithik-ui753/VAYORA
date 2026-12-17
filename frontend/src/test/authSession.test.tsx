import { StrictMode } from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../auth";
import { ProtectedRoute } from "../routes";
import { AppShell } from "../layouts/AppShell";
import { LoginPage } from "../pages/LoginPage";
import { apiRequest } from "../api/client";

const mocks = vi.hoisted(() => ({
  configured: true,
  required: true,
  token: null as string | null,
  clearCount: 0,
  signIn: vi.fn(),
}));

vi.mock("../auth/config", () => ({
  getCognitoConfig: () =>
    mocks.configured
      ? { region: "ap-south-1", userPoolId: "test-pool", appClientId: "test-client", domain: "" }
      : null,
  isAuthConfigured: () => mocks.configured,
  isAuthRequired: () => mocks.required,
}));

vi.mock("../auth/cognito", () => ({
  getAccessToken: () => mocks.token,
  clearTokens: () => {
    mocks.token = null;
    mocks.clearCount += 1;
  },
  signIn: (email: string, password: string) => mocks.signIn(email, password),
}));

function HistoryProbe() {
  const navigate = useNavigate();
  const location = useLocation();
  return (
    <div>
      <span data-testid="location">{`${location.pathname}${location.search}`}</span>
      <button type="button" onClick={() => navigate(-1)}>
        Test browser back
      </button>
      <button type="button" onClick={() => navigate("/dashboard")}>
        Test navigate dashboard
      </button>
    </div>
  );
}

function renderApp(initialEntry = "/dashboard", strict = false) {
  const app = (
    <MemoryRouter initialEntries={[initialEntry]}>
      <HistoryProbe />
      <AuthProvider>
        <Routes>
          <Route path="/" element={<AppShell />}>
            <Route element={<ProtectedRoute />}>
              <Route path="dashboard" element={<p>Protected dashboard content</p>} />
              <Route path="grounds" element={<p>Protected grounds content</p>} />
            </Route>
            <Route path="login" element={<LoginPage />} />
          </Route>
        </Routes>
      </AuthProvider>
    </MemoryRouter>
  );
  return render(strict ? <StrictMode>{app}</StrictMode> : app);
}

describe("Phase 6.3.1 auth session and protected routing", () => {
  beforeEach(() => {
    mocks.configured = true;
    mocks.required = true;
    mocks.token = null;
    mocks.clearCount = 0;
    mocks.signIn.mockReset();
    mocks.signIn.mockImplementation(async () => {
      mocks.token = "access-token-secret";
      return { accessToken: "access-token-secret", idToken: null, refreshToken: null, expiresIn: 3600 };
    });
  });

  afterEach(() => {
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
    localStorage.clear();
    sessionStorage.clear();
  });

  it("allows local development mode and labels it without a fake account", async () => {
    mocks.configured = false;
    mocks.required = false;
    const user = userEvent.setup();
    renderApp("/dashboard");
    expect(screen.getByText("Protected dashboard content")).toBeInTheDocument();
    expect(screen.getByTestId("location")).toHaveTextContent("/dashboard");
    const trigger = screen.getAllByRole("button", { name: /account menu — local mode/i })[0];
    await user.click(trigger);
    const panel = screen.getByRole("group", { name: "Account menu" });
    expect(within(panel).getByText(/No account is signed in/i)).toBeInTheDocument();
    expect(within(panel).queryByRole("button", { name: "Sign out" })).not.toBeInTheDocument();
    expect(within(panel).queryByText(/@/)).not.toBeInTheDocument();
  });

  it("redirects unauthenticated visitors to login and returns them to the requested route after sign-in", async () => {
    const user = userEvent.setup();
    renderApp("/grounds?city=Mumbai");
    await waitFor(() => expect(screen.getByTestId("location")).toHaveTextContent("/login"));
    expect(screen.queryByText("Protected grounds content")).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Sign in to VAYORA" })).toBeInTheDocument();

    await user.type(screen.getByLabelText(/email/i), "coach@example.com");
    await user.type(screen.getByLabelText(/password/i), "password123");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    await waitFor(() => expect(screen.getByText("Protected grounds content")).toBeInTheDocument());
    expect(screen.getByTestId("location")).toHaveTextContent("/grounds?city=Mumbai");
    expect(mocks.signIn).toHaveBeenCalledWith("coach@example.com", "password123");

    const trigger = screen.getAllByRole("button", { name: /account menu — coach@example\.com/i })[0];
    await user.click(trigger);
    const panel = screen.getByRole("group", { name: "Account menu" });
    expect(within(panel).getByText("coach@example.com")).toBeInTheDocument();
    expect(within(panel).getByRole("button", { name: "Sign out" })).toBeInTheDocument();

    const storage = JSON.stringify({
      local: Object.entries(localStorage),
      session: Object.entries(sessionStorage),
    });
    expect(storage).not.toMatch(/access-token-secret|coach@example\.com/i);
  });

  it("signs out to login, clears session state, and keeps protected routes blocked on back navigation", async () => {
    mocks.token = "initial-token";
    const user = userEvent.setup();
    renderApp("/dashboard");
    expect(screen.getByText("Protected dashboard content")).toBeInTheDocument();

    const trigger = screen.getAllByRole("button", { name: /account menu — signed in/i })[0];
    await user.click(trigger);
    const panel = screen.getByRole("group", { name: "Account menu" });
    await user.click(within(panel).getByRole("button", { name: "Sign out" }));

    await waitFor(() => expect(screen.getByTestId("location")).toHaveTextContent("/login"));
    expect(screen.queryByText("Protected dashboard content")).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Sign in to VAYORA" })).toBeInTheDocument();
    expect(mocks.token).toBeNull();
    expect(mocks.clearCount).toBeGreaterThan(0);

    await user.click(screen.getByRole("button", { name: "Test browser back" }));
    expect(screen.getByTestId("location")).toHaveTextContent("/login");
    expect(screen.queryByText("Protected dashboard content")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Test navigate dashboard" }));
    await waitFor(() => expect(screen.getByTestId("location")).toHaveTextContent("/login"));
    expect(screen.queryByText("Protected dashboard content")).not.toBeInTheDocument();
  });

  it("detects an expired in-memory token on focus and explains it on the login page", async () => {
    mocks.token = "initial-token";
    const user = userEvent.setup();
    renderApp("/dashboard");
    expect(screen.getByText("Protected dashboard content")).toBeInTheDocument();

    act(() => {
      mocks.token = null;
      window.dispatchEvent(new Event("focus"));
    });

    await waitFor(() => expect(screen.getByTestId("location")).toHaveTextContent("/login"));
    expect(screen.queryByText("Protected dashboard content")).not.toBeInTheDocument();
    expect(screen.getByText("Session expired")).toBeInTheDocument();
    expect(screen.getByText("Your session has expired. Sign in again to continue.")).toBeInTheDocument();
    expect(mocks.clearCount).toBeGreaterThan(0);

    await user.type(screen.getByLabelText(/email/i), "coach@example.com");
    await user.type(screen.getByLabelText(/password/i), "password123");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => expect(screen.getByText("Protected dashboard content")).toBeInTheDocument());
    expect(screen.getByTestId("location")).toHaveTextContent("/dashboard");
  });

  it("clears the session and redirects on an API 401 response", async () => {
    mocks.token = "initial-token";
    vi.stubEnv("VITE_API_BASE_URL", "http://test.local");
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 401,
        text: async () =>
          JSON.stringify({
            error: { code: "UNAUTHENTICATED", message: "Authentication required.", details: null },
          }),
      } as Response)
    );
    renderApp("/dashboard", true);
    expect(screen.getByText("Protected dashboard content")).toBeInTheDocument();

    await act(async () => {
      await expect(apiRequest("/protected")).rejects.toMatchObject({ status: 401 });
    });

    await waitFor(() => expect(screen.getByTestId("location")).toHaveTextContent("/login"));
    expect(screen.queryByText("Protected dashboard content")).not.toBeInTheDocument();
    expect(screen.getByText("Session expired")).toBeInTheDocument();
    expect(mocks.token).toBeNull();
    expect(mocks.clearCount).toBeGreaterThan(0);
  });
});

import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../auth";
import { LoginPage } from "../pages/LoginPage";

const mocks = vi.hoisted(() => ({
  configured: false,
  getAccessToken: vi.fn((): string | null => null),
  clearTokens: vi.fn(),
  signIn: vi.fn(),
}));

vi.mock("../auth/config", () => ({
  getCognitoConfig: () => null,
  isAuthConfigured: () => mocks.configured,
  isAuthRequired: () => mocks.configured,
}));

vi.mock("../auth/cognito", () => ({
  getAccessToken: () => mocks.getAccessToken(),
  clearTokens: () => mocks.clearTokens(),
  signIn: (email: string, password: string) => mocks.signIn(email, password),
}));

function renderPage() {
  return render(
    <MemoryRouter initialEntries={["/login"]}>
      <AuthProvider>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/dashboard" element={<p>Dashboard page</p>} />
        </Routes>
      </AuthProvider>
    </MemoryRouter>
  );
}

describe("LoginPage", () => {
  beforeEach(() => {
    mocks.configured = false;
    mocks.getAccessToken.mockReset();
    mocks.getAccessToken.mockReturnValue(null);
    mocks.clearTokens.mockReset();
    mocks.signIn.mockReset();
  });

  it("explains unconfigured auth and shows an accessible validation alert", async () => {
    const user = userEvent.setup();
    renderPage();
    expect(screen.getByText("Authentication is not configured")).toBeInTheDocument();
    expect(screen.getByText(/Local mode: authentication is disabled/)).toBeInTheDocument();
    expect(screen.getByText(/No account is signed in/)).toBeInTheDocument();
    const email = screen.getByLabelText(/email/i);
    const password = screen.getByLabelText(/password/i);
    expect(email).toHaveAttribute("autocomplete", "email");
    expect(password).toHaveAttribute("autocomplete", "current-password");
    expect(email).not.toBeRequired();
    expect(password).not.toBeRequired();

    await user.click(screen.getByRole("button", { name: "Sign in" }));
    const alert = screen.getByRole("alert");
    expect(alert).toHaveTextContent("Authentication is not configured. Set VITE_COGNITO_USER_POOL_ID");
    expect(email).toHaveAttribute("aria-invalid", "true");
    expect(email).toHaveAttribute("aria-describedby", "login-error");
    expect(screen.getByRole("link", { name: "Continue to dashboard" })).toHaveAttribute("href", "/dashboard");
    expect(mocks.signIn).not.toHaveBeenCalled();
  });

  it("signs in with configured Cognito and navigates to the dashboard", async () => {
    mocks.configured = true;
    mocks.signIn.mockResolvedValue(undefined);
    const user = userEvent.setup();
    renderPage();
    expect(screen.queryByText("Authentication is not configured")).not.toBeInTheDocument();
    const email = screen.getByLabelText(/email/i);
    const password = screen.getByLabelText(/password/i);
    expect(email).toBeRequired();
    expect(password).toBeRequired();
    await user.type(email, "coach@example.com");
    await user.type(password, "password123");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(mocks.signIn).toHaveBeenCalledWith("coach@example.com", "password123");
    await waitFor(() => expect(screen.getByText("Dashboard page")).toBeInTheDocument());
  });

  it("surfaces sign-in failures as an alert", async () => {
    mocks.configured = true;
    mocks.signIn.mockRejectedValue(new Error("Incorrect username or password."));
    const user = userEvent.setup();
    renderPage();
    await user.type(screen.getByLabelText(/email/i), "coach@example.com");
    await user.type(screen.getByLabelText(/password/i), "wrong");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent("Incorrect username or password.")
    );
    expect(screen.getByLabelText(/email/i)).toHaveAttribute("aria-invalid", "true");
  });
});

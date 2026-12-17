import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AuthProvider, useAuth } from "../auth";

const signInMock = vi.fn();
const clearTokensMock = vi.fn();
const getAccessTokenMock = vi.fn((): string | null => null);

vi.mock("../auth/cognito", () => ({
  clearTokens: () => clearTokensMock(),
  getAccessToken: () => getAccessTokenMock(),
  signIn: (email: string, password: string) => signInMock(email, password),
}));

vi.mock("../auth/config", () => ({
  getCognitoConfig: () => null,
  isAuthConfigured: () => false,
  isAuthRequired: () => false,
}));

function AuthConsumer() {
  const auth = useAuth();
  return (
    <div>
      <span data-testid="configured">{String(auth.isConfigured)}</span>
      <span data-testid="authenticated">{String(auth.isAuthenticated)}</span>
      <span data-testid="email">{auth.userEmail ?? ""}</span>
      <button type="button" onClick={() => auth.signIn("user@example.com", "password").catch(() => undefined)}>
        Sign in
      </button>
      <button type="button" onClick={auth.signOut}>Sign out</button>
    </div>
  );
}

describe("AuthContext", () => {
  beforeEach(() => {
    signInMock.mockReset();
    clearTokensMock.mockReset();
    getAccessTokenMock.mockReturnValue(null);
  });

  it("is unauthenticated when Cognito is not configured", () => {
    render(
      <AuthProvider>
        <AuthConsumer />
      </AuthProvider>
    );
    expect(screen.getByTestId("configured")).toHaveTextContent("false");
    expect(screen.getByTestId("authenticated")).toHaveTextContent("false");
  });

  it("handles login failure", async () => {
    signInMock.mockRejectedValue(new Error("Incorrect username or password."));
    const user = userEvent.setup();
    render(
      <AuthProvider>
        <AuthConsumer />
      </AuthProvider>
    );
    await user.click(screen.getByText("Sign in"));
    await waitFor(() => expect(signInMock).toHaveBeenCalled());
    expect(screen.getByTestId("authenticated")).toHaveTextContent("false");
  });

  it("clears state on logout", async () => {
    getAccessTokenMock.mockReturnValue("token");
    signInMock.mockResolvedValue({ accessToken: "token", idToken: null, refreshToken: null, expiresIn: 3600 });
    const user = userEvent.setup();
    render(
      <AuthProvider>
        <AuthConsumer />
      </AuthProvider>
    );
    await user.click(screen.getByText("Sign in"));
    await waitFor(() => expect(screen.getByTestId("authenticated")).toHaveTextContent("true"));
    await user.click(screen.getByText("Sign out"));
    expect(screen.getByTestId("authenticated")).toHaveTextContent("false");
    expect(screen.getByTestId("email")).toHaveTextContent("");
    expect(clearTokensMock).toHaveBeenCalled();
  });
});
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../auth";
import { AppShell } from "../layouts/AppShell";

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
  signIn: (...args: unknown[]) => mocks.signIn(...args),
}));

function renderShell(initialEntry = "/dashboard") {
  return render(
    <MemoryRouter initialEntries={[initialEntry]}>
      <AuthProvider>
        <Routes>
          <Route path="/" element={<AppShell />}>
            <Route path="dashboard" element={<p>Dashboard content</p>} />
            <Route path="grounds" element={<p>Grounds content</p>} />
            <Route path="login" element={<p>Login content</p>} />
          </Route>
        </Routes>
      </AuthProvider>
    </MemoryRouter>
  );
}

describe("AppShell", () => {
  beforeEach(() => {
    localStorage.clear();
    mocks.configured = false;
    mocks.getAccessToken.mockReset();
    mocks.getAccessToken.mockReturnValue(null);
    mocks.clearTokens.mockReset();
    mocks.signIn.mockReset();
  });

  afterEach(() => {
    localStorage.clear();
  });

  it("renders a skip link targeting the main content landmark", () => {
    renderShell();
    const skip = screen.getByRole("link", { name: "Skip to main content" });
    expect(skip).toHaveAttribute("href", "#main-content");
    expect(screen.getByRole("main")).toHaveAttribute("id", "main-content");
    expect(screen.getByText("Dashboard content")).toBeInTheDocument();
  });

  it("keeps accessible names on collapsed sidebar navigation links", () => {
    localStorage.setItem("vayora.sidebar.collapsed", "1");
    renderShell();
    const dashboard = screen.getByRole("link", { name: "Dashboard" });
    expect(dashboard).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "Practice sessions" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Expand sidebar" })).toBeInTheDocument();
  });

  it("opens the mobile drawer as a dialog, locks scroll, closes on Escape, and restores focus", async () => {
    const user = userEvent.setup();
    renderShell();
    const trigger = screen.getByRole("button", { name: "Open navigation" });
    expect(trigger).toHaveAttribute("aria-controls", "mobile-navigation");
    expect(trigger).toHaveAttribute("aria-expanded", "false");

    await user.click(trigger);
    expect(trigger).toHaveAttribute("aria-expanded", "true");
    const dialog = screen.getByRole("dialog", { name: "Navigation menu" });
    expect(dialog).toHaveAttribute("aria-modal", "true");
    expect(dialog).toHaveAttribute("id", "mobile-navigation");
    expect(screen.getByRole("button", { name: "Close navigation" })).toHaveFocus();
    expect(document.body.style.overflow).toBe("hidden");

    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog", { name: "Navigation menu" })).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
    expect(document.body.style.overflow).toBe("");
  });

  it("moves focus to main content after navigating from the mobile drawer", async () => {
    const user = userEvent.setup();
    renderShell();
    await user.click(screen.getByRole("button", { name: "Open navigation" }));
    const dialog = screen.getByRole("dialog", { name: "Navigation menu" });
    await user.click(within(dialog).getByRole("link", { name: "Grounds" }));
    expect(screen.queryByRole("dialog", { name: "Navigation menu" })).not.toBeInTheDocument();
    expect(screen.getByText("Grounds content")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("main")).toHaveFocus());
  });

  it("opens the account menu in local mode without inventing an account", async () => {
    const user = userEvent.setup();
    renderShell();
    const trigger = screen.getAllByRole("button", { name: /account menu — local mode/i })[0];
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    await user.click(trigger);
    expect(trigger).toHaveAttribute("aria-expanded", "true");
    const panel = screen.getByRole("group", { name: "Account menu" });
    expect(within(panel).getByText("Local mode")).toBeInTheDocument();
    expect(
      within(panel).getByText("Authentication is disabled in this development environment. No account is signed in.")
    ).toBeInTheDocument();
    expect(within(panel).getByRole("link", { name: "View sign-in setup" })).toHaveAttribute("href", "/login");
    expect(within(panel).queryByRole("button", { name: "Sign out" })).not.toBeInTheDocument();
    expect(within(panel).queryByText(/@/)).not.toBeInTheDocument();

    await user.keyboard("{Escape}");
    expect(screen.queryByRole("group", { name: "Account menu" })).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
  });

  it("shows sign-out inside the account menu when authenticated and signs out to login", async () => {
    mocks.configured = true;
    mocks.getAccessToken.mockReturnValue("token");
    const user = userEvent.setup();
    renderShell();
    const trigger = screen.getAllByRole("button", { name: /account menu/i })[0];
    await user.click(trigger);
    const panel = screen.getByRole("group", { name: "Account menu" });
    expect(within(panel).getByText("Cognito session · tokens kept in memory only")).toBeInTheDocument();
    const signOut = within(panel).getByRole("button", { name: "Sign out" });
    await user.click(signOut);
    expect(mocks.clearTokens).toHaveBeenCalled();
    await waitFor(() => expect(screen.getByText("Login content")).toBeInTheDocument());
    expect(screen.queryByText("Dashboard content")).not.toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: "Sign in" }).length).toBeGreaterThan(0);
    expect(screen.queryByRole("group", { name: "Account menu" })).not.toBeInTheDocument();
  });
});

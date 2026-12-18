import { render, screen, fireEvent, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../auth";
import { NotificationsPage } from "../pages/NotificationsPage";
import * as api from "../api";
import { ApiClientError } from "../api/client";
import { makeGround, meta } from "./fixtures";

vi.mock("../api", () => ({
  fetchGrounds: vi.fn(),
  subscribeNotifications: vi.fn(),
  unsubscribeNotifications: vi.fn(),
}));

vi.mock("../auth/config", () => ({ getCognitoConfig: () => null, isAuthConfigured: () => false, isAuthRequired: () => false }));
vi.mock("../auth/cognito", () => ({ clearTokens: vi.fn(), getAccessToken: () => null, signIn: vi.fn() }));

function renderPage() {
  return render(
    <MemoryRouter>
      <AuthProvider>
        <NotificationsPage />
      </AuthProvider>
    </MemoryRouter>
  );
}

function submitForm() {
  const form = screen.getByRole("button", { name: /save preference/i }).closest("form")!;
  fireEvent.submit(form);
}

function reviewCard() {
  return screen.getByRole("heading", { name: "Review settings" }).closest("div.rounded-lg") as HTMLElement;
}

function reviewEmailCell() {
  return within(reviewCard()).getAllByRole("definition")[1];
}

describe("NotificationsPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.fetchGrounds).mockResolvedValue({
      data: { count: 1, city: null, grounds: [makeGround()] },
      meta,
    });
    vi.mocked(api.subscribeNotifications).mockResolvedValue({
      data: {
        subscription_id: "sub-1",
        ground_id: "g1",
        email: "user@example.com",
        score_change_threshold: 10,
        active: true,
        created_at: "2026-01-01T00:00:00Z",
        updated_at: "2026-01-01T00:00:00Z",
        last_notified_at: null,
        last_notified_score: null,
        last_planning_status: null,
        last_alert_signature: null,
        version: 1,
        lifecycle_state: "ACTIVE",
        sns_subscription_arn: "arn:aws:sns:ap-south-1:123456789012:alerts",
        can_unsubscribe: true,
      },
      meta,
    });
    vi.mocked(api.unsubscribeNotifications).mockResolvedValue({
      data: {
        subscription_id: "sub-1",
        ground_id: "g1",
        email: "user@example.com",
        score_change_threshold: 10,
        active: false,
        created_at: "2026-01-01T00:00:00Z",
        updated_at: "2026-01-01T00:00:00Z",
        last_notified_at: null,
        last_notified_score: null,
        last_planning_status: null,
        last_alert_signature: null,
        version: 2,
        lifecycle_state: "INACTIVE",
        sns_subscription_arn: null,
        can_unsubscribe: true,
      },
      meta,
    });
  });

  it("shows validation error for invalid email", async () => {
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByRole("combobox", { name: /select ground/i })).toBeInTheDocument());
    const email = screen.getByLabelText(/email/i);
    await user.clear(email);
    await user.type(email, "bad");
    await waitFor(() => expect(email).toHaveValue("bad"));
    submitForm();
    await waitFor(() => expect(screen.getByText("Enter a valid email address.")).toBeInTheDocument());
  });

  it("marks email and threshold as required with autocomplete and role=alert validation", async () => {
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByRole("combobox", { name: /select ground/i })).toBeInTheDocument());
    const email = screen.getByLabelText(/email/i);
    const threshold = screen.getByLabelText(/score-change threshold/i);
    expect(email).toHaveAttribute("autocomplete", "email");
    expect(email).toBeRequired();
    expect(threshold).toBeRequired();
    await user.type(email, "bad");
    submitForm();
    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent("Enter a valid email address.")
    );
    expect(email).toHaveAttribute("aria-invalid", "true");
  });

  it("shows threshold validation", async () => {
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByRole("combobox", { name: /select ground/i })).toBeInTheDocument());
    await user.type(screen.getByLabelText(/email/i), "user@example.com");
    const threshold = screen.getByLabelText(/score-change threshold/i);
    await user.clear(threshold);
    await user.type(threshold, "101");
    await waitFor(() => expect(threshold).toHaveValue(101));
    submitForm();
    await waitFor(() => expect(screen.getByText("Score threshold must be between 1 and 100.")).toBeInTheDocument());
  });

  it("submits successfully and shows accepted versus confirmed messaging", async () => {
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByRole("combobox", { name: /select ground/i })).toBeInTheDocument());
    await user.type(screen.getByLabelText(/email/i), "user@example.com");
    submitForm();
    await waitFor(() => expect(screen.getByText("Accepted")).toBeInTheDocument());
    const status = screen.getByRole("status");
    expect(status).toHaveTextContent("Subscription request accepted and saved.");
    expect(screen.getByText("Delivery registration created; recipient confirmation is still required")).toBeInTheDocument();
    expect(screen.getByText("Not confirmed by this response")).toBeInTheDocument();
  });

  it("shows an API failure state", async () => {
    vi.mocked(api.subscribeNotifications).mockRejectedValue(new Error("Subscription service unavailable"));
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByRole("combobox", { name: /select ground/i })).toBeInTheDocument());
    await user.type(screen.getByLabelText(/email/i), "user@example.com");
    submitForm();
    await waitFor(() => expect(screen.getByText("Subscription service unavailable")).toBeInTheDocument());
  });

  it("shows authentication-required state for 401", async () => {
    vi.mocked(api.subscribeNotifications).mockRejectedValue(
      new ApiClientError({ code: "UNAUTHENTICATED", message: "Authentication is required.", status: 401 })
    );
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByRole("combobox", { name: /select ground/i })).toBeInTheDocument());
    await user.type(screen.getByLabelText(/email/i), "user@example.com");
    submitForm();
    await waitFor(() =>
      expect(screen.getByText("Authentication required. Sign in to manage notifications.")).toBeInTheDocument()
    );
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Authentication required. Sign in to manage notifications."
    );
    expect(screen.getByRole("link", { name: "Sign in again" })).toHaveAttribute("href", "/login");
  });

  it("explains pending confirmation state", async () => {
    vi.mocked(api.subscribeNotifications).mockResolvedValue({
      data: {
        subscription_id: "sub-2",
        ground_id: "g1",
        email: "user@example.com",
        score_change_threshold: 10,
        active: false,
        created_at: "2026-01-01T00:00:00Z",
        updated_at: "2026-01-01T00:00:00Z",
        last_notified_at: null,
        last_notified_score: null,
        last_planning_status: null,
        last_alert_signature: null,
        version: 1,
        lifecycle_state: "PENDING_CONFIRMATION",
        sns_subscription_arn: null,
        can_unsubscribe: true,
      },
      meta,
    });
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByRole("combobox", { name: /select ground/i })).toBeInTheDocument());
    await user.type(screen.getByLabelText(/email/i), "user@example.com");
    submitForm();
    await waitFor(() => expect(screen.getByText("PENDING_CONFIRMATION")).toBeInTheDocument());
    expect(screen.getByText(/SNS email confirmation is pending/)).toBeInTheDocument();
  });

  it("explains cleanup-required state", async () => {
    vi.mocked(api.subscribeNotifications).mockResolvedValue({
      data: {
        subscription_id: "sub-3",
        ground_id: "g1",
        email: "user@example.com",
        score_change_threshold: 10,
        active: false,
        created_at: "2026-01-01T00:00:00Z",
        updated_at: "2026-01-01T00:00:00Z",
        last_notified_at: null,
        last_notified_score: null,
        last_planning_status: null,
        last_alert_signature: null,
        version: 1,
        lifecycle_state: "CLEANUP_REQUIRED",
        sns_subscription_arn: null,
        can_unsubscribe: true,
      },
      meta,
    });
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByRole("combobox", { name: /select ground/i })).toBeInTheDocument());
    await user.type(screen.getByLabelText(/email/i), "user@example.com");
    submitForm();
    await waitFor(() => expect(screen.getByText("CLEANUP_REQUIRED")).toBeInTheDocument());
    expect(screen.getByText(/Cleanup is required/)).toBeInTheDocument();
  });

  it("requires confirmation and unsubscribes with loading and success states", async () => {
    let resolveUnsubscribe: (value: Awaited<ReturnType<typeof api.unsubscribeNotifications>>) => void = () => undefined;
    vi.mocked(api.unsubscribeNotifications).mockImplementation(
      () => new Promise((resolve) => { resolveUnsubscribe = resolve; })
    );
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByRole("combobox", { name: /select ground/i })).toBeInTheDocument());
    await user.type(screen.getByLabelText(/email/i), "user@example.com");
    submitForm();
    await waitFor(() => expect(screen.getByText("Accepted")).toBeInTheDocument());

    await user.click(screen.getByRole("button", { name: "Unsubscribe" }));
    expect(screen.getByText(/Confirm unsubscribe for this ground/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Confirm unsubscribe" }));
    expect(screen.getByText("Unsubscribing...")).toBeInTheDocument();
    expect(api.unsubscribeNotifications).toHaveBeenCalledWith("g1");

    resolveUnsubscribe({
      data: {
        subscription_id: "sub-1",
        ground_id: "g1",
        email: "user@example.com",
        score_change_threshold: 10,
        active: false,
        created_at: "2026-01-01T00:00:00Z",
        updated_at: "2026-01-01T00:00:00Z",
        last_notified_at: null,
        last_notified_score: null,
        last_planning_status: null,
        last_alert_signature: null,
        version: 2,
        lifecycle_state: "INACTIVE",
        sns_subscription_arn: null,
        can_unsubscribe: true,
      },
      meta,
    });
    await waitFor(() => expect(screen.getByText("Unsubscribed. This preference will not receive further alerts.")).toBeInTheDocument());
    expect(screen.getByText("INACTIVE")).toBeInTheDocument();
  });

  it("shows unsubscribe error state", async () => {
    vi.mocked(api.unsubscribeNotifications).mockRejectedValue(
      new ApiClientError({ code: "FORBIDDEN", message: "Forbidden", status: 403 })
    );
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByRole("combobox", { name: /select ground/i })).toBeInTheDocument());
    await user.type(screen.getByLabelText(/email/i), "user@example.com");
    submitForm();
    await waitFor(() => expect(screen.getByText("Accepted")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: "Unsubscribe" }));
    await user.click(screen.getByRole("button", { name: "Confirm unsubscribe" }));
    await waitFor(() =>
      expect(screen.getByText("Permission denied. You cannot manage another user's notifications.")).toBeInTheDocument()
    );
  });

  it("updates the review email row immediately while typing", async () => {
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByRole("combobox", { name: /select ground/i })).toBeInTheDocument());
    expect(reviewEmailCell()).toHaveTextContent("—");
    await user.type(screen.getByLabelText(/email/i), "typed@example.com");
    expect(reviewEmailCell()).toHaveTextContent("typed@example.com");
  });

  it("reconciles autofill-style DOM population on blur", async () => {
    renderPage();
    await waitFor(() => expect(screen.getByRole("combobox", { name: /select ground/i })).toBeInTheDocument());
    const email = screen.getByLabelText(/email/i) as HTMLInputElement;
    email.value = "autofilled@example.com";
    fireEvent.blur(email);
    await waitFor(() => expect(reviewEmailCell()).toHaveTextContent("autofilled@example.com"));
  });

  it("keeps an explicit em dash for an empty email", async () => {
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByRole("combobox", { name: /select ground/i })).toBeInTheDocument());
    const email = screen.getByLabelText(/email/i);
    await user.type(email, "temp@example.com");
    expect(reviewEmailCell()).toHaveTextContent("temp@example.com");
    await user.clear(email);
    await user.tab();
    expect(reviewEmailCell()).toHaveTextContent("—");
    expect(reviewEmailCell()).not.toHaveTextContent("temp@example.com");
  });

  it("shows the confirmed result email in the review row after a successful submit", async () => {
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByRole("combobox", { name: /select ground/i })).toBeInTheDocument());
    await user.type(screen.getByLabelText(/email/i), "draft@example.com");
    expect(reviewEmailCell()).toHaveTextContent("draft@example.com");
    submitForm();
    await waitFor(() => expect(screen.getByText("Accepted")).toBeInTheDocument());
    expect(reviewEmailCell()).toHaveTextContent("user@example.com");
    expect(reviewEmailCell()).not.toHaveTextContent("draft@example.com");
  });

  it("updates the review email immediately when the draft changes after a submit", async () => {
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByRole("combobox", { name: /select ground/i })).toBeInTheDocument());
    await user.type(screen.getByLabelText(/email/i), "draft@example.com");
    submitForm();
    await waitFor(() => expect(screen.getByText("Accepted")).toBeInTheDocument());
    expect(reviewEmailCell()).toHaveTextContent("user@example.com");

    const email = screen.getByLabelText(/email/i);
    await user.clear(email);
    await user.type(email, "new-draft@example.com");
    expect(reviewEmailCell()).toHaveTextContent("new-draft@example.com");
    expect(reviewEmailCell()).not.toHaveTextContent("user@example.com");
  });

  it("validates visibly on button click without submitting", async () => {
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByRole("combobox", { name: /select ground/i })).toBeInTheDocument());
    const email = screen.getByLabelText(/email/i);
    await user.clear(email);
    await user.click(screen.getByRole("button", { name: /save preference/i }));
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("Email is required."));
    expect(api.subscribeNotifications).not.toHaveBeenCalled();
    expect(email).toHaveAttribute("aria-invalid", "true");
  });

  it("structures the review email cell to wrap long values without overflow", async () => {
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByRole("combobox", { name: /select ground/i })).toBeInTheDocument());
    await user.type(screen.getByLabelText(/email/i), `very.long.local.part.${"x".repeat(80)}@example.com`);
    expect(reviewEmailCell()).toHaveClass("break-anywhere");
    expect(reviewEmailCell().parentElement).toHaveClass("min-w-0");
  });
});
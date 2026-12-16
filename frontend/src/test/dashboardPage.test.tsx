import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../auth";
import { DashboardPage } from "../pages/DashboardPage";
import * as api from "../api";
import { makeAirQuality, makeGround, makeHealth, makePracticeResult, makeRecommendations, makeScore, meta } from "./fixtures";

vi.mock("../api", () => ({
  fetchHealth: vi.fn(),
  fetchGrounds: vi.fn(),
  fetchRecommendations: vi.fn(),
  fetchCompare: vi.fn(),
  fetchPracticeWindows: vi.fn(),
  fetchAirQuality: vi.fn(),
}));

vi.mock("../auth/config", () => ({ getCognitoConfig: () => null, isAuthConfigured: () => false }));
vi.mock("../auth/cognito", () => ({ clearTokens: vi.fn(), getAccessToken: () => null, signIn: vi.fn() }));

function renderDashboard() {
  return render(
    <MemoryRouter>
      <AuthProvider>
        <DashboardPage />
      </AuthProvider>
    </MemoryRouter>
  );
}

describe("DashboardPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.fetchHealth).mockResolvedValue({ data: makeHealth(), meta });
    vi.mocked(api.fetchGrounds).mockResolvedValue({
      data: {
        count: 2,
        city: "Bengaluru",
        grounds: [makeGround(), makeGround({ ground_id: "g2", ground_name: "Beta Ground" })],
      },
      meta,
    });
    vi.mocked(api.fetchRecommendations).mockResolvedValue({ data: makeRecommendations(), meta });
    vi.mocked(api.fetchCompare).mockResolvedValue({
      data: { generated_at: "2026-01-01T00:00:00Z", forecast_only: true, grounds: [makeScore()], ranking: ["g1"], weights_configured: {}, notes: [] },
      meta,
    });
    vi.mocked(api.fetchPracticeWindows).mockResolvedValue({ data: makePracticeResult(), meta });
    vi.mocked(api.fetchAirQuality).mockResolvedValue({ data: makeAirQuality(), meta });
  });

  it("shows backend health status", async () => {
    renderDashboard();
    await waitFor(() => expect(screen.getByText("ok")).toBeInTheDocument());
  });

  it("shows backend unavailable when health fails", async () => {
    vi.mocked(api.fetchHealth).mockRejectedValue(new Error("Health endpoint down"));
    renderDashboard();
    await waitFor(() => expect(screen.getByText("Backend unavailable")).toBeInTheDocument());
  });

  it("keeps independent sections available when optional requests fail", async () => {
    vi.mocked(api.fetchRecommendations).mockRejectedValue(new Error("Recommendations offline"));
    vi.mocked(api.fetchCompare).mockRejectedValue(new Error("Comparison offline"));
    vi.mocked(api.fetchPracticeWindows).mockRejectedValue(new Error("Practice offline"));
    vi.mocked(api.fetchAirQuality).mockRejectedValue(new Error("Air quality offline"));
    renderDashboard();
    await waitFor(() => expect(screen.getByText("Recommendations unavailable")).toBeInTheDocument());
    expect(screen.getByText("Comparison unavailable")).toBeInTheDocument();
    expect(screen.getByText("Practice windows unavailable")).toBeInTheDocument();
    expect(screen.getByText("Air quality unavailable")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Cricket Practice Command Centre" })).toBeInTheDocument();
  });

  it("shows missing environmental data without zero substitution", async () => {
    vi.mocked(api.fetchAirQuality).mockResolvedValue({
      data: makeAirQuality({
        observed: {
          available: false,
          usable_for_scoring: false,
          effective_status: "unavailable",
          record: null,
          data_age_minutes: null,
          warnings: [],
          note: "No current observed CPCB reading is available.",
        },
        forecast: {
          ...makeAirQuality().forecast,
          available: false,
          slot_count: 0,
        },
      }),
      meta,
    });
    renderDashboard();
    await waitFor(() => expect(screen.getByText("Observed CPCB AQI")).toBeInTheDocument());
    expect(screen.getByText("No current observed CPCB reading is available.")).toBeInTheDocument();
    expect(screen.getByText("Unavailable")).toBeInTheDocument();
  });
});
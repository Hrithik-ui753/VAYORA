import { render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../auth";
import { DashboardPage } from "../pages/DashboardPage";
import * as api from "../api";
import {
  makeAirQuality,
  makeForecastSlot,
  makeGround,
  makeHealth,
  makeObservedRecord,
  makePracticeResult,
  makeRecommendations,
  makeScore,
  meta,
} from "./fixtures";

vi.mock("../api", () => ({
  fetchHealth: vi.fn(),
  fetchGrounds: vi.fn(),
  fetchRecommendations: vi.fn(),
  fetchCompare: vi.fn(),
  fetchPracticeWindows: vi.fn(),
  fetchAirQuality: vi.fn(),
}));

vi.mock("../auth/config", () => ({ getCognitoConfig: () => null, isAuthConfigured: () => false, isAuthRequired: () => false }));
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

  it("shows Ground Intelligence Score, focus ground, and source freshness metadata", async () => {
    vi.mocked(api.fetchAirQuality).mockResolvedValue({
      data: makeAirQuality({
        observed: {
          available: true,
          usable_for_scoring: true,
          effective_status: "fresh",
          record: makeObservedRecord(),
          data_age_minutes: 15,
          warnings: [],
          note: "",
        },
        forecast: {
          ...makeAirQuality().forecast,
          data_age_minutes: 12,
          slots: [makeForecastSlot()],
        },
      }),
      meta,
    });
    renderDashboard();
    await waitFor(() => expect(screen.getByText("Ground Intelligence Score")).toBeInTheDocument());
    const kpi = screen.getByText("Ground Intelligence Score").closest("div")!;
    expect(within(kpi).getByText("78.0")).toBeInTheDocument();
    expect(within(kpi).getByText("Confidence: medium")).toBeInTheDocument();
    expect(within(kpi).getByText("Forecast-only")).toBeInTheDocument();
    expect(within(kpi).getByRole("link", { name: /view details for alpha ground/i })).toHaveAttribute(
      "href",
      "/grounds/g1"
    );
    expect(screen.getByRole("link", { name: "View observed air quality for Alpha Ground" })).toHaveAttribute(
      "href",
      "/air-quality?ground=g1"
    );
    expect(screen.getByRole("link", { name: "View modelled forecast for Alpha Ground" })).toHaveAttribute(
      "href",
      "/air-quality?ground=g1"
    );
    expect(screen.getByRole("link", { name: /open practice windows for alpha ground/i })).toHaveAttribute(
      "href",
      "/practice-windows?ground=g1"
    );
    expect(screen.getByRole("list", { name: "Ground Intelligence Score values" })).toHaveTextContent(
      "Alpha Ground: 78.0 out of 100"
    );
    expect(screen.getByRole("list", { name: "Hourly practice suitability values" })).toHaveTextContent(
      "suitability"
    );
    expect(screen.getByText(/Environmental snapshot ground:/)).toBeInTheDocument();
    expect(screen.getByText(/Observed reading: Alpha Station/)).toBeInTheDocument();
    expect(screen.getByText(/Source: Open-Meteo/)).toBeInTheDocument();
    expect(screen.getByText("Fresh forecast")).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: /plan practice session/i }).length).toBeGreaterThan(0);
  });

  it("shows explicit stale forecast warning", async () => {
    vi.mocked(api.fetchAirQuality).mockResolvedValue({
      data: makeAirQuality({
        forecast: {
          ...makeAirQuality().forecast,
          is_stale: true,
          effective_status: "stale",
          data_age_minutes: 600,
        },
      }),
      meta,
    });
    renderDashboard();
    await waitFor(() => expect(screen.getByText("Modelled forecast is stale")).toBeInTheDocument());
    expect(screen.getByText("Stale forecast")).toBeInTheDocument();
  });

  it("shows a no-grounds state without inventing a city or environmental data", async () => {
    vi.mocked(api.fetchGrounds).mockResolvedValue({
      data: { count: 0, city: null, grounds: [] },
      meta,
    });
    renderDashboard();
    await waitFor(() => expect(screen.getByText("No grounds registered yet")).toBeInTheDocument());
    expect(api.fetchRecommendations).not.toHaveBeenCalled();
    expect(screen.queryByText(/Bengaluru/)).not.toBeInTheDocument();
  });

  it("marks the best practice opportunity as the labelled primary focus", async () => {
    renderDashboard();
    await waitFor(() => expect(screen.getByText("Best practice opportunity")).toBeInTheDocument());
    const heading = screen.getByRole("heading", { name: "Best practice opportunity" });
    const section = heading.closest("section")!;
    expect(heading.id).toBe("best-practice-heading");
    expect(section).toHaveAttribute("data-primary-focus", "best-practice-opportunity");
    expect(section).toHaveAttribute("aria-labelledby", "best-practice-heading");
    expect(screen.getByText("Primary focus")).toBeInTheDocument();
  });

  it("de-emphasises the KPI cards relative to the primary focus", async () => {
    const { container } = renderDashboard();
    await waitFor(() => expect(screen.getByText("Ground Intelligence Score")).toBeInTheDocument());
    const grid = container.querySelector('[data-emphasis="secondary"]');
    expect(grid).toBeInTheDocument();
    expect(grid).toHaveAttribute("aria-label", "Secondary KPI summary");
    const kpi = screen.getByText("Ground Intelligence Score").closest("div")!;
    expect(kpi).not.toHaveClass("hover:border-accent/50");
    expect(kpi).not.toHaveClass("focus-within:ring-2");
    expect(container.querySelector('[data-primary-focus="best-practice-opportunity"]')).toBeInTheDocument();
  });

  it("keeps the environmental evidence lists and chart accessible names", async () => {
    renderDashboard();
    await waitFor(() =>
      expect(screen.getByRole("list", { name: "Ground Intelligence Score values" })).toBeInTheDocument()
    );
    expect(screen.getByRole("list", { name: "Ground Intelligence Score values" })).toHaveTextContent(
      "Alpha Ground: 78.0 out of 100"
    );
    expect(screen.getByRole("list", { name: "Hourly practice suitability values" })).toHaveTextContent(
      "out of 100"
    );
    expect(
      screen.getByRole("img", { name: /Bar chart comparing Ground Intelligence Scores for 1 grounds/ })
    ).toBeInTheDocument();
    expect(
      screen.getByRole("img", { name: /Practice suitability timeline for Alpha Ground: 1 of 24 hourly slots/ })
    ).toBeInTheDocument();
  });

  it("labels chart score units as /100", async () => {
    renderDashboard();
    await waitFor(() =>
      expect(screen.getByText("Ground score unit: /100 · comparative planning indicator")).toBeInTheDocument()
    );
    expect(screen.getByText("Hourly suitability unit: /100 · times in IST")).toBeInTheDocument();
  });
});
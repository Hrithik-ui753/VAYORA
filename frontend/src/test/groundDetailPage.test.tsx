import { render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { GroundDetailPage } from "../pages/GroundDetailPage";
import * as api from "../api";
import { makeAirQuality, makeGround, makeHistoricalConditions, makePracticeResult, makeScore, meta } from "./fixtures";

vi.mock("../api", () => ({
  fetchGround: vi.fn(),
  fetchAirQuality: vi.fn(),
  fetchPracticeWindows: vi.fn(),
  fetchGrounds: vi.fn(),
  fetchCompare: vi.fn(),
  fetchHistoricalConditions: vi.fn(),
}));

function renderDetail() {
  return render(
    <MemoryRouter initialEntries={["/grounds/g1"]}>
      <Routes>
        <Route path="/grounds/:groundId" element={<GroundDetailPage />} />
      </Routes>
    </MemoryRouter>
  );
}

describe("GroundDetailPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.fetchGround).mockResolvedValue({ data: makeGround(), meta });
    vi.mocked(api.fetchAirQuality).mockResolvedValue({ data: makeAirQuality(), meta });
    vi.mocked(api.fetchPracticeWindows).mockResolvedValue({ data: makePracticeResult(), meta });
    vi.mocked(api.fetchGrounds).mockResolvedValue({
      data: { count: 2, city: null, grounds: [makeGround(), makeGround({ ground_id: "g2", ground_name: "Beta Ground" })] },
      meta,
    });
    vi.mocked(api.fetchCompare).mockResolvedValue({
      data: { generated_at: "2026-01-01T00:00:00Z", forecast_only: true, grounds: [makeScore()], ranking: ["g1"], weights_configured: {}, notes: [] },
      meta,
    });
    vi.mocked(api.fetchHistoricalConditions).mockResolvedValue({
      data: makeHistoricalConditions(),
      meta,
    });
  });

  it("handles missing coordinates", async () => {
    vi.mocked(api.fetchGround).mockResolvedValue({
      data: makeGround({ latitude: Number.NaN, longitude: Number.NaN }),
      meta,
    });
    renderDetail();
    await waitFor(() => expect(screen.getByText("Coordinates")).toBeInTheDocument());
    const coordinates = screen.getByText("Coordinates").closest("div");
    expect(within(coordinates!).getByText("Unavailable")).toBeInTheDocument();
    expect(screen.queryByTitle(/Map for/)).not.toBeInTheDocument();
  });

  it("shows missing observed data and forecast-only status", async () => {
    vi.mocked(api.fetchAirQuality).mockResolvedValue({
      data: makeAirQuality({
        observed: {
          available: false,
          usable_for_scoring: false,
          effective_status: "unavailable",
          record: null,
          data_age_minutes: null,
          warnings: [],
          note: "Forecast-only: no recent CPCB observation is available.",
        },
      }),
      meta,
    });
    renderDetail();
    await waitFor(() => expect(screen.getByText("No observed data")).toBeInTheDocument());
    expect(screen.getByText("Forecast-only: no recent CPCB observation is available.")).toBeInTheDocument();
    expect(screen.getByText(/24 hourly slots/)).toBeInTheDocument();
  });

  it("warns explicitly when the modelled forecast is stale with source metadata", async () => {
    const base = makeAirQuality();
    vi.mocked(api.fetchAirQuality).mockResolvedValue({
      data: makeAirQuality({
        forecast: {
          ...base.forecast,
          is_stale: true,
          effective_status: "stale",
          data_age_minutes: 600,
        },
      }),
      meta,
    });
    renderDetail();
    await waitFor(() =>
      expect(screen.getByText("Modelled forecast is stale")).toBeInTheDocument()
    );
    expect(screen.getByRole("alert")).toHaveTextContent(/marked stale/);
    expect(screen.getByText("Stale forecast")).toBeInTheDocument();
    expect(screen.getByText(/600 min old/)).toBeInTheDocument();
    expect(screen.getByText(/Source: Open-Meteo/)).toBeInTheDocument();
  });

  it("renders navigation actions", async () => {
    renderDetail();
    await waitFor(() => expect(screen.getByText("Alpha Ground")).toBeInTheDocument());
    expect(screen.getByRole("link", { name: "Explore practice windows" })).toHaveAttribute("href", "/practice-windows?ground=g1");
    expect(screen.getByRole("link", { name: "Compare this ground" })).toHaveAttribute("href", "/compare?grounds=g1");
    expect(screen.getByRole("link", { name: "View air quality" })).toHaveAttribute("href", "/air-quality?ground=g1");
    expect(screen.getByRole("link", { name: "Back to grounds" })).toHaveAttribute("href", "/grounds");
  });

  it("keeps ground overview when air quality fails and reports it explicitly", async () => {
    vi.mocked(api.fetchAirQuality).mockRejectedValue(new Error("Air quality service unavailable"));
    renderDetail();
    await waitFor(() => expect(screen.getByRole("heading", { name: "Alpha Ground" })).toBeInTheDocument());
    expect(screen.getByText("Ground overview")).toBeInTheDocument();
    expect(screen.getByText("Air quality unavailable")).toBeInTheDocument();
    expect(screen.getByText(/Air quality service unavailable/)).toBeInTheDocument();
    expect(screen.getByText("Observed CPCB AQI could not be loaded.")).toBeInTheDocument();
    expect(screen.getByText("Modelled forecast could not be loaded.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Compare this ground" })).toHaveAttribute(
      "href",
      "/compare?grounds=g1"
    );
  });

  it("renders available sections when practice windows and comparison fail", async () => {
    vi.mocked(api.fetchPracticeWindows).mockRejectedValue(new Error("Practice service unavailable"));
    vi.mocked(api.fetchCompare).mockRejectedValue(new Error("Compare service unavailable"));
    renderDetail();
    await waitFor(() => expect(screen.getByRole("heading", { name: "Alpha Ground" })).toBeInTheDocument());
    expect(screen.getByText("Practice windows unavailable")).toBeInTheDocument();
    expect(screen.getByText(/Practice service unavailable/)).toBeInTheDocument();
    expect(screen.getByText("Comparison unavailable")).toBeInTheDocument();
    expect(screen.getByText(/Compare service unavailable/)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Observed CPCB AQI" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Modelled forecast" })).toBeInTheDocument();
    expect(screen.getByText("Practice windows could not be loaded. No windows were invented.")).toBeInTheDocument();
    expect(screen.getByText("Ground intelligence could not be loaded. No score was invented.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "View air quality" })).toBeInTheDocument();
  });

  it("renders the historical environmental intelligence section and anchor link", async () => {
    renderDetail();
    await waitFor(() =>
      expect(screen.getByRole("heading", { name: "Historical environmental intelligence" })).toBeInTheDocument()
    );
    expect(screen.getByRole("link", { name: "View historical conditions" })).toHaveAttribute(
      "href",
      "#historical-conditions"
    );
    await waitFor(() =>
      expect(screen.getByRole("heading", { name: "Air quality history" })).toBeInTheDocument()
    );
    expect(screen.getByRole("heading", { name: "Rainfall history" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Wind and cloud conditions" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Heat persistence" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Previous-night conditions and dew intelligence" })).toBeInTheDocument();
  });
});
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { GroundDetailPage } from "../pages/GroundDetailPage";
import * as api from "../api";
import { makeAirQuality, makeGround, makePracticeResult, makeScore, meta } from "./fixtures";

vi.mock("../api", () => ({
  fetchGround: vi.fn(),
  fetchAirQuality: vi.fn(),
  fetchPracticeWindows: vi.fn(),
  fetchGrounds: vi.fn(),
  fetchCompare: vi.fn(),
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
  });

  it("handles missing coordinates", async () => {
    vi.mocked(api.fetchGround).mockResolvedValue({
      data: makeGround({ latitude: Number.NaN, longitude: Number.NaN }),
      meta,
    });
    renderDetail();
    await waitFor(() => expect(screen.getByText("Coordinates")).toBeInTheDocument());
    expect(screen.getByText("Unavailable")).toBeInTheDocument();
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

  it("renders navigation actions", async () => {
    renderDetail();
    await waitFor(() => expect(screen.getByText("Alpha Ground")).toBeInTheDocument());
    expect(screen.getByRole("link", { name: "Explore practice windows" })).toHaveAttribute("href", "/practice-windows?ground=g1");
    expect(screen.getByRole("link", { name: "Compare this ground" })).toHaveAttribute("href", "/compare");
    expect(screen.getByRole("link", { name: "View air quality" })).toHaveAttribute("href", "/air-quality?ground=g1");
    expect(screen.getByRole("link", { name: "Back to grounds" })).toHaveAttribute("href", "/grounds");
  });
});
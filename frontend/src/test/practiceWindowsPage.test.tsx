import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../auth";
import { PracticeWindowsPage } from "../pages/PracticeWindowsPage";
import * as api from "../api";
import { makeConfidence, makeGround, makePracticeResult, makeWindow, meta } from "./fixtures";

vi.mock("../api", () => ({
  fetchGrounds: vi.fn(),
  fetchPracticeWindows: vi.fn(),
}));

vi.mock("../auth/config", () => ({ getCognitoConfig: () => null, isAuthConfigured: () => false }));
vi.mock("../auth/cognito", () => ({ clearTokens: vi.fn(), getAccessToken: () => null, signIn: vi.fn() }));

function renderPage() {
  return render(
    <MemoryRouter initialEntries={["/practice-windows?ground=g1"]}>
      <AuthProvider>
        <PracticeWindowsPage />
      </AuthProvider>
    </MemoryRouter>
  );
}

describe("PracticeWindowsPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.fetchGrounds).mockResolvedValue({
      data: { count: 1, city: null, grounds: [makeGround()] },
      meta,
    });
  });

  it("shows empty state when no practice window is available", async () => {
    vi.mocked(api.fetchPracticeWindows).mockResolvedValue({
      data: makePracticeResult({
        available: false,
        best_windows: [],
        hourly_ranking: [],
        explanation: "No suitable window",
      }),
      meta,
    });
    renderPage();
    await waitFor(() => expect(screen.getByText("No practice window available")).toBeInTheDocument());
  });

  it("shows the best window and alternative windows", async () => {
    const alternative = makeWindow({
      window_id: "w2",
      rank: 2,
      score: 70,
      hourly_slot_count: 2,
      warnings: ["Alternative window warning"],
      confidence: makeConfidence({ confidence_level: "low", confidence_score: 55 }),
    });
    vi.mocked(api.fetchPracticeWindows).mockResolvedValue({
      data: makePracticeResult({ best_windows: [makeWindow(), alternative] }),
      meta,
    });
    renderPage();
    await waitFor(() => expect(screen.getByText("Best window")).toBeInTheDocument());
    expect(screen.getByText(/82/)).toBeInTheDocument();
    expect(screen.getByText("Alternative window warning")).toBeInTheDocument();
  });

  it("shows selected-hour details", async () => {
    const user = userEvent.setup();
    vi.mocked(api.fetchPracticeWindows).mockResolvedValue({ data: makePracticeResult(), meta });
    renderPage();
    await waitFor(() => expect(screen.getByRole("img", { name: /practice suitability timeline/i })).toBeInTheDocument());
    const slotButton = screen.getByRole("button", { name: /suitability/i });
    await user.click(slotButton);
    expect(screen.getByText("Available pollutants")).toBeInTheDocument();
    expect(screen.getByText("pm2_5, pm10")).toBeInTheDocument();
    expect(screen.getByText("Validation status")).toBeInTheDocument();
  });

  it("shows missing-hour coverage and forecast-only limitations", async () => {
    vi.mocked(api.fetchPracticeWindows).mockResolvedValue({ data: makePracticeResult(), meta });
    renderPage();
    await waitFor(() => expect(screen.getByText(/Coverage: 1 of 24 hourly slots/)).toBeInTheDocument());
    expect(screen.getByText(/Forecast-only windows use modelled Open-Meteo data/)).toBeInTheDocument();
    expect(screen.getByText(/not a guarantee of medical safety/)).toBeInTheDocument();
  });
});
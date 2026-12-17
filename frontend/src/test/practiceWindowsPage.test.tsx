import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../auth";
import { PracticeWindowsPage } from "../pages/PracticeWindowsPage";
import * as api from "../api";
import { makeConfidence, makeGround, makeHistoricalConditions, makePracticeResult, makeWindow, meta } from "./fixtures";

vi.mock("../api", () => ({
  fetchGrounds: vi.fn(),
  fetchPracticeWindows: vi.fn(),
  fetchHistoricalConditions: vi.fn(),
}));

vi.mock("../auth/config", () => ({ getCognitoConfig: () => null, isAuthConfigured: () => false, isAuthRequired: () => false }));
vi.mock("../auth/cognito", () => ({ clearTokens: vi.fn(), getAccessToken: () => null, signIn: vi.fn() }));

function renderPage(initialEntry = "/practice-windows?ground=g1") {
  return render(
    <MemoryRouter initialEntries={[initialEntry]}>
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
    vi.mocked(api.fetchHistoricalConditions).mockResolvedValue({
      data: makeHistoricalConditions(),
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
    await waitFor(() => expect(screen.getByRole("group", { name: /practice suitability timeline/i })).toBeInTheDocument());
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

  it("shows a no-grounds state without requesting practice windows", async () => {
    vi.mocked(api.fetchGrounds).mockResolvedValue({
      data: { count: 0, city: null, grounds: [] },
      meta,
    });
    renderPage("/practice-windows");
    await waitFor(() => expect(screen.getByText("No grounds registered yet")).toBeInTheDocument());
    expect(api.fetchPracticeWindows).not.toHaveBeenCalled();
  });

  it("shows an error state and retries practice windows", async () => {
    vi.mocked(api.fetchPracticeWindows)
      .mockRejectedValueOnce(new Error("Practice windows down"))
      .mockResolvedValue({ data: makePracticeResult(), meta });
    const user = userEvent.setup();
    renderPage();
    await waitFor(() =>
      expect(screen.getByText("Unable to load practice windows")).toBeInTheDocument()
    );
    expect(screen.getByText("Practice windows down")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Retry practice windows" }));
    await waitFor(() => expect(screen.getByText("Best window")).toBeInTheDocument());
    expect(api.fetchPracticeWindows).toHaveBeenCalledTimes(2);
  });

  it("humanizes confidence factors and flags low-confidence bars accessibly", async () => {
    const base = makePracticeResult();
    vi.mocked(api.fetchPracticeWindows).mockResolvedValue({
      data: makePracticeResult({
        hourly_ranking: [
          base.hourly_ranking[0],
          {
            forecast_at: "2026-01-01T07:00:00Z",
            score: 45,
            rank: 2,
            pollutants_available: ["pm2_5"],
            pollutants_missing: ["pm10"],
            validation_status: "partial",
            is_low_confidence: true,
          },
        ],
        confidence: makeConfidence({ factors: { coverage: 0.8, station_distance_km: 2.5 } }),
      }),
      meta,
    });
    renderPage();
    await waitFor(() => expect(screen.getByText("Coverage")).toBeInTheDocument());
    expect(screen.getByText("Station distance km")).toBeInTheDocument();
    expect(
      screen.getByRole("group", {
        name: /2 of 24 hourly slots shown, 1 low-confidence or incomplete/i,
      })
    ).toBeInTheDocument();
    const flagged = screen.getByRole("button", {
      name: /suitability 45.0 out of 100, low confidence; missing pollutants: pm10/i,
    });
    expect(flagged).toHaveClass("timeline-warn");
    expect(flagged).toHaveAccessibleName(/low confidence/i);
    expect(screen.getByText(/Low confidence or missing pollutants \(striped\)/)).toBeInTheDocument();
  });

  it("hides the previous ground's data while a newly selected ground is loading or fails", async () => {
    vi.mocked(api.fetchGrounds).mockResolvedValue({
      data: {
        count: 2,
        city: null,
        grounds: [makeGround(), makeGround({ ground_id: "g2", ground_name: "Beta Ground" })],
      },
      meta,
    });
    let rejectSecond: (err: Error) => void = () => undefined;
    vi.mocked(api.fetchPracticeWindows)
      .mockResolvedValueOnce({ data: makePracticeResult(), meta })
      .mockImplementationOnce(
        () =>
          new Promise((_resolve, reject) => {
            rejectSecond = reject;
          })
      );
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByText("Best window")).toBeInTheDocument());

    await user.selectOptions(screen.getByRole("combobox", { name: "Select ground" }), "g2");
    await waitFor(() => expect(screen.getByText("Loading practice windows...")).toBeInTheDocument());
    expect(screen.queryByText("Best window")).not.toBeInTheDocument();

    await act(async () => {
      rejectSecond(new Error("Beta practice windows unavailable"));
    });
    await waitFor(() =>
      expect(screen.getByText("Unable to load practice windows")).toBeInTheDocument()
    );
    expect(screen.getByText("Beta practice windows unavailable")).toBeInTheDocument();
    expect(screen.queryByText("Best window")).not.toBeInTheDocument();
  });

  it("shows historical environmental context without changing practice-window scores", async () => {
    vi.mocked(api.fetchPracticeWindows).mockResolvedValue({ data: makePracticeResult(), meta });
    renderPage();
    await waitFor(() =>
      expect(screen.getByRole("heading", { name: "Historical environmental context" })).toBeInTheDocument()
    );
    expect(api.fetchHistoricalConditions).toHaveBeenCalledWith("g1", 24);
    await waitFor(() =>
      expect(screen.getByText(/Recent rainfall may affect surface recovery/)).toBeInTheDocument()
    );
    expect(screen.getByText(/Persistent hot conditions may influence practice planning/)).toBeInTheDocument();
    expect(screen.getByText(/Wind conditions may affect bowling and fielding/)).toBeInTheDocument();
    expect(screen.getByText(/Previous-night humidity may contribute to atmospheric dew potential/)).toBeInTheDocument();
    expect(screen.getByText(/do not change practice-window score, ranking, weights or confidence/i)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "View full historical conditions" })).toHaveAttribute(
      "href",
      "/grounds/g1#historical-conditions"
    );
    await waitFor(() => expect(screen.getByText("Best window")).toBeInTheDocument());
    expect(screen.getByText(/82/)).toBeInTheDocument();
  });
});
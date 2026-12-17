import { render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ComparePage } from "../pages/ComparePage";
import * as api from "../api";
import { makeGround, makeScore, meta } from "./fixtures";

vi.mock("../api", () => ({
  fetchGrounds: vi.fn(),
  fetchCompare: vi.fn(),
}));

function renderPage(initialEntry = "/compare?grounds=g1,g2") {
  return render(
    <MemoryRouter initialEntries={[initialEntry]}>
      <ComparePage />
    </MemoryRouter>
  );
}

describe("ComparePage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.fetchGrounds).mockResolvedValue({
      data: {
        count: 2,
        city: null,
        grounds: [
          makeGround(),
          makeGround({ ground_id: "g2", ground_name: "Beta Ground", city: "Mumbai" }),
        ],
      },
      meta,
    });
    vi.mocked(api.fetchCompare).mockResolvedValue({
      data: {
        generated_at: "2026-01-01T00:00:00Z",
        forecast_only: false,
        grounds: [
          makeScore(),
          makeScore({
            ground_id: "g2",
            ground_name: "Beta Ground",
            city: "Mumbai",
            score: null,
            rank: null,
            available: false,
          }),
        ],
        ranking: ["g1"],
        weights_configured: {},
        notes: ["Compared two grounds."],
      },
      meta,
    });
  });

  it("renders an accessible comparison table with scoped headers", async () => {
    renderPage();
    await waitFor(() => expect(screen.getByRole("table")).toBeInTheDocument());
    expect(
      screen.getByRole("table", {
        name: /Ground comparison by Ground Intelligence Score, data mode, observed CPCB AQI/i,
      })
    ).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "Observed AQI" })).toHaveAttribute("scope", "col");
    expect(screen.getByRole("columnheader", { name: "Ground" })).toHaveAttribute("scope", "col");
    expect(screen.getByText("Compared two grounds.")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "How to read this table" })).toBeInTheDocument();
  });

  it("labels unavailable grounds without inventing a zero score", async () => {
    renderPage();
    await waitFor(() => expect(screen.getByText("Beta Ground")).toBeInTheDocument());
    const row = screen.getByText("Beta Ground").closest("tr")!;
    expect(within(row).getByText("Not available")).toBeInTheDocument();
    expect(within(row).getAllByText("—").length).toBeGreaterThanOrEqual(3);
    expect(within(row).queryByText("0")).not.toBeInTheDocument();
    expect(within(row).queryByText("Forecast only")).not.toBeInTheDocument();
  });

  it("seeds a single requested ground first with the remaining registered grounds", async () => {
    renderPage("/compare?grounds=g2");
    await waitFor(() => expect(api.fetchCompare).toHaveBeenCalledWith(["g2", "g1"]));
    await waitFor(() => expect(screen.getByRole("table")).toBeInTheDocument());
    expect(screen.getByText("Beta Ground")).toBeInTheDocument();
    expect(screen.getByText("Alpha Ground")).toBeInTheDocument();
  });

  it("preserves the explicit order when two or more valid grounds are requested", async () => {
    renderPage("/compare?grounds=g2,g1");
    await waitFor(() => expect(api.fetchCompare).toHaveBeenCalledWith(["g2", "g1"]));
  });

  it("shows a not-enough-grounds empty state without calling compare", async () => {
    vi.mocked(api.fetchGrounds).mockResolvedValue({
      data: { count: 1, city: null, grounds: [makeGround()] },
      meta,
    });
    renderPage("/compare");
    await waitFor(() => expect(screen.getByText("Not enough grounds")).toBeInTheDocument());
    expect(api.fetchCompare).not.toHaveBeenCalled();
  });

  it("shows an error state and retries comparison", async () => {
    vi.mocked(api.fetchCompare).mockRejectedValueOnce(new Error("Compare unavailable"));
    renderPage();
    await waitFor(() => expect(screen.getByText("Unable to load comparison")).toBeInTheDocument());
    expect(screen.getByText("Compare unavailable")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Retry comparison" })).toBeInTheDocument();
  });
});

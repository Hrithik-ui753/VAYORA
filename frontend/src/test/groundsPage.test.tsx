import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { GroundsPage } from "../pages/GroundsPage";
import * as api from "../api";
import {
  makeAirQuality,
  makeGround,
  makeNearbyPlaces,
  makePlaceEnvironment,
  makeScore,
  meta,
} from "./fixtures";

vi.mock("../api", () => ({
  fetchGrounds: vi.fn(),
  fetchCompare: vi.fn(),
  fetchAirQuality: vi.fn(),
  fetchPracticeWindows: vi.fn(),
  fetchNearbyPlaces: vi.fn(),
  fetchPlaceEnvironment: vi.fn(),
  reportDiscoveryIssue: vi.fn(),
}));

function renderGrounds() {
  return render(
    <MemoryRouter>
      <GroundsPage />
    </MemoryRouter>
  );
}

describe("GroundsPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.fetchGrounds).mockResolvedValue({
      data: {
        count: 2,
        city: null,
        grounds: [
          makeGround({ ground_id: "g1", ground_name: "Alpha Ground", city: "Bengaluru" }),
          makeGround({ ground_id: "g2", ground_name: "Beta Ground", city: "Mumbai", address: "2 Stadium Road" }),
        ],
      },
      meta,
    });
    vi.mocked(api.fetchCompare).mockResolvedValue({
      data: { generated_at: "2026-01-01T00:00:00Z", forecast_only: true, grounds: [], ranking: [], weights_configured: {}, notes: [] },
      meta,
    });
    vi.mocked(api.fetchAirQuality).mockResolvedValue({ data: makeAirQuality(), meta });
    vi.mocked(api.fetchNearbyPlaces).mockResolvedValue({
      data: makeNearbyPlaces({ places: [], count: 0 }),
      meta,
    });
    vi.mocked(api.fetchPlaceEnvironment).mockResolvedValue({
      data: makePlaceEnvironment(),
      meta,
    });
    vi.mocked(api.reportDiscoveryIssue).mockResolvedValue({
      data: { accepted: true as const, report_type: "other" as const, note: "Report recorded." },
      meta,
    });
  });

  it("filters grounds by search", async () => {
    const user = userEvent.setup();
    renderGrounds();
    await waitFor(() => expect(screen.getByText("Alpha Ground")).toBeInTheDocument());
    await user.type(screen.getByRole("textbox", { name: /search grounds/i }), "Beta");
    expect(screen.getByText("Beta Ground")).toBeInTheDocument();
    expect(screen.queryByText("Alpha Ground")).not.toBeInTheDocument();
  });

  it("filters grounds by city", async () => {
    const user = userEvent.setup();
    renderGrounds();
    await waitFor(() => expect(screen.getByText("Alpha Ground")).toBeInTheDocument());
    await user.selectOptions(screen.getByRole("combobox", { name: /filter by city/i }), "Mumbai");
    expect(screen.getByText("Beta Ground")).toBeInTheDocument();
    expect(screen.queryByText("Alpha Ground")).not.toBeInTheDocument();
  });

  it("sorts grounds by name in descending order", async () => {
    const user = userEvent.setup();
    renderGrounds();
    await waitFor(() => expect(screen.getByText("Alpha Ground")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: /toggle sort direction/i }));
    const links = screen.getAllByRole("link", { name: /view details/i });
    expect(links.map((link) => link.getAttribute("href"))).toEqual(["/grounds/g2", "/grounds/g1"]);
  });

  it("links each ground card and compare action to its ground", async () => {
    renderGrounds();
    await waitFor(() => expect(screen.getByText("Alpha Ground")).toBeInTheDocument());
    const detail = screen.getByRole("link", { name: "Alpha Ground — view details" });
    expect(detail).toHaveAttribute("href", "/grounds/g1");
    expect(detail).toHaveClass("after:absolute");
    const compare = screen.getByRole("link", { name: "Compare Alpha Ground" });
    expect(compare).toHaveAttribute("href", "/compare?grounds=g1");
    expect(screen.queryByTitle(/Map for/)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /close details/i })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Compare Beta Ground" })).toHaveAttribute(
      "href",
      "/compare?grounds=g2"
    );
    expect(api.fetchCompare).toHaveBeenCalledWith(["g1", "g2"]);
  });

  it("keeps unavailable scores last when sorting by score descending", async () => {
    vi.mocked(api.fetchCompare).mockResolvedValue({
      data: {
        generated_at: "2026-01-01T00:00:00Z",
        forecast_only: false,
        grounds: [
          makeScore({ ground_id: "g1", ground_name: "Alpha Ground", score: 78, available: true }),
          makeScore({ ground_id: "g2", ground_name: "Beta Ground", score: 95, available: false }),
        ],
        ranking: ["g1"],
        weights_configured: {},
        notes: [],
      },
      meta,
    });
    const user = userEvent.setup();
    renderGrounds();
    await waitFor(() => expect(screen.getByText("Alpha Ground")).toBeInTheDocument());
    await user.selectOptions(screen.getByRole("combobox", { name: "Sort by" }), "score");
    await user.click(screen.getByRole("button", { name: /toggle sort direction/i }));
    const links = screen.getAllByRole("link", { name: /view details/i });
    expect(links.map((link) => link.getAttribute("href"))).toEqual(["/grounds/g1", "/grounds/g2"]);
  });

  it("announces result counts in a polite live region as filters change", async () => {
    const user = userEvent.setup();
    renderGrounds();
    await waitFor(() => expect(screen.getByText("Showing 2 of 2 grounds")).toBeInTheDocument());
    const status = screen.getByRole("status");
    expect(status).toHaveAttribute("aria-live", "polite");
    await user.type(screen.getByRole("textbox", { name: /search grounds/i }), "Beta");
    expect(screen.getByText("Showing 1 of 2 grounds")).toBeInTheDocument();
  });

  it("shows an empty state for a search with no matches", async () => {
    const user = userEvent.setup();
    renderGrounds();
    await waitFor(() => expect(screen.getByText("Alpha Ground")).toBeInTheDocument());
    await user.type(screen.getByRole("textbox", { name: /search grounds/i }), "NoSuchGround");
    expect(screen.getByText("No grounds match your filters")).toBeInTheDocument();
  });

  it("shows an API failure state", async () => {
    vi.mocked(api.fetchGrounds).mockRejectedValue(new Error("Grounds service unavailable"));
    renderGrounds();
    await waitFor(() => expect(screen.getByText("Unable to load grounds")).toBeInTheDocument());
    expect(screen.getByText("Grounds service unavailable")).toBeInTheDocument();
  });

  it("keeps registered grounds visible when comparison fails", async () => {
    vi.mocked(api.fetchCompare).mockRejectedValue(new Error("Comparison service unavailable"));
    renderGrounds();
    await waitFor(() => expect(screen.getByText("Alpha Ground")).toBeInTheDocument());
    expect(screen.getByText("Beta Ground")).toBeInTheDocument();
    expect(screen.getByText("Comparison unavailable")).toBeInTheDocument();
    expect(screen.getByText(/Comparison service unavailable/)).toBeInTheDocument();
    expect(screen.getAllByText("Observed CPCB AQI").length).toBeGreaterThan(0);
  });

  it("batches comparisons for more than ten grounds without a trailing single-ground request", async () => {
    const grounds = Array.from({ length: 11 }, (_, index) =>
      makeGround({
        ground_id: `g${index}`,
        ground_name: `Ground ${String(index).padStart(2, "0")}`,
        city: "Bengaluru",
      })
    );
    vi.mocked(api.fetchGrounds).mockResolvedValue({
      data: { count: grounds.length, city: null, grounds },
      meta,
    });
    vi.mocked(api.fetchCompare).mockImplementation(async (ids: string[]) => ({
      data: {
        generated_at: "2026-01-01T00:00:00Z",
        forecast_only: false,
        grounds: ids.map((ground_id) =>
          makeScore({
            ground_id,
            ground_name: `Score ${ground_id}`,
            score: 50 + Number(ground_id.slice(1)),
            available: true,
          })
        ),
        ranking: ids,
        weights_configured: {},
        notes: [],
      },
      meta,
    }));
    renderGrounds();
    await waitFor(() => expect(screen.getByText("Ground 10")).toBeInTheDocument());

    expect(vi.mocked(api.fetchCompare).mock.calls.map(([ids]) => ids.length)).toEqual([9, 2]);
    expect(vi.mocked(api.fetchCompare).mock.calls[0][0]).toEqual([
      "g0",
      "g1",
      "g2",
      "g3",
      "g4",
      "g5",
      "g6",
      "g7",
      "g8",
    ]);
    expect(vi.mocked(api.fetchCompare).mock.calls[1][0]).toEqual(["g9", "g10"]);
    expect(screen.getByText("60.0")).toBeInTheDocument();
  });
});
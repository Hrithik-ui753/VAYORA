import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { GroundsPage } from "../pages/GroundsPage";
import * as api from "../api";
import { makeAirQuality, makeGround, meta } from "./fixtures";

vi.mock("../api", () => ({
  fetchGrounds: vi.fn(),
  fetchCompare: vi.fn(),
  fetchAirQuality: vi.fn(),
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
    const links = screen.getAllByRole("link", { name: "View details" });
    expect(links.map((link) => link.getAttribute("href"))).toEqual(["/grounds/g2", "/grounds/g1"]);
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
});
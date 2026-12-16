import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { RecommendationsPage } from "../pages/RecommendationsPage";
import * as api from "../api";
import { makeConfidence, makePracticeResult, makeRecommendations, meta } from "./fixtures";

vi.mock("../api", () => ({
  fetchRecommendations: vi.fn(),
  fetchPracticeWindows: vi.fn(),
}));

function twoRecommendations() {
  const base = makeRecommendations();
  return {
    ...base,
    count: 2,
    grounds: [
      base.grounds[0],
      {
        ...base.grounds[0],
        ground_id: "g2",
        ground_name: "Beta Ground",
        rank: 2,
        score: 65,
        planning_status: "moderate",
        confidence: makeConfidence({ confidence_level: "low", confidence_score: 55 }),
      },
    ],
  };
}

function renderPage() {
  return render(
    <MemoryRouter>
      <RecommendationsPage />
    </MemoryRouter>
  );
}

describe("RecommendationsPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.fetchRecommendations).mockResolvedValue({ data: twoRecommendations(), meta });
    vi.mocked(api.fetchPracticeWindows).mockResolvedValue({ data: makePracticeResult(), meta });
  });

  it("shows ranked grounds", async () => {
    renderPage();
    await waitFor(() => expect(screen.getByText("Alpha Ground")).toBeInTheDocument());
    expect(screen.getByText("Beta Ground")).toBeInTheDocument();
    expect(screen.getByText("Rank 1")).toBeInTheDocument();
    expect(screen.getByText("Rank 2")).toBeInTheDocument();
  });

  it("expands explanations and loads practice opportunity", async () => {
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByText("Alpha Ground")).toBeInTheDocument());
    await user.click(screen.getAllByRole("button", { name: /why this ground/i })[0]);
    expect(screen.getByRole("heading", { name: "Why this ground?" })).toBeInTheDocument();
    expect(screen.getByText(/Ranked 1 of 2 available ground/)).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText(/Best window:/)).toBeInTheDocument());
  });

  it("selects grounds for comparison", async () => {
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByText("Alpha Ground")).toBeInTheDocument());
    const compareButtons = screen.getAllByRole("button", { name: /compare/i });
    await user.click(compareButtons[0]);
    await user.click(compareButtons[1]);
    const link = screen.getByRole("link", { name: /compare selected \(2\)/i });
    expect(link).toHaveAttribute("href", "/compare?grounds=g1,g2");
  });

  it("links to practice windows", async () => {
    renderPage();
    await waitFor(() => expect(screen.getByText("Alpha Ground")).toBeInTheDocument());
    const links = screen.getAllByRole("link", { name: "Open full practice windows" });
    expect(links[0]).toHaveAttribute("href", "/practice-windows?ground=g1");
  });
});
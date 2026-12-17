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

async function loadCity(user: ReturnType<typeof userEvent.setup>, city = "Bengaluru") {
  const input = screen.getByLabelText("City");
  await user.clear(input);
  await user.type(input, city);
  await user.click(screen.getByRole("button", { name: "Load" }));
}

describe("RecommendationsPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.fetchRecommendations).mockResolvedValue({ data: twoRecommendations(), meta });
    vi.mocked(api.fetchPracticeWindows).mockResolvedValue({ data: makePracticeResult(), meta });
  });

  it("starts without a default city and does not request recommendations on mount", () => {
    renderPage();
    expect(screen.getByLabelText("City")).toHaveValue("");
    expect(screen.getByText("Enter a city to see recommendations")).toBeInTheDocument();
    expect(screen.queryByText(/Bengaluru/)).not.toBeInTheDocument();
    expect(api.fetchRecommendations).not.toHaveBeenCalled();
  });

  it("validates an empty city submission without requesting or inventing a city", async () => {
    const user = userEvent.setup();
    renderPage();
    await user.click(screen.getByRole("button", { name: "Load" }));
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Enter a city to load recommendations. No default city is assumed."
    );
    expect(screen.getByLabelText("City")).toHaveAttribute("aria-invalid", "true");
    expect(api.fetchRecommendations).not.toHaveBeenCalled();
  });

  it("shows ranked grounds after the user explicitly submits a city", async () => {
    const user = userEvent.setup();
    renderPage();
    await loadCity(user);
    await waitFor(() => expect(screen.getByText("Alpha Ground")).toBeInTheDocument());
    expect(api.fetchRecommendations).toHaveBeenCalledWith("Bengaluru");
    expect(screen.getByText("Beta Ground")).toBeInTheDocument();
    expect(screen.getByText("Rank 1")).toBeInTheDocument();
    expect(screen.getByText("Rank 2")).toBeInTheDocument();
  });

  it("expands explanations and loads practice opportunity", async () => {
    const user = userEvent.setup();
    renderPage();
    await loadCity(user);
    await waitFor(() => expect(screen.getByText("Alpha Ground")).toBeInTheDocument());
    await user.click(screen.getAllByRole("button", { name: /why this ground/i })[0]);
    expect(screen.getByRole("heading", { name: "Why this ground?" })).toBeInTheDocument();
    expect(screen.getByText(/Ranked 1 of 2 available ground/)).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText(/Best window:/)).toBeInTheDocument());
  });

  it("exposes expanded state, controlled panel id, labelled city input, and named compare controls", async () => {
    const user = userEvent.setup();
    renderPage();
    await loadCity(user);
    await waitFor(() => expect(screen.getByText("Alpha Ground")).toBeInTheDocument());
    const whyButton = screen.getAllByRole("button", { name: /why this ground/i })[0];
    expect(whyButton).toHaveAttribute("aria-expanded", "false");
    expect(whyButton).toHaveAttribute("aria-controls", "why-g1");
    await user.click(whyButton);
    expect(whyButton).toHaveAttribute("aria-expanded", "true");
    expect(document.getElementById("why-g1")).toBeInTheDocument();
    expect(screen.getByLabelText("City")).toHaveValue("Bengaluru");
    const compareButton = screen.getByRole("button", { name: "Compare Alpha Ground" });
    expect(compareButton).toHaveAttribute("aria-pressed", "false");
  });

  it("selects grounds for comparison", async () => {
    const user = userEvent.setup();
    renderPage();
    await loadCity(user);
    await waitFor(() => expect(screen.getByText("Alpha Ground")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: "Compare Alpha Ground" }));
    await user.click(screen.getByRole("button", { name: "Compare Beta Ground" }));
    const link = screen.getByRole("link", { name: /compare selected \(2\)/i });
    expect(link).toHaveAttribute("href", "/compare?grounds=g1,g2");
  });

  it("resets city-scoped expansion and comparison state when the city changes", async () => {
    const user = userEvent.setup();
    renderPage();
    await loadCity(user);
    await waitFor(() => expect(screen.getByText("Alpha Ground")).toBeInTheDocument());
    await user.click(screen.getAllByRole("button", { name: /why this ground/i })[0]);
    await user.click(screen.getByRole("button", { name: "Compare Alpha Ground" }));
    expect(screen.getByRole("heading", { name: "Why this ground?" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Compare Alpha Ground" })).toHaveAttribute("aria-pressed", "true");

    await loadCity(user, "Mumbai");
    await waitFor(() => expect(api.fetchRecommendations).toHaveBeenLastCalledWith("Mumbai"));
    await waitFor(() => expect(screen.getByText("Alpha Ground")).toBeInTheDocument());
    expect(screen.queryByRole("heading", { name: "Why this ground?" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Compare Alpha Ground" })).toHaveAttribute("aria-pressed", "false");
    expect(screen.getByRole("link", { name: "Open Compare page" })).toHaveAttribute("href", "/compare");
  });

  it("retries practice window loading after a failure", async () => {
    vi.mocked(api.fetchPracticeWindows)
      .mockRejectedValueOnce(new Error("Practice windows temporarily unavailable"))
      .mockResolvedValue({ data: makePracticeResult(), meta });
    const user = userEvent.setup();
    renderPage();
    await loadCity(user);
    await waitFor(() => expect(screen.getByText("Alpha Ground")).toBeInTheDocument());
    await user.click(screen.getAllByRole("button", { name: /why this ground/i })[0]);
    await waitFor(() =>
      expect(screen.getByText("Practice windows temporarily unavailable")).toBeInTheDocument()
    );
    await user.click(screen.getByRole("button", { name: "Retry practice windows" }));
    await waitFor(() => expect(screen.getByText(/Best window:/)).toBeInTheDocument());
    expect(api.fetchPracticeWindows).toHaveBeenCalledTimes(2);
  });

  it("links to practice windows", async () => {
    const user = userEvent.setup();
    renderPage();
    await loadCity(user);
    await waitFor(() => expect(screen.getByText("Alpha Ground")).toBeInTheDocument());
    const links = screen.getAllByRole("link", { name: "Open full practice windows" });
    expect(links[0]).toHaveAttribute("href", "/practice-windows?ground=g1");
  });
});

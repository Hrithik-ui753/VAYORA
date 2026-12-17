import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { LandingPage } from "../pages/LandingPage";

function renderPage() {
  return render(
    <MemoryRouter>
      <LandingPage />
    </MemoryRouter>
  );
}

describe("LandingPage", () => {
  it("explains the product concepts and deterministic rule-based scoring", () => {
    renderPage();
    expect(screen.getByRole("heading", { name: /find a comparatively better time and place to practise/i })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "How to read VAYORA" })).toBeInTheDocument();
    expect(screen.getByText(/deterministic, rule-based logic/)).toBeInTheDocument();
    expect(screen.getByText(/not a trained machine-learning model/i)).toBeInTheDocument();
    expect(screen.getByText(/not a statistical probability/i)).toBeInTheDocument();
    expect(screen.getByText(/Observed vs modelled/)).toBeInTheDocument();
    expect(screen.getByText(/never mixed on one scale/i)).toBeInTheDocument();
    expect(screen.getByText(/fixed India\s+Standard Time/i)).toBeInTheDocument();
    expect(screen.getByText(/:00 or :30 IST/i)).toBeInTheDocument();
  });

  it("labels the demo preview as synthetic and uses IST planning times", () => {
    renderPage();
    expect(screen.getByText("Demo data")).toBeInTheDocument();
    expect(screen.getByText("19:00 - 22:00 IST")).toBeInTheDocument();
    expect(screen.getByText(/Illustrative synthetic demo only/i)).toBeInTheDocument();
  });

  it("provides onboarding calls to action and sign-in access", () => {
    renderPage();
    expect(screen.getByRole("link", { name: "Open dashboard" })).toHaveAttribute("href", "/dashboard");
    expect(screen.getByRole("link", { name: "Plan practice session" })).toHaveAttribute("href", "/practice-sessions");
    expect(screen.getByRole("link", { name: "Browse grounds" })).toHaveAttribute("href", "/grounds");
    expect(screen.getByRole("link", { name: "Sign in" })).toHaveAttribute("href", "/login");
  });
});

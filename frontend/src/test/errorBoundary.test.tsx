import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ErrorBoundary } from "../components/ErrorBoundary";

let throwEnabled = true;

function ConditionalThrower() {
  if (throwEnabled) throw new Error("boom");
  return <p>healthy child</p>;
}

describe("ErrorBoundary", () => {
  beforeEach(() => {
    throwEnabled = true;
    vi.restoreAllMocks();
  });

  it("renders children when healthy", () => {
    throwEnabled = false;
    render(
      <ErrorBoundary>
        <ConditionalThrower />
      </ErrorBoundary>
    );
    expect(screen.getByText("healthy child")).toBeInTheDocument();
  });

  it("shows fallback when child throws", () => {
    const consoleSpy = vi.spyOn(console, "error").mockImplementation(() => undefined);
    render(
      <ErrorBoundary>
        <ConditionalThrower />
      </ErrorBoundary>
    );
    expect(screen.getByText("Something went wrong")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("Something went wrong");
    expect(screen.getByRole("link", { name: "Go to dashboard" })).toHaveAttribute("href", "/dashboard");
    expect(screen.queryByText("boom")).not.toBeInTheDocument();
    expect(screen.queryByText(/ConditionalThrower/)).not.toBeInTheDocument();
    consoleSpy.mockRestore();
  });

  it("resets after retry", async () => {
    const user = userEvent.setup();
    const consoleSpy = vi.spyOn(console, "error").mockImplementation(() => undefined);
    render(
      <ErrorBoundary>
        <ConditionalThrower />
      </ErrorBoundary>
    );
    throwEnabled = false;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(screen.getByText("healthy child")).toBeInTheDocument();
    consoleSpy.mockRestore();
  });
});
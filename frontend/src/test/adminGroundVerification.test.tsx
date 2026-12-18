import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AdminGroundVerificationPage } from "../pages/AdminGroundVerificationPage";
import * as api from "../api";
import { meta } from "./fixtures";

vi.mock("../api", () => ({
  fetchAdminDiscoveredFacilities: vi.fn(),
  verifyDiscoveredFacility: vi.fn(),
  rejectDiscoveredFacility: vi.fn(),
  requestDiscoveredFacilityInfo: vi.fn(),
  registerDiscoveredFacility: vi.fn(),
}));

function makeFacility(overrides: Record<string, unknown> = {}) {
  return {
    discovery_id: "osm-node-1",
    name: "Test Ground",
    latitude: 17.385,
    longitude: 78.4867,
    classification: "likely_cricket",
    verification_status: "discovered",
    osm_type: "node",
    osm_id: "1",
    possible_duplicates: [],
    ...overrides,
  };
}

function renderPage() {
  return render(
    <MemoryRouter>
      <AdminGroundVerificationPage />
    </MemoryRouter>
  );
}

describe("AdminGroundVerificationPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.fetchAdminDiscoveredFacilities).mockResolvedValue({
      data: { count: 1, facilities: [makeFacility()] },
      meta,
    } as any);
    vi.mocked(api.verifyDiscoveredFacility).mockResolvedValue({
      data: makeFacility({ verification_status: "verified" }),
      meta,
    } as any);
    vi.mocked(api.rejectDiscoveredFacility).mockResolvedValue({
      data: makeFacility({ verification_status: "rejected" }),
      meta,
    } as any);
    vi.mocked(api.requestDiscoveredFacilityInfo).mockResolvedValue({
      data: makeFacility({ verification_status: "needs_information" }),
      meta,
    } as any);
    vi.mocked(api.registerDiscoveredFacility).mockResolvedValue({
      data: { ground_id: "ground-osm-node-1" },
      meta,
    } as any);
    vi.spyOn(window, "confirm").mockReturnValue(true);
  });

  it("shows loading state then facilities", async () => {
    renderPage();
    expect(screen.getByText("Loading...")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText("Test Ground")).toBeInTheDocument());
    expect(screen.getByText(/likely_cricket/)).toBeInTheDocument();
  });

  it("shows empty state", async () => {
    vi.mocked(api.fetchAdminDiscoveredFacilities).mockResolvedValue({
      data: { count: 0, facilities: [] },
      meta,
    } as any);
    renderPage();
    await waitFor(() => expect(screen.getByText("No discovered facilities.")).toBeInTheDocument());
  });

  it("shows error and retry on load failure", async () => {
    vi.mocked(api.fetchAdminDiscoveredFacilities).mockRejectedValueOnce(new Error("boom"));
    renderPage();
    await waitFor(() => expect(screen.getByText(/boom/)).toBeInTheDocument());
    // retry
    vi.mocked(api.fetchAdminDiscoveredFacilities).mockResolvedValue({
      data: { count: 1, facilities: [makeFacility()] },
      meta,
    } as any);
    await userEvent.setup().click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(screen.getByText("Test Ground")).toBeInTheDocument());
  });

  it("verifies facility", async () => {
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByText("Test Ground")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: "Verify" }));
    await waitFor(() =>
      expect(api.verifyDiscoveredFacility).toHaveBeenCalledWith("osm-node-1", "Verified")
    );
    // reload called
    expect(api.fetchAdminDiscoveredFacilities).toHaveBeenCalledTimes(2);
  });

  it("rejects facility", async () => {
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByText("Test Ground")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: "Reject" }));
    await waitFor(() =>
      expect(api.rejectDiscoveredFacility).toHaveBeenCalledWith("osm-node-1", "Rejected")
    );
  });

  it("requests info", async () => {
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByText("Test Ground")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: "Request info" }));
    await waitFor(() =>
      expect(api.requestDiscoveredFacilityInfo).toHaveBeenCalledWith("osm-node-1", "More info")
    );
  });

  it("registers verified facility", async () => {
    vi.mocked(api.fetchAdminDiscoveredFacilities).mockResolvedValue({
      data: { count: 1, facilities: [makeFacility({ verification_status: "verified" })] },
      meta,
    } as any);
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByRole("button", { name: "Register" })).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: "Register" }));
    await waitFor(() =>
      expect(api.registerDiscoveredFacility).toHaveBeenCalled()
    );
    const call = vi.mocked(api.registerDiscoveredFacility).mock.calls[0];
    expect(call[0]).toBe("osm-node-1");
    expect(call[1]).toMatchObject({ ground_name: "Test Ground", latitude: 17.385, longitude: 78.4867 });
  });

  it("does not show Register for non-verified", async () => {
    renderPage();
    await waitFor(() => expect(screen.getByText("Test Ground")).toBeInTheDocument());
    expect(screen.queryByRole("button", { name: "Register" })).not.toBeInTheDocument();
  });

  it("shows possible duplicates", async () => {
    vi.mocked(api.fetchAdminDiscoveredFacilities).mockResolvedValue({
      data: { count: 1, facilities: [makeFacility({ possible_duplicates: ["osm-node-2"] })] },
      meta,
    } as any);
    renderPage();
    await waitFor(() => expect(screen.getByText(/Possible duplicates: osm-node-2/)).toBeInTheDocument());
  });

  it("disables buttons during busy", async () => {
    let resolveFn: any;
    vi.mocked(api.verifyDiscoveredFacility).mockImplementation(
      () => new Promise((resolve) => { resolveFn = resolve; })
    );
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByText("Test Ground")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: "Verify" }));
    // while pending, buttons disabled
    expect(screen.getByRole("button", { name: "Reject" })).toBeDisabled();
    resolveFn({ data: makeFacility({ verification_status: "verified" }), meta });
    await waitFor(() => expect(screen.getByRole("button", { name: "Reject" })).not.toBeDisabled());
  });

  it("shows error on action failure and recovers", async () => {
    vi.mocked(api.verifyDiscoveredFacility).mockRejectedValueOnce(new Error("verify failed"));
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByText("Test Ground")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: "Verify" }));
    await waitFor(() => expect(screen.getByText(/verify failed/)).toBeInTheDocument());
    // can retry
    vi.mocked(api.verifyDiscoveredFacility).mockResolvedValue({
      data: makeFacility({ verification_status: "verified" }),
      meta,
    } as any);
    await user.click(screen.getByRole("button", { name: "Verify" }));
    await waitFor(() => expect(api.verifyDiscoveredFacility).toHaveBeenCalledTimes(2));
  });
});

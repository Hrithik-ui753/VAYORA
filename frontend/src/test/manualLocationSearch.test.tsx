import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { GroundsPage } from "../pages/GroundsPage";
import * as api from "../api";
import * as location from "../services/locationDiscovery";
import type { Ground } from "../types";
import {
  makeAirQuality,
  makeGround,
  makeNearbyPlaces,
  makePlaceEnvironment,
  makePracticeResult,
  meta,
} from "./fixtures";

vi.mock("../api", () => ({
  fetchGrounds: vi.fn(),
  fetchCompare: vi.fn(),
  fetchAirQuality: vi.fn(),
  fetchPracticeWindows: vi.fn(),
  fetchNearbyPlaces: vi.fn(),
  fetchGeocodeSearch: vi.fn(),
  fetchPlaceEnvironment: vi.fn(),
  reportDiscoveryIssue: vi.fn(),
}));

vi.mock("../services/locationDiscovery", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../services/locationDiscovery")>();
  return { ...actual, requestCurrentLocation: vi.fn(), reverseGeocode: vi.fn() };
});

const userCoords = { latitude: 12.9716, longitude: 77.5946 };

function registeredGrounds(): Ground[] {
  return [makeGround({ ground_id: "reg-1", ground_name: "Registered One", city: "Bengaluru", latitude: 12.98, longitude: 77.5946 })];
}

function setupApi() {
  const grounds = registeredGrounds();
  vi.mocked(api.fetchGrounds).mockResolvedValue({ data: { count: grounds.length, city: null, grounds }, meta });
  vi.mocked(api.fetchCompare).mockResolvedValue({ data: { generated_at: "2026-01-01T00:00:00Z", forecast_only: true, grounds: [], ranking: [], weights_configured: {}, notes: [] }, meta });
  vi.mocked(api.fetchAirQuality).mockResolvedValue({ data: makeAirQuality(), meta });
  vi.mocked(api.fetchPracticeWindows).mockResolvedValue({ data: makePracticeResult({ ground_id: "reg-1" }), meta });
  vi.mocked(api.fetchNearbyPlaces).mockResolvedValue({ data: makeNearbyPlaces({ places: [], count: 0 }), meta });
  vi.mocked(api.fetchPlaceEnvironment).mockResolvedValue({ data: makePlaceEnvironment(), meta });
  vi.mocked(api.reportDiscoveryIssue).mockResolvedValue({ data: { accepted: true as const, report_type: "other" as const, note: "ok" }, meta });
  vi.mocked(api.fetchGeocodeSearch).mockResolvedValue({
    data: {
      query: "Hyderabad",
      results: [
        { display_name: "Hyderabad, Telangana, India", latitude: 17.385044, longitude: 78.486671, type: "city", importance: 0.8, city: "Hyderabad", country: "India" },
        { display_name: "Hyderabad, Sindh, Pakistan", latitude: 25.396, longitude: 68.3578, type: "city", importance: 0.5, city: "Hyderabad", country: "Pakistan" },
      ],
    },
    meta,
  });
}

function renderGrounds() {
  return render(<MemoryRouter><GroundsPage /></MemoryRouter>);
}

beforeEach(() => {
  vi.clearAllMocks();
  setupApi();
  vi.mocked(location.requestCurrentLocation).mockResolvedValue(userCoords);
  vi.mocked(location.reverseGeocode).mockResolvedValue({ city: "Bengaluru", locality: "Indiranagar", region: "Karnataka", country: "India" });
});

describe("Manual location search", () => {
  it("does not search geocoder until explicit submit", async () => {
    const user = userEvent.setup();
    renderGrounds();
    await screen.findByText("Registered One");
    const input = screen.getByRole("textbox", { name: "Manual location search" });
    await user.type(input, "Hyderabad");
    expect(api.fetchGeocodeSearch).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: /search location/i }));
    await waitFor(() => expect(api.fetchGeocodeSearch).toHaveBeenCalledWith("Hyderabad"));
  });

  it("shows multiple geocoding matches and requires selection", async () => {
    const user = userEvent.setup();
    renderGrounds();
    await screen.findByText("Registered One");
    await user.type(screen.getByRole("textbox", { name: "Manual location search" }), "Hyderabad");
    await user.click(screen.getByRole("button", { name: /search location/i }));
    await waitFor(() => expect(screen.getByText("Hyderabad, Telangana, India")).toBeInTheDocument());
    expect(screen.getByText("Hyderabad, Sindh, Pakistan")).toBeInTheDocument();
    // Discovery not started until selection
    expect(api.fetchNearbyPlaces).not.toHaveBeenCalled();
  });

  it("selecting a result starts discovery with resolved coordinates and labels manual mode", async () => {
    const user = userEvent.setup();
    renderGrounds();
    await screen.findByText("Registered One");
    await user.type(screen.getByRole("textbox", { name: "Manual location search" }), "Hyderabad");
    await user.click(screen.getByRole("button", { name: /search location/i }));
    await waitFor(() => expect(screen.getByText("Hyderabad, Telangana, India")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: /Hyderabad, Telangana, India/i }));
    await waitFor(() => expect(api.fetchNearbyPlaces).toHaveBeenCalledWith({ latitude: 17.385044, longitude: 78.486671, radiusKm: 50 }));
    expect(screen.getByText("Searching around your selected location.")).toBeInTheDocument();
  });

  it("empty input shows error and no geocode call", async () => {
    const user = userEvent.setup();
    renderGrounds();
    await screen.findByText("Registered One");
    await user.click(screen.getByRole("button", { name: /search location/i }));
    expect(await screen.findByText(/Enter at least two characters/)).toBeInTheDocument();
    expect(api.fetchGeocodeSearch).not.toHaveBeenCalled();
  });

  it("whitespace-only input shows error and no geocode call", async () => {
    const user = userEvent.setup();
    renderGrounds();
    await screen.findByText("Registered One");
    await user.type(screen.getByRole("textbox", { name: "Manual location search" }), "   ");
    await user.click(screen.getByRole("button", { name: /search location/i }));
    expect(await screen.findByText(/Enter at least two characters/)).toBeInTheDocument();
    expect(api.fetchGeocodeSearch).not.toHaveBeenCalled();
  });

  it("no matching results shows not-found error", async () => {
    vi.mocked(api.fetchGeocodeSearch).mockResolvedValue({ data: { query: "zzzz", results: [] }, meta });
    const user = userEvent.setup();
    renderGrounds();
    await screen.findByText("Registered One");
    await user.type(screen.getByRole("textbox", { name: "Manual location search" }), "zzzz");
    await user.click(screen.getByRole("button", { name: /search location/i }));
    expect(await screen.findByText(/No matching location found/)).toBeInTheDocument();
  });

  it("geocoder failure shows unavailable, not zero results", async () => {
    vi.mocked(api.fetchGeocodeSearch).mockRejectedValue(new Error("Geocoder down"));
    const user = userEvent.setup();
    renderGrounds();
    await screen.findByText("Registered One");
    await user.type(screen.getByRole("textbox", { name: "Manual location search" }), "Hyderabad");
    await user.click(screen.getByRole("button", { name: /search location/i }));
    expect(await screen.findByText(/Geocoder down/)).toBeInTheDocument();
    expect(screen.queryByText(/No matching location found/)).not.toBeInTheDocument();
  });

  it("GPS to manual switch clears stale GPS results", async () => {
    const user = userEvent.setup();
    renderGrounds();
    await screen.findByText("Registered One");
    // grant GPS first
    await user.click(screen.getByRole("button", { name: /use my location/i }));
    await waitFor(() => expect(screen.getByText("Searching for cricket facilities within 50 km of your location.")).toBeInTheDocument());
    // now manual search
    await user.type(screen.getByRole("textbox", { name: "Manual location search" }), "Hyderabad");
    await user.click(screen.getByRole("button", { name: /search location/i }));
    await waitFor(() => expect(screen.getByText("Hyderabad, Telangana, India")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: /Hyderabad, Telangana, India/i }));
    await waitFor(() => expect(screen.getByText("Searching around your selected location.")).toBeInTheDocument());
    expect(screen.queryByText("Searching for cricket facilities within 50 km of your location.")).not.toBeInTheDocument();
  });

  it("clearing selected manual location removes discovery section", async () => {
    const user = userEvent.setup();
    renderGrounds();
    await screen.findByText("Registered One");
    await user.type(screen.getByRole("textbox", { name: "Manual location search" }), "Hyderabad");
    await user.click(screen.getByRole("button", { name: /search location/i }));
    await waitFor(() => expect(screen.getByText("Hyderabad, Telangana, India")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: /Hyderabad, Telangana, India/i }));
    await waitFor(() => expect(screen.getByText("Searching around your selected location.")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: /clear selected location/i }));
    expect(screen.queryByRole("region", { name: "Nearby cricket facilities" })).not.toBeInTheDocument();
  });

  it("GPS to manual switch clears detected city state", async () => {
    const user = userEvent.setup();
    renderGrounds();
    await screen.findByText("Registered One");
    await user.click(screen.getByRole("button", { name: /use my location/i }));
    await waitFor(() => expect(screen.getByText("Detected city:")).toBeInTheDocument());
    await user.type(screen.getByRole("textbox", { name: "Manual location search" }), "Hyderabad");
    await user.click(screen.getByRole("button", { name: /search location/i }));
    await waitFor(() => expect(screen.getByText("Hyderabad, Telangana, India")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: /Hyderabad, Telangana, India/i }));
    await waitFor(() => expect(screen.getByText("Searching around your selected location.")).toBeInTheDocument());
    expect(screen.queryByText("Detected city:")).not.toBeInTheDocument();
  });

  it("delayed GPS response does not overwrite manual mode", async () => {
    let resolveLocation: ((value: { latitude: number; longitude: number }) => void) | undefined;
    vi.mocked(location.requestCurrentLocation).mockImplementation(
      () => new Promise((resolve) => { resolveLocation = resolve; })
    );
    const user = userEvent.setup();
    renderGrounds();
    await screen.findByText("Registered One");
    await user.click(screen.getByRole("button", { name: /use my location/i }));
    await user.type(screen.getByRole("textbox", { name: "Manual location search" }), "Hyderabad");
    await user.click(screen.getByRole("button", { name: /search location/i }));
    await waitFor(() => expect(screen.getByText("Hyderabad, Telangana, India")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: /Hyderabad, Telangana, India/i }));
    await waitFor(() => expect(screen.getByText("Searching around your selected location.")).toBeInTheDocument());
    if (resolveLocation) resolveLocation(userCoords);
    await waitFor(() => expect(screen.getByText("Searching around your selected location.")).toBeInTheDocument());
    expect(screen.queryByText("Searching for cricket facilities within 50 km of your location.")).not.toBeInTheDocument();
  });

  it("delayed geocode response does not overwrite GPS mode", async () => {
    let resolveGeocode: ((value: any) => void) | undefined;
    vi.mocked(api.fetchGeocodeSearch).mockImplementation(
      () => new Promise((resolve) => { resolveGeocode = resolve; })
    );
    const user = userEvent.setup();
    renderGrounds();
    await screen.findByText("Registered One");
    await user.type(screen.getByRole("textbox", { name: "Manual location search" }), "Hyderabad");
    await user.click(screen.getByRole("button", { name: /search location/i }));
    await user.click(screen.getByRole("button", { name: /use my location/i }));
    await waitFor(() => expect(screen.getByText("Searching for cricket facilities within 50 km of your location.")).toBeInTheDocument());
    if (resolveGeocode) resolveGeocode({ data: { query: "Hyderabad", results: [{ display_name: "Late Result", latitude: 1, longitude: 2 }] }, meta });
    await waitFor(() => expect(screen.queryByText("Late Result")).not.toBeInTheDocument());
    expect(screen.getByText("Searching for cricket facilities within 50 km of your location.")).toBeInTheDocument();
  });
});

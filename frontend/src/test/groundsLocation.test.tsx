import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { GroundsPage } from "../pages/GroundsPage";
import * as api from "../api";
import * as location from "../services/locationDiscovery";
import {
  makeAirQuality,
  makeForecastSlot,
  makeGround,
  makeNearbyPlaces,
  makeObservedRecord,
  makePlaceEnvironment,
  makePracticeResult,
  makeScore,
  meta,
} from "./fixtures";
import type { Ground } from "../types";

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
  return {
    ...actual,
    requestCurrentLocation: vi.fn(),
    reverseGeocode: vi.fn(),
  };
});

const userCoords = { latitude: 12.9716, longitude: 77.5946 };

function defaultGrounds(): Ground[] {
  return [
    makeGround({
      ground_id: "g-near",
      ground_name: "Near Ground",
      city: "Bengaluru",
      latitude: 12.98,
      longitude: 77.5946,
      address: "1 Near Road",
    }),
    makeGround({
      ground_id: "g-mid",
      ground_name: "Mid Ground",
      city: "Bengaluru",
      latitude: 13.04,
      longitude: 77.5946,
      address: "2 Mid Road",
    }),
    makeGround({
      ground_id: "g-far",
      ground_name: "Far Ground",
      city: "Bengaluru",
      latitude: 13.14,
      longitude: 77.5946,
      address: "3 Far Road",
    }),
    makeGround({
      ground_id: "g-very-far",
      ground_name: "Very Far Ground",
      city: "Bengaluru",
      latitude: 13.4,
      longitude: 77.5946,
      address: "4 Very Far Road",
    }),
    makeGround({
      ground_id: "g-no-coords",
      ground_name: "No Coordinates Ground",
      city: "Bengaluru",
      latitude: Number.NaN,
      longitude: Number.NaN,
      address: "5 Missing Coordinates Road",
    }),
    makeGround({
      ground_id: "g-mumbai",
      ground_name: "Mumbai Ground",
      city: "Mumbai",
      latitude: 19.076,
      longitude: 72.8777,
      address: "6 Mumbai Road",
    }),
  ];
}

function airQualityFor(groundId: string) {
  const base = makeAirQuality();
  return makeAirQuality({
    observed: {
      available: true,
      usable_for_scoring: true,
      effective_status: "fresh",
      record: makeObservedRecord({
        ground_id: groundId,
        cpcb_aqi: 142,
        observed_at: "2026-01-01T05:00:00Z",
        source: "CPCB",
      }),
      data_age_minutes: 10,
      warnings: [],
      note: "Latest observed reading.",
    },
    forecast: {
      ...base.forecast,
      available: true,
      source: "Open-Meteo",
      fetched_at: "2026-01-01T05:00:00Z",
      slot_count: 24,
      is_stale: false,
      effective_status: "fresh",
      slots: [
        makeForecastSlot({
          forecast_at: "2026-01-01T06:00:00Z",
          pm2_5: 48.5,
          pm10: 82.1,
        }),
      ],
    },
  });
}

function renderGrounds() {
  return render(
    <MemoryRouter>
      <GroundsPage />
    </MemoryRouter>
  );
}

function setupApi(grounds: Ground[] = defaultGrounds()) {
  vi.mocked(api.fetchGrounds).mockResolvedValue({
    data: { count: grounds.length, city: null, grounds },
    meta,
  });
  vi.mocked(api.fetchCompare).mockResolvedValue({
    data: {
      generated_at: "2026-01-01T00:00:00Z",
      forecast_only: false,
      grounds: grounds.map((ground, index) =>
        makeScore({
          ground_id: ground.ground_id,
          ground_name: ground.ground_name,
          city: ground.city,
          score: 70 + index,
          rank: index + 1,
          available: true,
        })
      ),
      ranking: grounds.map((ground) => ground.ground_id),
      weights_configured: {},
      notes: [],
    },
    meta,
  });
  vi.mocked(api.fetchAirQuality).mockImplementation(async (groundId) => ({
    data: airQualityFor(groundId),
    meta,
  }));
  vi.mocked(api.fetchPracticeWindows).mockImplementation(async (groundId) => {
    if (groundId === "g-mid") throw new Error("Practice service unavailable");
    const ground = grounds.find((item) => item.ground_id === groundId);
    return {
      data: makePracticeResult({
        ground_id: groundId,
        ground_name: ground?.ground_name ?? "Ground",
      }),
      meta,
    };
  });
}

beforeEach(() => {
  vi.clearAllMocks();
  localStorage.clear();
  sessionStorage.clear();
  setupApi();
  vi.mocked(location.requestCurrentLocation).mockResolvedValue(userCoords);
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
  vi.mocked(location.reverseGeocode).mockResolvedValue({
    city: "Bengaluru",
    locality: "Indiranagar",
    region: "Karnataka",
    country: "India",
  });
});

describe("GroundsPage location discovery", () => {
  it("explains location use and does not request permission on render", async () => {
    renderGrounds();
    await screen.findByText("Near Ground");

    expect(screen.getByRole("heading", { name: "Find grounds near you" })).toBeInTheDocument();
    expect(screen.getByText(/Allow location access only when you choose/i)).toBeInTheDocument();
    expect(screen.getByText(/not tracked or stored in this browser/i)).toBeInTheDocument();
    expect(location.requestCurrentLocation).not.toHaveBeenCalled();
    expect(location.reverseGeocode).not.toHaveBeenCalled();
    expect(screen.queryByText(/Detected city:/)).not.toBeInTheDocument();
    expect(screen.queryByText(/km away/)).not.toBeInTheDocument();
  });

  it("uses granted location, shows detected city, sorts by distance, and enriches nearby cards", async () => {
    const user = userEvent.setup();
    renderGrounds();
    await screen.findByText("Near Ground");

    await user.click(screen.getByRole("button", { name: /use my location/i }));

    await screen.findByText("Detected city:");
    await waitFor(() =>
      expect(screen.getByText("Detected city:").closest("p")).toHaveTextContent(
        "Detected city: Bengaluru · Indiranagar, Karnataka"
      )
    );
    expect(await screen.findByText("Showing 4 of 4 nearby grounds within 50 km")).toBeInTheDocument();
    expect(location.requestCurrentLocation).toHaveBeenCalledTimes(1);
    expect(location.reverseGeocode).toHaveBeenCalledWith(userCoords);

    const detailLinks = screen.getAllByRole("link", { name: /^.* — view details$/ });
    expect(detailLinks.map((link) => link.getAttribute("href"))).toEqual([
      "/grounds/g-near",
      "/grounds/g-mid",
      "/grounds/g-far",
      "/grounds/g-very-far",
    ]);
    expect(screen.getByText("0.9 km away")).toBeInTheDocument();
    expect(screen.getByText("7.6 km away")).toBeInTheDocument();
    expect(screen.queryByText("No Coordinates Ground")).not.toBeInTheDocument();
    expect(
      screen.getByText(/1 registered ground is excluded from nearby results/i)
    ).toBeInTheDocument();

    await waitFor(() =>
      expect(screen.getAllByText(/01 Jan 2026, 11:30 IST to 14:30 IST/).length).toBeGreaterThan(0)
    );
    expect(screen.getAllByText("142 (fresh)").length).toBeGreaterThan(0);
    expect(screen.getAllByText(/Observed 01 Jan 2026, 10:30 IST · CPCB/).length).toBeGreaterThan(0);
    expect(screen.getAllByText("24 slots (fresh)").length).toBeGreaterThan(0);
    expect(
      screen.getAllByText(/Next slot 01 Jan 2026, 11:30 IST: PM2\.5 48\.5 · PM10 82\.1/).length
    ).toBeGreaterThan(0);
    expect(
      screen.getAllByText("Fetched 01 Jan 2026, 10:30 IST · Open-Meteo").length
    ).toBeGreaterThan(0);
    expect(screen.getByText("Unavailable (load failed)")).toBeInTheDocument();
    expect(screen.getAllByText("medium").length).toBeGreaterThan(0);
    expect(screen.queryByText("12.9716")).not.toBeInTheDocument();
    expect(screen.queryByText("77.5946")).not.toBeInTheDocument();
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
  });

  it("shows an explicit error when location permission is denied and still allows manual city search", async () => {
    vi.mocked(location.requestCurrentLocation).mockRejectedValue(
      new location.LocationDiscoveryError(
        "denied",
        "Location permission was denied. Allow location access in your browser or search by city instead."
      )
    );
    const user = userEvent.setup();
    renderGrounds();
    await screen.findByText("Near Ground");

    await user.click(screen.getByRole("button", { name: /use my location/i }));

    expect(await screen.findByText("Location unavailable")).toBeInTheDocument();
    expect(screen.getByText(/permission was denied/i)).toBeInTheDocument();
    expect(location.reverseGeocode).not.toHaveBeenCalled();

    await user.selectOptions(
      screen.getByRole("combobox", { name: "Manual city search" }),
      "Mumbai"
    );
    expect(screen.getByText("Mumbai Ground")).toBeInTheDocument();
    expect(screen.queryByText("Near Ground")).not.toBeInTheDocument();
    expect(screen.getByText("Showing 1 of 6 grounds")).toBeInTheDocument();
  });

  it("shows an explicit timeout error without assuming a city", async () => {
    vi.mocked(location.requestCurrentLocation).mockRejectedValue(
      new location.LocationDiscoveryError(
        "timeout",
        "Location request timed out. Try again with Refresh location or search by city instead."
      )
    );
    const user = userEvent.setup();
    renderGrounds();
    await screen.findByText("Near Ground");

    await user.click(screen.getByRole("button", { name: /use my location/i }));

    expect(await screen.findByText("Location unavailable")).toBeInTheDocument();
    expect(screen.getByText(/request timed out/i)).toBeInTheDocument();
    expect(screen.queryByText(/Detected city:/)).not.toBeInTheDocument();
  });

  it("keeps nearby results when reverse geocoding fails and does not assume a city", async () => {
    vi.mocked(location.reverseGeocode).mockRejectedValue(
      new location.ReverseGeocodeError("City detection is unavailable right now.")
    );
    const user = userEvent.setup();
    renderGrounds();
    await screen.findByText("Near Ground");

    await user.click(screen.getByRole("button", { name: /use my location/i }));

    expect(await screen.findByText("City not detected")).toBeInTheDocument();
    expect(
      screen.getByText(/Nearby grounds are still shown using your location/i)
    ).toBeInTheDocument();
    expect(screen.queryByText(/Detected city:/)).not.toBeInTheDocument();
    expect(await screen.findByText("Showing 4 of 4 nearby grounds within 50 km")).toBeInTheDocument();
    expect(screen.getByText("Near Ground")).toBeInTheDocument();

    await user.selectOptions(
      screen.getByRole("combobox", { name: "Manual city search" }),
      "Mumbai"
    );
    expect(screen.getByText("Mumbai Ground")).toBeInTheDocument();
    expect(screen.queryByText(/within 50 km/)).not.toBeInTheDocument();
  });

  it("filters by 5, 10, 25 and 50 km radii and sorts by distance", async () => {
    const user = userEvent.setup();
    renderGrounds();
    await screen.findByText("Near Ground");
    await user.click(screen.getByRole("button", { name: /use my location/i }));
    await screen.findByText("Showing 4 of 4 nearby grounds within 50 km");

    const radius = screen.getByRole("combobox", { name: "Search radius" });
    expect(within(radius).getAllByRole("option").map((option) => option.getAttribute("value"))).toEqual([
      "5",
      "10",
      "25",
      "50",
    ]);

    await user.selectOptions(radius, "5");
    expect(screen.getByText("Showing 1 of 1 nearby grounds within 5 km")).toBeInTheDocument();
    expect(screen.queryByText("Mid Ground")).not.toBeInTheDocument();

    await user.selectOptions(radius, "10");
    expect(screen.getByText("Showing 2 of 2 nearby grounds within 10 km")).toBeInTheDocument();
    expect(screen.getByText("Mid Ground")).toBeInTheDocument();

    await user.selectOptions(radius, "25");
    expect(screen.getByText("Showing 3 of 3 nearby grounds within 25 km")).toBeInTheDocument();
    expect(screen.getByText("Far Ground")).toBeInTheDocument();
    expect(screen.queryByText("Very Far Ground")).not.toBeInTheDocument();

    await user.selectOptions(radius, "50");
    expect(screen.getByText("Showing 4 of 4 nearby grounds within 50 km")).toBeInTheDocument();
    expect(screen.getByText("Very Far Ground")).toBeInTheDocument();
    expect(screen.getByText("47.6 km away")).toBeInTheDocument();

    const detailLinks = screen.getAllByRole("link", { name: /view details/i });
    expect(detailLinks.map((link) => link.getAttribute("href"))).toEqual([
      "/grounds/g-near",
      "/grounds/g-mid",
      "/grounds/g-far",
      "/grounds/g-very-far",
    ]);

    await user.click(screen.getByRole("button", { name: /toggle sort direction/i }));
    const reversedLinks = screen.getAllByRole("link", { name: /view details/i });
    expect(reversedLinks.map((link) => link.getAttribute("href"))).toEqual([
      "/grounds/g-very-far",
      "/grounds/g-far",
      "/grounds/g-mid",
      "/grounds/g-near",
    ]);
  });

  it("shows an explicit no-nearby state with radius expansion and excludes invalid coordinates", async () => {
    setupApi([
      makeGround({
        ground_id: "g-mumbai",
        ground_name: "Mumbai Ground",
        city: "Mumbai",
        latitude: 19.076,
        longitude: 72.8777,
      }),
      makeGround({
        ground_id: "g-no-coords",
        ground_name: "No Coordinates Ground",
        city: "Bengaluru",
        latitude: Number.NaN,
        longitude: Number.NaN,
      }),
    ]);
    const user = userEvent.setup();
    renderGrounds();
    await screen.findByText("Mumbai Ground");
    await user.click(screen.getByRole("button", { name: /use my location/i }));

    expect(await screen.findByText("No registered grounds within 50 km")).toBeInTheDocument();
    expect(screen.getByText(/1 registered ground lacks valid coordinates/i)).toBeInTheDocument();
    expect(screen.getByText(/Maximum radius selected/i)).toBeInTheDocument();
    expect(screen.queryByText(/Mumbai Ground/)).not.toBeInTheDocument();

    // Smaller filters can be expanded step by step.
    const radius = screen.getByRole("combobox", { name: "Search radius" });
    await user.selectOptions(radius, "5");
    expect(await screen.findByText("No registered grounds within 5 km")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Expand to 10 km" }));
    expect(await screen.findByText("No registered grounds within 10 km")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Expand to 25 km" }));
    expect(await screen.findByText("No registered grounds within 25 km")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Expand to 50 km" }));
    expect(await screen.findByText("No registered grounds within 50 km")).toBeInTheDocument();
    expect(screen.queryByText(/km away/)).not.toBeInTheDocument();
    expect(screen.queryByText(/Mumbai Ground/)).not.toBeInTheDocument();
  });

  it("supports manual city selection that clears nearby mode and coordinates", async () => {
    const user = userEvent.setup();
    renderGrounds();
    await screen.findByText("Near Ground");
    await user.click(screen.getByRole("button", { name: /use my location/i }));
    await screen.findByText("Showing 4 of 4 nearby grounds within 50 km");
    expect(screen.queryByRole("button", { name: /use my location/i })).not.toBeInTheDocument();

    await user.selectOptions(
      screen.getByRole("combobox", { name: "Manual city search" }),
      "Mumbai"
    );

    expect(screen.getByText("Mumbai Ground")).toBeInTheDocument();
    expect(screen.queryByText("Near Ground")).not.toBeInTheDocument();
    expect(screen.getByText("Showing 1 of 6 grounds")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /use my location/i })).toBeInTheDocument();
    expect(screen.queryByText(/nearby grounds within/)).not.toBeInTheDocument();
    expect(screen.queryByText(/km away/)).not.toBeInTheDocument();
    expect(screen.queryByRole("combobox", { name: "Search radius" })).not.toBeInTheDocument();

    // Locating again clears the previous manual city filter so nearby results are not hidden.
    await user.click(screen.getByRole("button", { name: /use my location/i }));
    expect(await screen.findByText("Showing 4 of 4 nearby grounds within 50 km")).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Filter by city" })).toHaveValue("All");
    expect(screen.getByText("Near Ground")).toBeInTheDocument();
  });

  it("refreshes location and updates detected city and nearby results", async () => {
    const user = userEvent.setup();
    renderGrounds();
    await screen.findByText("Near Ground");
    await user.click(screen.getByRole("button", { name: /use my location/i }));
    await waitFor(() =>
      expect(screen.getByText("Detected city:").closest("p")).toHaveTextContent(
        "Detected city: Bengaluru · Indiranagar, Karnataka"
      )
    );

    vi.mocked(location.requestCurrentLocation).mockResolvedValue({
      latitude: 19.076,
      longitude: 72.8777,
    });
    vi.mocked(location.reverseGeocode).mockResolvedValue({
      city: "Mumbai",
      locality: "Bandra",
      region: "Maharashtra",
      country: "India",
    });

    await user.click(screen.getByRole("button", { name: /refresh location/i }));

    await waitFor(() =>
      expect(screen.getByText("Detected city:").closest("p")).toHaveTextContent(
        "Detected city: Mumbai · Bandra, Maharashtra"
      )
    );
    expect(await screen.findByText("Showing 1 of 1 nearby grounds within 50 km")).toBeInTheDocument();
    const card = screen.getByRole("link", { name: "Mumbai Ground — view details" }).closest("div.relative");
    expect(card).not.toBeNull();
    expect(within(card as HTMLElement).getByText("0.0 km away")).toBeInTheDocument();
    expect(location.requestCurrentLocation).toHaveBeenCalledTimes(2);
  });
});

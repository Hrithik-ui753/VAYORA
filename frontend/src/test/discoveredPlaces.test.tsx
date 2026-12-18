import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { GroundsPage } from "../pages/GroundsPage";
import * as api from "../api";
import * as location from "../services/locationDiscovery";
import type {
  DiscoveredPlace,
  Ground,
  NearbyPlacesResult,
} from "../types";
import {
  makeAirQuality,
  makeDiscoveredPlace,
  makeGround,
  makeNearbyPlaces,
  makePlaceEnvironment,
  makePracticeResult,
  makeScore,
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
  return {
    ...actual,
    requestCurrentLocation: vi.fn(),
    reverseGeocode: vi.fn(),
  };
});

const userCoords = { latitude: 12.9716, longitude: 77.5946 };

function registeredGrounds(): Ground[] {
  return [
    makeGround({
      ground_id: "reg-1",
      ground_name: "Registered One",
      city: "Bengaluru",
      latitude: 12.98,
      longitude: 77.5946,
    }),
    makeGround({
      ground_id: "reg-2",
      ground_name: "Registered Two",
      city: "Bengaluru",
      latitude: 13.0,
      longitude: 77.5946,
    }),
  ];
}

function defaultPlaces(): DiscoveredPlace[] {
  return [
    makeDiscoveredPlace({
      place_id: "p-near",
      name: "Pavilion Cricket Nets",
      latitude: 12.976,
      longitude: 77.5946,
      // Deliberately inconsistent with the coordinates to prove recomputation.
      distance_km: 12,
      classification: "likely_cricket",
      kind: "cricket_practice_nets",
    }),
    makeDiscoveredPlace({
      place_id: "p-far",
      name: "Riverside Academy",
      latitude: 13.02,
      longitude: 77.5946,
      distance_km: 0.1,
      classification: "confirmed_cricket",
      kind: "cricket_academy",
    }),
    makeDiscoveredPlace({
      place_id: "p-sports",
      name: "Town Sports Complex",
      latitude: 13.01,
      longitude: 77.5946,
      classification: "general_sports",
      kind: "sports_complex",
    }),
    makeDiscoveredPlace({
      place_id: "p-unknown",
      name: "Mystery Field",
      latitude: 13.03,
      longitude: 77.5946,
      classification: "unverified",
      kind: "other",
    }),
    makeDiscoveredPlace({
      place_id: "p-registered",
      name: "Registered Academy Ground",
      latitude: 12.98,
      longitude: 77.6,
      classification: "confirmed_cricket",
      kind: "cricket_academy",
      is_registered: true,
      matched_ground_id: "reg-1",
      registration_status: "registered_in_vayora",
    }),
  ];
}

function setupApi(
  places: DiscoveredPlace[] = defaultPlaces(),
  nearbyOverrides: Partial<NearbyPlacesResult> = {}
) {
  const grounds = registeredGrounds();
  vi.mocked(api.fetchGrounds).mockResolvedValue({
    data: { count: grounds.length, city: null, grounds },
    meta,
  });
  vi.mocked(api.fetchCompare).mockResolvedValue({
    data: {
      generated_at: "2026-01-01T00:00:00Z",
      forecast_only: true,
      grounds: grounds.map((ground, index) =>
        makeScore({ ground_id: ground.ground_id, ground_name: ground.ground_name, score: 60 + index })
      ),
      ranking: grounds.map((ground) => ground.ground_id),
      weights_configured: {},
      notes: [],
    },
    meta,
  });
  vi.mocked(api.fetchAirQuality).mockImplementation(async (groundId) => ({
    data: makeAirQuality({ ground: makeGround({ ground_id: groundId }) }),
    meta,
  }));
  vi.mocked(api.fetchPracticeWindows).mockImplementation(async (groundId) => ({
    data: makePracticeResult({ ground_id: groundId }),
    meta,
  }));
  vi.mocked(api.fetchNearbyPlaces).mockResolvedValue({
    data: makeNearbyPlaces({ places, count: places.length, ...nearbyOverrides }),
    meta,
  });
  vi.mocked(api.fetchPlaceEnvironment).mockResolvedValue({
    data: makePlaceEnvironment(),
    meta,
  });
  vi.mocked(api.reportDiscoveryIssue).mockResolvedValue({
    data: {
      accepted: true as const,
      report_type: "other" as const,
      note: "Thanks. The report was recorded for review.",
    },
    meta,
  });
}

function renderGrounds() {
  return render(
    <MemoryRouter>
      <GroundsPage />
    </MemoryRouter>
  );
}

function facilitiesSection() {
  return screen.getByRole("region", { name: "Nearby cricket facilities" });
}

function cardFor(name: string): HTMLElement {
  const heading = within(facilitiesSection()).getByText(name);
  const card = heading.closest("div.rounded-lg");
  if (!card) throw new Error(`No card found for ${name}`);
  return card as HTMLElement;
}

async function grantLocation(user: ReturnType<typeof userEvent.setup>) {
  await user.click(screen.getByRole("button", { name: /use my location/i }));
  await waitFor(() => expect(facilitiesSection()).toBeInTheDocument());
  // Mocked providers resolve immediately; wait for the loading state to settle.
  await waitFor(() =>
    expect(screen.queryByText("Searching OpenStreetMap Overpass...")).not.toBeInTheDocument()
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  setupApi();
  vi.mocked(location.requestCurrentLocation).mockResolvedValue(userCoords);
  vi.mocked(location.reverseGeocode).mockResolvedValue({
    city: "Bengaluru",
    locality: "Indiranagar",
    region: "Karnataka",
    country: "India",
  });
});

describe("Nearby cricket facilities (discovered places)", () => {
  it("fetches nearby places with the granted coordinates and refetches on radius change", async () => {
    const user = userEvent.setup();
    renderGrounds();
    await screen.findByText("Registered One");
    expect(api.fetchNearbyPlaces).not.toHaveBeenCalled();

    await grantLocation(user);

    expect(api.fetchNearbyPlaces).toHaveBeenCalledWith({
      latitude: userCoords.latitude,
      longitude: userCoords.longitude,
      radiusKm: 50,
    });
    expect(
      screen.getByText("Searching for cricket facilities within 50 km of your location.")
    ).toBeInTheDocument();

    const radius = screen.getByRole("combobox", { name: "Search radius" });
    const options = within(radius)
      .getAllByRole("option")
      .map((option) => option.getAttribute("value"));
    expect(options).toEqual(["5", "10", "25", "50"]);

    await user.selectOptions(radius, "10");
    await waitFor(() =>
      expect(api.fetchNearbyPlaces).toHaveBeenLastCalledWith({
        latitude: userCoords.latitude,
        longitude: userCoords.longitude,
        radiusKm: 10,
      })
    );
    await user.selectOptions(radius, "5");
    await waitFor(() =>
      expect(api.fetchNearbyPlaces).toHaveBeenLastCalledWith({
        latitude: userCoords.latitude,
        longitude: userCoords.longitude,
        radiusKm: 5,
      })
    );
    await user.selectOptions(radius, "25");
    await waitFor(() =>
      expect(api.fetchNearbyPlaces).toHaveBeenLastCalledWith({
        latitude: userCoords.latitude,
        longitude: userCoords.longitude,
        radiusKm: 25,
      })
    );
  });

  it("shows the multiple search terms implied by the provider response", async () => {
    const user = userEvent.setup();
    renderGrounds();
    await screen.findByText("Registered One");
    await grantLocation(user);

    const terms = within(facilitiesSection()).getByText(/Search terms used:/);
    expect(terms).toHaveTextContent("cricket ground");
    expect(terms).toHaveTextContent("cricket academy");
    expect(terms).toHaveTextContent("cricket practice nets");
  });

  it("filters facilities by type and by the existing name query", async () => {
    const user = userEvent.setup();
    renderGrounds();
    await screen.findByText("Registered One");
    await grantLocation(user);

    const typeFilter = within(facilitiesSection()).getByRole("combobox", {
      name: "Filter facilities by type",
    });
    await user.selectOptions(typeFilter, "nets");
    expect(within(facilitiesSection()).getByText("Pavilion Cricket Nets")).toBeInTheDocument();
    expect(within(facilitiesSection()).queryByText("Riverside Academy")).not.toBeInTheDocument();

    await user.selectOptions(typeFilter, "academies");
    expect(within(facilitiesSection()).getByText("Riverside Academy")).toBeInTheDocument();
    expect(within(facilitiesSection()).queryByText("Pavilion Cricket Nets")).not.toBeInTheDocument();

    await user.selectOptions(typeFilter, "general");
    expect(within(facilitiesSection()).getByText("Town Sports Complex")).toBeInTheDocument();
    expect(within(facilitiesSection()).queryByText("Riverside Academy")).not.toBeInTheDocument();

    await user.selectOptions(typeFilter, "unverified");
    expect(within(facilitiesSection()).getByText("Mystery Field")).toBeInTheDocument();

    await user.selectOptions(typeFilter, "all");
    await user.type(screen.getByRole("textbox", { name: "Search grounds" }), "Mystery");
    expect(within(facilitiesSection()).getByText("Mystery Field")).toBeInTheDocument();
    expect(within(facilitiesSection()).queryByText("Pavilion Cricket Nets")).not.toBeInTheDocument();
  });

  it("sorts facilities by haversine distance from actual coordinates, not the provider distance", async () => {
    const user = userEvent.setup();
    renderGrounds();
    await screen.findByText("Registered One");
    await grantLocation(user);

    const names = within(facilitiesSection())
      .getAllByRole("heading", { level: 3 })
      .map((heading) => heading.textContent);
    expect(names).toEqual([
      "Pavilion Cricket Nets",
      "Registered Academy Ground",
      "Town Sports Complex",
      "Riverside Academy",
      "Mystery Field",
    ]);
    expect(within(facilitiesSection()).getByText(/0\.5 km away/)).toBeInTheDocument();
  });

  it("shows an explicit search error without claiming zero grounds", async () => {
    vi.mocked(api.fetchNearbyPlaces).mockRejectedValue(new Error("Place provider timed out"));
    const user = userEvent.setup();
    renderGrounds();
    await screen.findByText("Registered One");
    await grantLocation(user);

    const section = facilitiesSection();
    expect(within(section).getByText("Nearby facility search unavailable")).toBeInTheDocument();
    expect(within(section).getByText(/Place provider timed out/)).toBeInTheDocument();
    expect(
      within(section).getByText(/does not mean there are no cricket grounds in the area/i)
    ).toBeInTheDocument();
    expect(within(section).queryByText("Pavilion Cricket Nets")).not.toBeInTheDocument();
  });

  it("shows an explicit provider-unavailable state with the reason", async () => {
    setupApi([], {
      provider: {
        name: "overpass",
        status: "unavailable",
        reason: "Provider request failed",
        attribution: "© OpenStreetMap contributors",
        warnings: [],
      },
    });
    const user = userEvent.setup();
    renderGrounds();
    await screen.findByText("Registered One");
    await grantLocation(user);

    const section = facilitiesSection();
    expect(within(section).getByText("Nearby provider unavailable")).toBeInTheDocument();
    expect(within(section).getAllByText(/Provider request failed/).length).toBeGreaterThan(0);
    expect(
      within(section).getByText(/not evidence that there are no cricket grounds/i)
    ).toBeInTheDocument();
  });

  it("shows an explicit not-configured state without claiming zero grounds", async () => {
    setupApi([], {
      provider: {
        name: "none",
        status: "not_configured",
        reason: "No nearby place provider is configured.",
        attribution: "No provider attribution available",
        warnings: [],
      },
    });
    const user = userEvent.setup();
    renderGrounds();
    await screen.findByText("Registered One");
    await grantLocation(user);

    const section = facilitiesSection();
    expect(within(section).getByText("Nearby provider not configured")).toBeInTheDocument();
    expect(
      within(section).getAllByText(/No nearby place provider is configured/).length
    ).toBeGreaterThan(0);
  });

  it("reports partial results as incomplete coverage while still showing places", async () => {
    setupApi(defaultPlaces().slice(0, 2), {
      provider: {
        name: "overpass",
        status: "partial",
        reason: "One source did not respond",
        attribution: "© OpenStreetMap contributors",
        warnings: ["Partial coverage"],
      },
      coverage_note: "Coverage may be incomplete for this area.",
    });
    const user = userEvent.setup();
    renderGrounds();
    await screen.findByText("Registered One");
    await grantLocation(user);

    const section = facilitiesSection();
    expect(within(section).getByText("Incomplete search coverage")).toBeInTheDocument();
    expect(
      within(section).getAllByText(/Coverage may be incomplete for this area/).length
    ).toBeGreaterThan(0);
    expect(within(section).getByText(/Warnings: Partial coverage/)).toBeInTheDocument();
    expect(within(section).getByText("Pavilion Cricket Nets")).toBeInTheDocument();
  });

  it("distinguishes a provider no-results response from an absence of cricket grounds", async () => {
    setupApi([], { provider: { ...makeNearbyPlaces().provider, status: "no_results" } });
    const user = userEvent.setup();
    renderGrounds();
    await screen.findByText("Registered One");
    await grantLocation(user);

    const section = facilitiesSection();
    expect(within(section).getByText("No mapped cricket grounds found")).toBeInTheDocument();
    expect(
      within(section).getByText(
        "No mapped cricket grounds found within 50 km. OpenStreetMap coverage may be incomplete."
      )
    ).toBeInTheDocument();
    expect(within(section).queryByText("Pavilion Cricket Nets")).not.toBeInTheDocument();
  });

  it("distinguishes returned places with no verified cricket facilities", async () => {
    setupApi([
      makeDiscoveredPlace({ place_id: "p-a", name: "Town Ground", classification: "general_sports", kind: "sports_complex" }),
      makeDiscoveredPlace({ place_id: "p-b", name: "Unknown Field", classification: "unverified", kind: "other" }),
    ]);
    const user = userEvent.setup();
    renderGrounds();
    await screen.findByText("Registered One");
    await grantLocation(user);

    const section = facilitiesSection();
    expect(within(section).getByText("No verified cricket facilities among returned places")).toBeInTheDocument();
    expect(
      within(section).getByText(/does not mean there are no cricket grounds in the area/i)
    ).toBeInTheDocument();
  });

  it("renders classification badges and facility kinds", async () => {
    const user = userEvent.setup();
    renderGrounds();
    await screen.findByText("Registered One");
    await grantLocation(user);

    const section = facilitiesSection();
    expect(within(section).getAllByText("Confirmed cricket", { selector: "span" }).length).toBeGreaterThan(0);
    expect(within(section).getByText("Likely cricket", { selector: "span" })).toBeInTheDocument();
    expect(within(section).getByText("General sports", { selector: "span" })).toBeInTheDocument();
    expect(within(section).getByText("Unverified", { selector: "span" })).toBeInTheDocument();
    expect(within(section).getByText("Cricket practice nets")).toBeInTheDocument();
    expect(within(section).getByText("Sports complex")).toBeInTheDocument();
  });

  it("separates discovered externally places from registered in VAYORA places", async () => {
    const user = userEvent.setup();
    renderGrounds();
    await screen.findByText("Registered One");
    await grantLocation(user);

    const discovered = cardFor("Pavilion Cricket Nets");
    expect(within(discovered).getByText(/Discovered externally/)).toBeInTheDocument();
    expect(
      within(discovered).queryByRole("link", { name: /view registered ground details/i })
    ).not.toBeInTheDocument();

    const matched = cardFor("Registered Academy Ground");
    expect(within(matched).getByText(/Registered in VAYORA/)).toBeInTheDocument();
    expect(
      within(matched).getByRole("link", { name: /view registered ground details/i })
    ).toHaveAttribute("href", "/grounds/reg-1");

    expect(document.querySelectorAll('a[href^="/grounds/p-"]')).toHaveLength(0);
  });

  it("checks environmental data on request and separates observed AQI from modelled forecast", async () => {
    const user = userEvent.setup();
    renderGrounds();
    await screen.findByText("Registered One");
    await grantLocation(user);

    expect(api.fetchPlaceEnvironment).not.toHaveBeenCalled();
    const card = cardFor("Pavilion Cricket Nets");
    await user.click(
      within(card).getByRole("button", {
        name: "Check environmental data for Pavilion Cricket Nets",
      })
    );

    expect(api.fetchPlaceEnvironment).toHaveBeenCalledWith({
      latitude: 12.976,
      longitude: 77.5946,
      name: "Pavilion Cricket Nets",
    });
    expect(within(card).getByText(/AQI from station record: 142/)).toBeInTheDocument();
    expect(within(card).getByText(/Station: Central Monitoring Station · 2\.5 km away/)).toBeInTheDocument();
    expect(within(card).getByText(/24 slots · Open-Meteo · mock data/)).toBeInTheDocument();
    expect(within(card).getByText(/Provenance: Open-Meteo \(mock data\)/)).toBeInTheDocument();
    expect(within(card).getByText(/Observed station reading \(not modelled\)/)).toBeInTheDocument();
    expect(within(card).getByText(/Modelled forecast \(not an observation\)/)).toBeInTheDocument();
  });

  it("shows missing environmental data and explicit unavailable reasons", async () => {
    vi.mocked(api.fetchPlaceEnvironment).mockResolvedValue({
      data: makePlaceEnvironment({
        status: "unavailable",
        reason: "No monitoring station near this location.",
        station: null,
        observed: null,
        forecast: null,
        note: "No environmental data is available for this place.",
      }),
      meta,
    });
    const user = userEvent.setup();
    renderGrounds();
    await screen.findByText("Registered One");
    await grantLocation(user);

    expect(
      within(facilitiesSection()).getAllByText(/Environmental intelligence not yet available for this ground/)
        .length
    ).toBeGreaterThan(0);
    const card = cardFor("Pavilion Cricket Nets");
    await user.click(
      within(card).getByRole("button", { name: "Check environmental data for Pavilion Cricket Nets" })
    );
    expect(within(card).getByText("Status: unavailable")).toBeInTheDocument();
    expect(
      within(card).getByText("Environmental intelligence not yet available for this ground.")
    ).toBeInTheDocument();
    expect(within(card).getByText(/Reason: No monitoring station near this location/)).toBeInTheDocument();
    expect(within(card).queryByText(/AQI from station record/)).not.toBeInTheDocument();
  });

  it("shows an environment request error truthfully", async () => {
    vi.mocked(api.fetchPlaceEnvironment).mockRejectedValue(new Error("Environment service unavailable"));
    const user = userEvent.setup();
    renderGrounds();
    await screen.findByText("Registered One");
    await grantLocation(user);

    const card = cardFor("Pavilion Cricket Nets");
    await user.click(
      within(card).getByRole("button", { name: "Check environmental data for Pavilion Cricket Nets" })
    );
    expect(await within(card).findByText("Environmental data unavailable")).toBeInTheDocument();
    expect(await within(card).findByText(/Environment service unavailable/)).toBeInTheDocument();
  });

  it("submits an issue report with provider, place, type and details and acknowledges it", async () => {
    const user = userEvent.setup();
    renderGrounds();
    await screen.findByText("Registered One");
    await grantLocation(user);

    const card = cardFor("Pavilion Cricket Nets");
    await user.click(within(card).getByRole("button", { name: "Report issue for Pavilion Cricket Nets" }));
    await user.selectOptions(
      within(card).getByRole("combobox", { name: "Report type for Pavilion Cricket Nets" }),
      "missing_ground"
    );
    await user.type(
      within(card).getByRole("textbox", { name: "Report details for Pavilion Cricket Nets" }),
      "This is a cricket ground, not practice nets."
    );
    await user.click(
      within(card).getByRole("button", { name: "Submit report for Pavilion Cricket Nets" })
    );

    await waitFor(() =>
      expect(api.reportDiscoveryIssue).toHaveBeenCalledWith({
        provider: "overpass",
        place_id: "p-near",
        report_type: "missing_ground",
        details: "This is a cricket ground, not practice nets.",
      })
    );
    expect(
      within(card).getByText(/Report received\. Thanks\. The report was recorded for review\./)
    ).toBeInTheDocument();
  });

  it("shows provider attribution and source links for discovered places", async () => {
    const user = userEvent.setup();
    renderGrounds();
    await screen.findByText("Registered One");
    await grantLocation(user);

    const section = facilitiesSection();
    expect(within(section).getAllByText(/Attribution: © OpenStreetMap contributors/).length).toBeGreaterThan(0);
    const copyright = within(section).getByRole("link", { name: "© OpenStreetMap contributors" });
    expect(copyright).toHaveAttribute("href", "https://www.openstreetmap.org/copyright");
    expect(copyright).toHaveAttribute("target", "_blank");
    const sources = within(section).getAllByRole("link", { name: /^Source:/ });
    expect(sources.length).toBeGreaterThan(0);
    expect(sources[0]).toHaveAttribute("href", "https://www.openstreetmap.org/node/1");
    expect(sources[0]).toHaveAttribute("target", "_blank");
    const viewDetails = within(section).getAllByRole("link", { name: /View details for/ });
    expect(viewDetails.length).toBeGreaterThan(0);
    expect(viewDetails[0]).toHaveAttribute("href", "https://www.openstreetmap.org/node/1");
  });

  it("never sends discovered place ids to registered-ground enrichment", async () => {
    const user = userEvent.setup();
    renderGrounds();
    await screen.findByText("Registered One");
    await grantLocation(user);
    await waitFor(() => expect(api.fetchPracticeWindows).toHaveBeenCalled());

    const compareIds = vi.mocked(api.fetchCompare).mock.calls.flat(2);
    const airQualityIds = vi.mocked(api.fetchAirQuality).mock.calls.map(([id]) => id);
    const practiceIds = vi.mocked(api.fetchPracticeWindows).mock.calls.map(([id]) => id);
    const discoveredIds = defaultPlaces().map((place) => place.place_id);

    for (const id of discoveredIds) {
      expect(compareIds).not.toContain(id);
      expect(airQualityIds).not.toContain(id);
      expect(practiceIds).not.toContain(id);
    }
    expect(compareIds).toContain("reg-1");
    expect(airQualityIds).toContain("reg-1");
    expect(practiceIds).toContain("reg-1");
    expect(api.fetchPlaceEnvironment).not.toHaveBeenCalled();
  });

  it("clears discovered places when location is cleared or a manual city is chosen", async () => {
    const user = userEvent.setup();
    renderGrounds();
    await screen.findByText("Registered One");
    await grantLocation(user);
    expect(within(facilitiesSection()).getByText("Pavilion Cricket Nets")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /clear location/i }));
    expect(screen.queryByRole("region", { name: "Nearby cricket facilities" })).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /use my location/i }));
    await waitFor(() =>
      expect(within(facilitiesSection()).getByText("Pavilion Cricket Nets")).toBeInTheDocument()
    );

    await user.selectOptions(
      screen.getByRole("combobox", { name: "Manual city search" }),
      "Bengaluru"
    );
    expect(screen.queryByRole("region", { name: "Nearby cricket facilities" })).not.toBeInTheDocument();
  });

  it("offers external discovery even when no grounds are registered in VAYORA", async () => {
    vi.mocked(api.fetchGrounds).mockResolvedValue({
      data: { count: 0, city: null, grounds: [] },
      meta,
    });
    const user = userEvent.setup();
    renderGrounds();
    await screen.findByText("No grounds registered yet");
    await grantLocation(user);
    expect(within(facilitiesSection()).getByText("Pavilion Cricket Nets")).toBeInTheDocument();
    expect(api.fetchNearbyPlaces).toHaveBeenCalledWith({
      latitude: userCoords.latitude,
      longitude: userCoords.longitude,
      radiusKm: 50,
    });
  });

  it("ignores a stale nearby response after a rapid radius change", async () => {
    const user = userEvent.setup();
    let resolveFirst:
      | ((value: { data: NearbyPlacesResult; meta: typeof meta }) => void)
      | undefined;
    vi.mocked(api.fetchNearbyPlaces)
      .mockImplementationOnce(
        () =>
          new Promise((resolve) => {
            resolveFirst = resolve;
          })
      )
      .mockResolvedValueOnce({
        data: makeNearbyPlaces({
          places: [makeDiscoveredPlace({ place_id: "p-latest", name: "Latest Result" })],
        }),
        meta,
      });

    renderGrounds();
    await screen.findByText("Registered One");
    await user.click(screen.getByRole("button", { name: /use my location/i }));
    await waitFor(() => expect(facilitiesSection()).toBeInTheDocument());

    await user.selectOptions(screen.getByRole("combobox", { name: "Search radius" }), "25");
    expect(await within(facilitiesSection()).findByText("Latest Result")).toBeInTheDocument();

    resolveFirst?.({
      data: makeNearbyPlaces({
        places: [makeDiscoveredPlace({ place_id: "p-stale", name: "Stale Result" })],
      }),
      meta,
    });
    await waitFor(() =>
      expect(within(facilitiesSection()).queryByText("Stale Result")).not.toBeInTheDocument()
    );
  });
});

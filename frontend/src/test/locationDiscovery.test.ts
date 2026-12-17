import { afterEach, describe, expect, it, vi } from "vitest";
import {
  LocationDiscoveryError,
  requestCurrentLocation,
  ReverseGeocodeError,
  reverseGeocode,
} from "../services/locationDiscovery";

const originalGeolocation = Object.getOwnPropertyDescriptor(navigator, "geolocation");
const originalIsSecureContext = Object.getOwnPropertyDescriptor(window, "isSecureContext");

function setGeolocation(value: unknown) {
  Object.defineProperty(navigator, "geolocation", {
    configurable: true,
    value,
  });
}

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  if (originalGeolocation) {
    Object.defineProperty(navigator, "geolocation", originalGeolocation);
  } else {
    Reflect.deleteProperty(navigator, "geolocation");
  }
  if (originalIsSecureContext) {
    Object.defineProperty(window, "isSecureContext", originalIsSecureContext);
  } else {
    Reflect.deleteProperty(window, "isSecureContext");
  }
});

describe("requestCurrentLocation", () => {
  it("resolves granted coordinates with a single non-watching request", async () => {
    const getCurrentPosition = vi.fn((success: PositionCallback) => {
      success({
        coords: { latitude: 12.9716, longitude: 77.5946 },
      } as GeolocationPosition);
    });
    const watchPosition = vi.fn();
    setGeolocation({ getCurrentPosition, watchPosition });

    await expect(requestCurrentLocation({ timeoutMs: 1234 })).resolves.toEqual({
      latitude: 12.9716,
      longitude: 77.5946,
    });
    expect(watchPosition).not.toHaveBeenCalled();
    expect(getCurrentPosition).toHaveBeenCalledWith(
      expect.any(Function),
      expect.any(Function),
      { enableHighAccuracy: false, timeout: 1234, maximumAge: 0 }
    );
  });

  it("maps permission denied", async () => {
    setGeolocation({
      getCurrentPosition: vi.fn((_success: PositionCallback, error: PositionErrorCallback) => {
        error({ code: 1 } as GeolocationPositionError);
      }),
    });
    await expect(requestCurrentLocation()).rejects.toMatchObject({
      name: "LocationDiscoveryError",
      code: "denied",
      message: expect.stringMatching(/permission was denied/i),
    });
    await expect(requestCurrentLocation()).rejects.toBeInstanceOf(LocationDiscoveryError);
  });

  it("maps timeout", async () => {
    setGeolocation({
      getCurrentPosition: vi.fn((_success: PositionCallback, error: PositionErrorCallback) => {
        error({ code: 3 } as GeolocationPositionError);
      }),
    });
    await expect(requestCurrentLocation()).rejects.toMatchObject({
      code: "timeout",
      message: expect.stringMatching(/timed out/i),
    });
  });

  it("maps position unavailable", async () => {
    setGeolocation({
      getCurrentPosition: vi.fn((_success: PositionCallback, error: PositionErrorCallback) => {
        error({ code: 2 } as GeolocationPositionError);
      }),
    });
    await expect(requestCurrentLocation()).rejects.toMatchObject({
      code: "unavailable",
      message: expect.stringMatching(/unavailable/i),
    });
  });

  it("reports unsupported browsers without invoking geolocation", async () => {
    setGeolocation(undefined);
    await expect(requestCurrentLocation()).rejects.toMatchObject({
      code: "unsupported",
      message: expect.stringMatching(/not supported/i),
    });
  });

  it("rejects insecure contexts without requesting permission", async () => {
    const getCurrentPosition = vi.fn();
    setGeolocation({ getCurrentPosition });
    Object.defineProperty(window, "isSecureContext", {
      configurable: true,
      value: false,
    });

    await expect(requestCurrentLocation()).rejects.toMatchObject({
      code: "insecure",
      message: expect.stringMatching(/HTTPS/i),
    });
    expect(getCurrentPosition).not.toHaveBeenCalled();
  });

  it("rejects invalid coordinates returned by the device", async () => {
    setGeolocation({
      getCurrentPosition: vi.fn((success: PositionCallback) => {
        success({ coords: { latitude: 120, longitude: 77.5946 } } as GeolocationPosition);
      }),
    });
    await expect(requestCurrentLocation()).rejects.toMatchObject({
      code: "invalid",
      message: expect.stringMatching(/invalid coordinates/i),
    });
  });
});

describe("reverseGeocode", () => {
  it("resolves city/locality using rounded coordinates without raw precision", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: vi.fn().mockResolvedValue({
        city: "Bengaluru",
        locality: "Indiranagar",
        principalSubdivision: "Karnataka",
        countryName: "India",
      }),
    });
    vi.stubGlobal("fetch", fetchMock);

    const result = await reverseGeocode({ latitude: 12.971649, longitude: 77.594612 });

    expect(result).toEqual({
      city: "Bengaluru",
      locality: "Indiranagar",
      region: "Karnataka",
      country: "India",
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toContain("latitude=12.972");
    expect(url).toContain("longitude=77.595");
    expect(url).not.toContain("12.971649");
    expect(url).not.toContain("77.594612");
    expect(init).toMatchObject({
      method: "GET",
      headers: { Accept: "application/json" },
      referrerPolicy: "no-referrer",
    });
  });

  it("uses locality as the resolved place when the provider omits city", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: vi.fn().mockResolvedValue({
          city: "",
          locality: "Whitefield",
          principalSubdivision: "Karnataka",
        }),
      })
    );

    await expect(reverseGeocode({ latitude: 12.97, longitude: 77.75 })).resolves.toMatchObject({
      city: "Whitefield",
      locality: null,
      region: "Karnataka",
    });
  });

  it("throws on HTTP failure instead of assuming a city", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false, status: 503 }));
    await expect(reverseGeocode({ latitude: 12.9716, longitude: 77.5946 })).rejects.toBeInstanceOf(
      ReverseGeocodeError
    );
    await expect(reverseGeocode({ latitude: 12.9716, longitude: 77.5946 })).rejects.toThrow(
      /unavailable/i
    );
  });

  it("throws on network failure instead of assuming a city", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("network down")));
    await expect(reverseGeocode({ latitude: 12.9716, longitude: 77.5946 })).rejects.toMatchObject({
      name: "ReverseGeocodeError",
      message: expect.stringMatching(/unavailable/i),
    });
  });

  it("throws when the provider returns neither city nor locality", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: vi.fn().mockResolvedValue({ city: "  ", locality: null }),
      })
    );
    await expect(reverseGeocode({ latitude: 12.9716, longitude: 77.5946 })).rejects.toThrow(
      /did not return a city or locality/i
    );
  });

  it("rejects invalid coordinates before making a network request", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    await expect(
      reverseGeocode({ latitude: Number.NaN, longitude: 77.5946 })
    ).rejects.toMatchObject({
      name: "ReverseGeocodeError",
      message: expect.stringMatching(/invalid coordinates/i),
    });
    expect(fetchMock).not.toHaveBeenCalled();
  });
});

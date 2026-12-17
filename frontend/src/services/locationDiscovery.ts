import {
  isValidCoordinates,
  requireValidCoordinates,
  roundCoordinateForGeocoding,
  type Coordinates,
} from "../utils/geo";

export type LocationErrorCode =
  | "unsupported"
  | "insecure"
  | "denied"
  | "timeout"
  | "unavailable"
  | "invalid";

export class LocationDiscoveryError extends Error {
  readonly code: LocationErrorCode;

  constructor(code: LocationErrorCode, message: string) {
    super(message);
    this.name = "LocationDiscoveryError";
    this.code = code;
  }
}

export class ReverseGeocodeError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "ReverseGeocodeError";
  }
}

export interface ResolvedPlace {
  city: string;
  locality: string | null;
  region: string | null;
  country: string | null;
}

const DEFAULT_GEOLOCATION_TIMEOUT_MS = 10_000;
const DEFAULT_GEOCODING_TIMEOUT_MS = 8_000;
const REVERSE_GEOCODE_ENDPOINT = "https://api.bigdatacloud.net/data/reverse-geocode-client";

function geolocationErrorMessage(code: LocationErrorCode): string {
  switch (code) {
    case "denied":
      return "Location permission was denied. Allow location access in your browser or search by city instead.";
    case "timeout":
      return "Location request timed out. Try again with Refresh location or search by city instead.";
    case "unavailable":
      return "Current location is unavailable. Check device location settings or search by city instead.";
    case "unsupported":
      return "Location is not supported in this browser. Search by city instead.";
    case "insecure":
      return "Location requires an HTTPS connection. Search by city instead.";
    case "invalid":
      return "The device returned invalid coordinates. Try again or search by city instead.";
  }
}

/**
 * Request a single permission-based location fix. This wrapper never watches
 * position, polls, or logs coordinates.
 */
export function requestCurrentLocation(
  options: { timeoutMs?: number } = {}
): Promise<Coordinates> {
  if (typeof navigator === "undefined" || !navigator.geolocation) {
    return Promise.reject(
      new LocationDiscoveryError("unsupported", geolocationErrorMessage("unsupported"))
    );
  }
  if (typeof window !== "undefined" && window.isSecureContext === false) {
    return Promise.reject(new LocationDiscoveryError("insecure", geolocationErrorMessage("insecure")));
  }

  return new Promise<Coordinates>((resolve, reject) => {
    try {
      navigator.geolocation.getCurrentPosition(
        (position) => {
          const { latitude, longitude } = position.coords;
          if (!isValidCoordinates(latitude, longitude)) {
            reject(new LocationDiscoveryError("invalid", geolocationErrorMessage("invalid")));
            return;
          }
          resolve({ latitude, longitude });
        },
        (error) => {
          const code: LocationErrorCode =
            error.code === 1
              ? "denied"
              : error.code === 3
                ? "timeout"
                : "unavailable";
          reject(new LocationDiscoveryError(code, geolocationErrorMessage(code)));
        },
        {
          enableHighAccuracy: false,
          timeout: options.timeoutMs ?? DEFAULT_GEOLOCATION_TIMEOUT_MS,
          maximumAge: 0,
        }
      );
    } catch {
      reject(new LocationDiscoveryError("unavailable", geolocationErrorMessage("unavailable")));
    }
  });
}

function cleanText(value: unknown): string | null {
  if (typeof value !== "string") return null;
  const cleaned = value.trim();
  return cleaned ? cleaned : null;
}

/**
 * Resolve coarse coordinates into a city/locality using a client-side HTTPS
 * reverse-geocoding provider (BigDataCloud, no API key). Raw coordinates are
 * rounded to ~110 m before transmission. If the provider does not return a
 * city/locality, this throws instead of assuming a city.
 */
export async function reverseGeocode(
  coordinates: Coordinates,
  options: { timeoutMs?: number } = {}
): Promise<ResolvedPlace> {
  try {
    requireValidCoordinates(coordinates);
  } catch {
    throw new ReverseGeocodeError("Invalid coordinates for city detection.");
  }

  const roundedLatitude = roundCoordinateForGeocoding(coordinates.latitude);
  const roundedLongitude = roundCoordinateForGeocoding(coordinates.longitude);
  const url = new URL(REVERSE_GEOCODE_ENDPOINT);
  url.searchParams.set("latitude", String(roundedLatitude));
  url.searchParams.set("longitude", String(roundedLongitude));
  url.searchParams.set("localityLanguage", "en");

  const controller = new AbortController();
  const timeout = setTimeout(
    () => controller.abort(),
    options.timeoutMs ?? DEFAULT_GEOCODING_TIMEOUT_MS
  );

  try {
    const response = await fetch(url.toString(), {
      method: "GET",
      headers: { Accept: "application/json" },
      signal: controller.signal,
      referrerPolicy: "no-referrer",
    });
    if (!response.ok) {
      throw new ReverseGeocodeError("City detection is unavailable right now.");
    }
    const payload = (await response.json()) as Record<string, unknown>;
    const city = cleanText(payload.city) ?? cleanText(payload.locality);
    if (!city) {
      throw new ReverseGeocodeError("The location provider did not return a city or locality.");
    }
    const locality = cleanText(payload.locality);
    return {
      city,
      locality: locality && locality.toLowerCase() !== city.toLowerCase() ? locality : null,
      region: cleanText(payload.principalSubdivision),
      country: cleanText(payload.countryName),
    };
  } catch (error) {
    if (error instanceof ReverseGeocodeError) throw error;
    if (error instanceof DOMException && error.name === "AbortError") {
      throw new ReverseGeocodeError("City detection timed out.");
    }
    throw new ReverseGeocodeError("City detection is unavailable right now.");
  } finally {
    clearTimeout(timeout);
  }
}

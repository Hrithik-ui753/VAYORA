export interface Coordinates {
  latitude: number;
  longitude: number;
}

export const SEARCH_RADII_KM = [5, 10, 25, 50] as const;
export type SearchRadiusKm = (typeof SEARCH_RADII_KM)[number];

const EARTH_RADIUS_KM = 6371.0088;
const GEOCODING_DECIMALS = 3;

export function isValidCoordinates(latitude: unknown, longitude: unknown): boolean {
  return (
    typeof latitude === "number" &&
    typeof longitude === "number" &&
    Number.isFinite(latitude) &&
    Number.isFinite(longitude) &&
    latitude >= -90 &&
    latitude <= 90 &&
    longitude >= -180 &&
    longitude <= 180
  );
}

export function requireValidCoordinates(coordinates: Coordinates): Coordinates {
  if (!isValidCoordinates(coordinates.latitude, coordinates.longitude)) {
    throw new RangeError("Coordinates must be finite values within latitude [-90, 90] and longitude [-180, 180].");
  }
  return coordinates;
}

function toRadians(degrees: number): number {
  return (degrees * Math.PI) / 180;
}

export function haversineKm(from: Coordinates, to: Coordinates): number {
  requireValidCoordinates(from);
  requireValidCoordinates(to);
  const latDelta = toRadians(to.latitude - from.latitude);
  const lonDelta = toRadians(to.longitude - from.longitude);
  const fromLat = toRadians(from.latitude);
  const toLat = toRadians(to.latitude);
  const a =
    Math.sin(latDelta / 2) ** 2 +
    Math.cos(fromLat) * Math.cos(toLat) * Math.sin(lonDelta / 2) ** 2;
  const clamped = Math.min(1, Math.max(0, a));
  return 2 * EARTH_RADIUS_KM * Math.asin(Math.sqrt(clamped));
}

// City/locality reverse geocoding needs only coarse precision. Reduce raw
// device coordinates before sending them to a third-party provider.
export function roundCoordinateForGeocoding(value: number): number {
  const factor = 10 ** GEOCODING_DECIMALS;
  return Math.round(value * factor) / factor;
}

export function formatDistanceKm(distanceKm: number | null | undefined): string {
  if (typeof distanceKm !== "number" || !Number.isFinite(distanceKm) || distanceKm < 0) {
    return "Distance unavailable";
  }
  return `${distanceKm.toFixed(1)} km`;
}

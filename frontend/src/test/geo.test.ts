import { describe, expect, it } from "vitest";
import {
  formatDistanceKm,
  haversineKm,
  isValidCoordinates,
  roundCoordinateForGeocoding,
  SEARCH_RADII_KM,
} from "../utils/geo";

describe("geo utilities", () => {
  it("validates finite in-range coordinates and rejects invalid values", () => {
    expect(isValidCoordinates(12.9716, 77.5946)).toBe(true);
    expect(isValidCoordinates(-90, -180)).toBe(true);
    expect(isValidCoordinates(90, 180)).toBe(true);
    expect(isValidCoordinates(Number.NaN, 77.5946)).toBe(false);
    expect(isValidCoordinates(12.9716, Number.POSITIVE_INFINITY)).toBe(false);
    expect(isValidCoordinates(90.0001, 77.5946)).toBe(false);
    expect(isValidCoordinates(-90.0001, 77.5946)).toBe(false);
    expect(isValidCoordinates(12.9716, 180.0001)).toBe(false);
    expect(isValidCoordinates("12.9716", "77.5946")).toBe(false);
  });

  it("calculates Haversine distance in kilometres", () => {
    expect(haversineKm({ latitude: 12.9716, longitude: 77.5946 }, { latitude: 12.9716, longitude: 77.5946 })).toBe(0);
    const oneDegreeEquator = haversineKm(
      { latitude: 0, longitude: 0 },
      { latitude: 0, longitude: 1 }
    );
    expect(oneDegreeEquator).toBeCloseTo(111.195, 2);
    const bengaluruToChennai = haversineKm(
      { latitude: 12.9716, longitude: 77.5946 },
      { latitude: 13.0827, longitude: 80.2707 }
    );
    expect(bengaluruToChennai).toBeGreaterThan(285);
    expect(bengaluruToChennai).toBeLessThan(295);
  });

  it("rejects invalid coordinates in Haversine calculation", () => {
    expect(() =>
      haversineKm({ latitude: Number.NaN, longitude: 77.5946 }, { latitude: 12.9716, longitude: 77.5946 })
    ).toThrow(RangeError);
    expect(() =>
      haversineKm({ latitude: 12.9716, longitude: 77.5946 }, { latitude: 91, longitude: 77.5946 })
    ).toThrow(RangeError);
  });

  it("rounds raw coordinates before third-party reverse geocoding", () => {
    expect(roundCoordinateForGeocoding(12.971649)).toBe(12.972);
    expect(roundCoordinateForGeocoding(77.594612)).toBe(77.595);
  });

  it("formats valid distances and keeps invalid distances explicit", () => {
    expect(formatDistanceKm(0)).toBe("0.0 km");
    expect(formatDistanceKm(3.24)).toBe("3.2 km");
    expect(formatDistanceKm(Number.NaN)).toBe("Distance unavailable");
    expect(formatDistanceKm(-1)).toBe("Distance unavailable");
    expect(SEARCH_RADII_KM).toEqual([5, 10, 25, 50]);
  });
});

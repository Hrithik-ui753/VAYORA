/* oxlint-disable */
import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowUpDown,
  Filter,
  LocateFixed,
  MapPin,
  RefreshCw,
  Search,
  X,
} from "lucide-react";
import { Card } from "../components/ui/Card";
import { Input, Textarea } from "../components/ui/Input";
import { Select } from "../components/ui/Select";
import { Button } from "../components/ui/Button";
import { EmptyState } from "../components/ui/EmptyState";
import { Badge } from "../components/ui/Badge";
import { Alert } from "../components/ui/Alert";
import { LoadingState } from "../components/ui/LoadingState";
import {
  fetchGrounds,
  fetchCompare,
  fetchAirQuality,
  fetchPracticeWindows,
  fetchNearbyPlaces,
  fetchGeocodeSearch,
  fetchPlaceEnvironment,
  reportDiscoveryIssue,
  type GeocodeResult,
} from "../api";
import { useAsync } from "../hooks/useAsync";
import { formatNumber, confidenceTone, formatDate, formatWindow } from "../utils/format";
import {
  formatDistanceKm,
  haversineKm,
  isValidCoordinates,
  SEARCH_RADII_KM,
  type Coordinates,
  type SearchRadiusKm,
} from "../utils/geo";
import { requestCurrentLocation, reverseGeocode } from "../services/locationDiscovery";
import type {
  AirQualityResponse,
  DiscoveredPlace,
  DiscoveryReportType,
  Ground,
  GroundScore,
  NearbyPlacesResult,
  PlaceClassification,
  PlaceEnvironmentResult,
  PlaceKind,
  PlaceProviderStatus,
  PracticeWindowsResult,
} from "../types";

interface EnrichedGround {
  ground: Ground;
  score: GroundScore | null;
  airQuality: AirQualityResponse | null;
}

interface GroundWithDistance extends EnrichedGround {
  distanceKm: number | null;
}

interface PracticeState {
  loading: boolean;
  data: PracticeWindowsResult | null;
  error: string | null;
}

type LocationStatus = "idle" | "requesting" | "ready" | "error";
type CityDetectionState = "idle" | "loading" | "ready" | "error";

function errorMessage(err: unknown, fallback: string): string {
  return err instanceof Error ? err.message : fallback;
}

type FacilityTypeFilter = "all" | "cricket" | "academies" | "nets" | "general" | "unverified";
type BadgeTone = "neutral" | "success" | "warn" | "danger" | "info";

interface NearbyPlacesState {
  loading: boolean;
  data: NearbyPlacesResult | null;
  error: string | null;
}

interface PlaceEnvironmentState {
  loading: boolean;
  data: PlaceEnvironmentResult | null;
  error: string | null;
}

interface PlaceReportState {
  open: boolean;
  reportType: DiscoveryReportType;
  details: string;
  submitting: boolean;
  result: string | null;
  error: string | null;
}

interface LocatedPlace {
  place: DiscoveredPlace;
  distanceKm: number | null;
}

const classificationLabels: Record<PlaceClassification, string> = {
  confirmed_cricket: "Confirmed cricket",
  likely_cricket: "Likely cricket",
  general_sports: "General sports",
  unverified: "Unverified",
};

const classificationTones: Record<PlaceClassification, BadgeTone> = {
  confirmed_cricket: "success",
  likely_cricket: "info",
  general_sports: "neutral",
  unverified: "warn",
};

const kindLabels: Record<PlaceKind, string> = {
  cricket_ground: "Cricket ground",
  cricket_stadium: "Cricket stadium",
  cricket_academy: "Cricket academy",
  cricket_practice_nets: "Cricket practice nets",
  cricket_training_facility: "Cricket training facility",
  sports_complex: "Sports complex",
  athletic_field: "Athletic field",
  sports_club: "Sports club",
  other: "Other facility",
};

const providerLabels: Record<string, string> = {
  none: "No provider",
  overpass: "OpenStreetMap Overpass",
  overpass_osm: "OpenStreetMap Overpass",
};

function matchesFacilityType(place: DiscoveredPlace, filter: FacilityTypeFilter): boolean {
  switch (filter) {
    case "cricket":
      return place.classification === "confirmed_cricket" || place.classification === "likely_cricket";
    case "academies":
      return place.kind === "cricket_academy";
    case "nets":
      return place.kind === "cricket_practice_nets";
    case "general":
      return (
        place.classification === "general_sports" ||
        place.kind === "sports_complex" ||
        place.kind === "athletic_field" ||
        place.kind === "sports_club"
      );
    case "unverified":
      return place.classification === "unverified";
    default:
      return true;
  }
}

// The environment payload keeps the station record intentionally generic. Only
// an explicitly numeric AQI field is displayed; no value is inferred or invented.
function observedAqiFromRecord(record: object | null): number | null {
  if (!record || typeof record !== "object") return null;
  const values = record as Record<string, unknown>;
  for (const key of ["cpcb_aqi", "aqi", "observed_aqi"]) {
    const value = values[key];
    if (typeof value === "number" && Number.isFinite(value)) return value;
  }
  return null;
}

function isUsableProviderStatus(status: PlaceProviderStatus): boolean {
  return status === "available" || status === "partial";
}

// Backend compare accepts at most 10 ids and requires at least 2. Split larger
// registries into valid batches and avoid leaving a trailing single ground.
function chunkGroundIdsForCompare(ids: string[], maxPerRequest = 10): string[][] {
  if (ids.length < 2) return [];
  const chunks: string[][] = [];
  for (let index = 0; index < ids.length; index += maxPerRequest) {
    chunks.push(ids.slice(index, index + maxPerRequest));
  }
  const lastChunk = chunks[chunks.length - 1];
  if (lastChunk.length === 1 && chunks.length > 1) {
    const moved = chunks[chunks.length - 2].pop();
    if (moved) lastChunk.unshift(moved);
  }
  return chunks;
}

export function GroundsPage() {
  const { data, loading, error, reload } = useAsync(async () => {
    const groundsRes = await fetchGrounds();
    const grounds = groundsRes.data.grounds;
    const compareChunks = chunkGroundIdsForCompare(grounds.map((g) => g.ground_id));

    const [compareResults, aqResults] = await Promise.all([
      Promise.allSettled(compareChunks.map((chunk) => fetchCompare(chunk))),
      Promise.allSettled(grounds.map((g) => fetchAirQuality(g.ground_id, 24))),
    ]);

    let scoreMap = new Map<string, GroundScore>();
    let compareError: string | null = null;
    for (const result of compareResults) {
      if (result.status === "fulfilled") {
        for (const score of result.value.data.grounds) {
          scoreMap.set(score.ground_id, score);
        }
      } else if (!compareError) {
        compareError = errorMessage(result.reason, "Comparison unavailable");
      }
    }

    const items: EnrichedGround[] = grounds.map((g, i) => {
      const aq = aqResults[i];
      return {
        ground: g,
        score: scoreMap.get(g.ground_id) ?? null,
        airQuality: aq.status === "fulfilled" ? aq.value.data : null,
      };
    });
    return { items, meta: groundsRes.meta, compareError };
  }, []);

  const items = data?.items ?? [];
  const dataMode = data?.meta.data_mode ?? null;
  const compareError = data?.compareError ?? null;

  const [query, setQuery] = useState("");
  const [city, setCity] = useState("All");
  const [observedFilter, setObservedFilter] = useState("all");
  const [forecastFilter, setForecastFilter] = useState("all");
  const [sortBy, setSortBy] = useState("name");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("asc");

  const [locationStatus, setLocationStatus] = useState<LocationStatus>("idle");
  const [locationError, setLocationError] = useState<string | null>(null);
  const [coords, setCoords] = useState<Coordinates | null>(null);
  const [radiusKm, setRadiusKm] = useState<SearchRadiusKm>(50);
  const [detectedCity, setDetectedCity] = useState<string | null>(null);
  const [detectedLocality, setDetectedLocality] = useState<string | null>(null);
  const [detectedRegion, setDetectedRegion] = useState<string | null>(null);
  const [cityDetectionState, setCityDetectionState] = useState<CityDetectionState>("idle");
  const [cityDetectionError, setCityDetectionError] = useState<string | null>(null);
  const [practiceByGround, setPracticeByGround] = useState<Record<string, PracticeState>>({});
  const [nearbyPlacesState, setNearbyPlacesState] = useState<NearbyPlacesState>({
    loading: false,
    data: null,
    error: null,
  });
  const [locationMode, setLocationMode] = useState<"gps" | "manual" | null>(null);
  const [manualCoords, setManualCoords] = useState<Coordinates | null>(null);
  const [manualLabel, setManualLabel] = useState<string | null>(null);
  const [geocodeQuery, setGeocodeQuery] = useState("");
  const [geocodeResults, setGeocodeResults] = useState<GeocodeResult[]>([]);
  const [geocodeLoading, setGeocodeLoading] = useState(false);
  const [geocodeError, setGeocodeError] = useState<string | null>(null);

  const [facilityTypeFilter, setFacilityTypeFilter] =
    useState<FacilityTypeFilter>("all");
  const [environmentByPlace, setEnvironmentByPlace] = useState<
    Record<string, PlaceEnvironmentState>
  >({});
  const [reportByPlace, setReportByPlace] = useState<Record<string, PlaceReportState>>({});
  const locationRequestRef = useRef(0);
  const placesRequestRef = useRef(0);
  const geocodeRequestRef = useRef(0);

  useEffect(() => {
    return () => {
      locationRequestRef.current += 1;
      placesRequestRef.current += 1;
      geocodeRequestRef.current += 1;
    };
  }, []);

  const locationActive = locationStatus === "ready" && coords !== null;
  const cities = useMemo(() => ["All", ...new Set(items.map((i) => i.ground.city))], [items]);

  const locatedItems = useMemo<GroundWithDistance[]>(() => {
    return items.map((item) => {
      if (!locationActive || !coords) return { ...item, distanceKm: null };
      const { latitude, longitude } = item.ground;
      if (!isValidCoordinates(latitude, longitude)) return { ...item, distanceKm: null };
      return {
        ...item,
        distanceKm: haversineKm(coords, { latitude, longitude }),
      };
    });
  }, [items, locationActive, coords]);

  const missingCoordinateCount = useMemo(() => {
    if (!locationActive) return 0;
    return locatedItems.filter((item) => item.distanceKm === null).length;
  }, [locatedItems, locationActive]);

  const nearbyBase = useMemo(() => {
    if (!locationActive) return locatedItems;
    return locatedItems.filter(
      (item) => item.distanceKm !== null && item.distanceKm <= radiusKm
    );
  }, [locatedItems, locationActive, radiusKm]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    let result = nearbyBase.filter((item) => {
      const g = item.ground;
      const matchesQuery =
        !q ||
        g.ground_name.toLowerCase().includes(q) ||
        g.city.toLowerCase().includes(q) ||
        g.ground_id.toLowerCase().includes(q) ||
        g.address.toLowerCase().includes(q);
      const matchesCity = city === "All" || g.city === city;
      const observedAvailable = item.airQuality?.observed.available === true;
      const forecastAvailable = item.airQuality?.forecast.available === true;
      const matchesObserved =
        observedFilter === "all" ||
        (observedFilter === "available" && observedAvailable) ||
        (observedFilter === "unavailable" && !observedAvailable);
      const matchesForecast =
        forecastFilter === "all" ||
        (forecastFilter === "available" && forecastAvailable) ||
        (forecastFilter === "unavailable" && !forecastAvailable);
      return matchesQuery && matchesCity && matchesObserved && matchesForecast;
    });

    result = [...result].sort((a, b) => {
      if (sortBy === "distance" && locationActive) {
        const da = a.distanceKm;
        const db = b.distanceKm;
        if (da === null && db === null) return 0;
        if (da === null) return 1;
        if (db === null) return -1;
        const cmp = da - db;
        return sortDir === "asc" ? cmp : -cmp;
      }
      if (sortBy === "score") {
        const sa = a.score && a.score.available !== false ? a.score.score : null;
        const sb = b.score && b.score.available !== false ? b.score.score : null;
        if (sa === null && sb === null) return 0;
        if (sa === null) return 1;
        if (sb === null) return -1;
        const cmp = sa - sb;
        return sortDir === "asc" ? cmp : -cmp;
      }
      let cmp = 0;
      if (sortBy === "city") cmp = a.ground.city.localeCompare(b.ground.city);
      else cmp = a.ground.ground_name.localeCompare(b.ground.ground_name);
      return sortDir === "asc" ? cmp : -cmp;
    });
    return result;
  }, [
    nearbyBase,
    query,
    city,
    observedFilter,
    forecastFilter,
    sortBy,
    sortDir,
    locationActive,
  ]);

  const nearbyKey = useMemo(() => {
    if (!locationActive) return "";
    return nearbyBase
      .map((item) => item.ground.ground_id)
      .sort()
      .join("|");
  }, [nearbyBase, locationActive]);

  useEffect(() => {
    if (!nearbyKey) {
      setPracticeByGround({});
      return;
    }
    const ids = nearbyKey.split("|");
    let active = true;
    setPracticeByGround(
      Object.fromEntries(
        ids.map((id) => [id, { loading: true, data: null, error: null } satisfies PracticeState])
      )
    );
    Promise.allSettled(
      ids.map((id) => fetchPracticeWindows(id, { hours: 24, windowHours: 3, limit: 3 }))
    ).then((results) => {
      if (!active) return;
      const next: Record<string, PracticeState> = {};
      ids.forEach((id, index) => {
        const result = results[index];
        next[id] =
          result.status === "fulfilled"
            ? { loading: false, data: result.value.data, error: null }
            : {
                loading: false,
                data: null,
                error: errorMessage(result.reason, "Practice windows unavailable"),
              };
      });
      setPracticeByGround(next);
    });
    return () => {
      active = false;
    };
  }, [nearbyKey]);

  const locationLatitude = coords?.latitude ?? null;
  const locationLongitude = coords?.longitude ?? null;

  // Discovered places use a separate request from the registered-ground
  // enrichment above. A stale response is never applied after the location,
  // radius or permission changes.
  useEffect(() => {
    if (!locationActive || locationLatitude === null || locationLongitude === null) {
      setNearbyPlacesState({ loading: false, data: null, error: null });
      setEnvironmentByPlace({});
      setReportByPlace({});
      setFacilityTypeFilter("all");
      return;
    }
    const requestId = ++placesRequestRef.current;
    setNearbyPlacesState({ loading: true, data: null, error: null });
    setEnvironmentByPlace({});
    setReportByPlace({});
    setFacilityTypeFilter("all");
    fetchNearbyPlaces({
      latitude: locationLatitude,
      longitude: locationLongitude,
      radiusKm,
    })
      .then((result) => {
        if (requestId !== placesRequestRef.current) return;
        setNearbyPlacesState({ loading: false, data: result.data, error: null });
      })
      .catch((err) => {
        if (requestId !== placesRequestRef.current) return;
        setNearbyPlacesState({
          loading: false,
          data: null,
          error: errorMessage(err, "The nearby place search could not be completed."),
        });
      });
  }, [locationActive, locationLatitude, locationLongitude, radiusKm]);

  const nearbyData = nearbyPlacesState.data;

  const locatedPlaces = useMemo<LocatedPlace[]>(() => {
    const places = nearbyData?.places ?? [];
    return places.map((place) => ({
      place,
      // Recompute from the place's actual coordinates; only fall back to the
      // backend value when those coordinates are unusable.
      distanceKm:
        coords && isValidCoordinates(place.latitude, place.longitude)
          ? haversineKm(coords, { latitude: place.latitude, longitude: place.longitude })
          : place.distance_km,
    }));
  }, [nearbyData, coords]);

  const verifiedCricketPlaceCount = useMemo(
    () =>
      (nearbyData?.places ?? []).filter(
        (place) =>
          place.classification === "confirmed_cricket" ||
          place.classification === "likely_cricket"
      ).length,
    [nearbyData]
  );

  const filteredPlaces = useMemo(() => {
    const q = query.trim().toLowerCase();
    return locatedPlaces
      .filter(({ place }) => {
        if (!matchesFacilityType(place, facilityTypeFilter)) return false;
        if (!q) return true;
        return (
          place.name.toLowerCase().includes(q) ||
          (place.address ?? "").toLowerCase().includes(q) ||
          (place.city ?? "").toLowerCase().includes(q) ||
          (place.district ?? "").toLowerCase().includes(q)
        );
      })
      .sort((a, b) => {
        if (a.distanceKm === null && b.distanceKm === null) return 0;
        if (a.distanceKm === null) return 1;
        if (b.distanceKm === null) return -1;
        return a.distanceKm - b.distanceKm;
      });
  }, [locatedPlaces, facilityTypeFilter, query]);

  const environmentRequestRef = useRef<Record<string, number>>({});

  const checkPlaceEnvironment = async (place: DiscoveredPlace) => {
    const requestId = (environmentRequestRef.current[place.place_id] ?? 0) + 1;
    environmentRequestRef.current[place.place_id] = requestId;
    setEnvironmentByPlace((prev) => ({
      ...prev,
      [place.place_id]: { loading: true, data: null, error: null },
    }));
    try {
      const result = await fetchPlaceEnvironment({
        latitude: place.latitude,
        longitude: place.longitude,
        name: place.name,
      });
      if (requestId !== environmentRequestRef.current[place.place_id]) return;
      setEnvironmentByPlace((prev) => ({
        ...prev,
        [place.place_id]: { loading: false, data: result.data, error: null },
      }));
    } catch (err) {
      if (requestId !== environmentRequestRef.current[place.place_id]) return;
      setEnvironmentByPlace((prev) => ({
        ...prev,
        [place.place_id]: {
          loading: false,
          data: null,
          error: errorMessage(err, "Environmental data could not be checked."),
        },
      }));
    }
  };

  const togglePlaceReport = (placeId: string) => {
    setReportByPlace((prev) => {
      const current = prev[placeId];
      if (current?.open) return { ...prev, [placeId]: { ...current, open: false } };
      return {
        ...prev,
        [placeId]: {
          open: true,
          reportType: "incorrect_classification",
          details: "",
          submitting: false,
          result: null,
          error: null,
        },
      };
    });
  };

  const submitPlaceReport = async (place: DiscoveredPlace) => {
    const current = reportByPlace[place.place_id];
    if (!current?.details.trim() || current.submitting) return;
    const details = current.details.trim();
    const reportType = current.reportType;
    setReportByPlace((prev) => ({
      ...prev,
      [place.place_id]: {
        ...(prev[place.place_id] ?? current),
        submitting: true,
        result: null,
        error: null,
      },
    }));
    try {
      const result = await reportDiscoveryIssue({
        provider: place.provider,
        place_id: place.place_id,
        report_type: reportType,
        details,
      });
      setReportByPlace((prev) => ({
        ...prev,
        [place.place_id]: {
          ...(prev[place.place_id] ?? current),
          submitting: false,
          result: result.data.note,
          error: null,
        },
      }));
    } catch (err) {
      setReportByPlace((prev) => ({
        ...prev,
        [place.place_id]: {
          ...(prev[place.place_id] ?? current),
          submitting: false,
          result: null,
          error: errorMessage(err, "The report could not be sent. Please try again."),
        },
      }));
    }
  };

  const clearLocationState = () => {
    locationRequestRef.current += 1;
    placesRequestRef.current += 1;
    geocodeRequestRef.current += 1;
    setLocationStatus("idle");
    setLocationError(null);
    setCoords(null);
    setLocationMode(null);
    setManualCoords(null);
    setManualLabel(null);
    setGeocodeQuery("");
    setGeocodeResults([]);
    setGeocodeError(null);
    setDetectedCity(null);
    setDetectedLocality(null);
    setDetectedRegion(null);
    setCityDetectionState("idle");
    setCityDetectionError(null);
    setPracticeByGround({});
    setNearbyPlacesState({ loading: false, data: null, error: null });
    setFacilityTypeFilter("all");
    setEnvironmentByPlace({});
    setReportByPlace({});
  };

  const handleLocate = async () => {
    const requestId = ++locationRequestRef.current;
    placesRequestRef.current += 1;
    geocodeRequestRef.current += 1;
    setLocationStatus("requesting");
    setLocationError(null);
    setCoords(null);
    setLocationMode(null);
    setManualCoords(null);
    setManualLabel(null);
    setGeocodeQuery("");
    setGeocodeResults([]);
    setGeocodeError(null);
    setDetectedCity(null);
    setDetectedLocality(null);
    setDetectedRegion(null);
    setCityDetectionState("idle");
    setCityDetectionError(null);
    setPracticeByGround({});
    setNearbyPlacesState({ loading: false, data: null, error: null });
    setFacilityTypeFilter("all");
    setEnvironmentByPlace({});
    setReportByPlace({});

    try {
      const position = await requestCurrentLocation();
      if (requestId !== locationRequestRef.current) return;
      setCoords(position);
      setLocationStatus("ready");
      setLocationMode("gps");
      setCity("All");
      setSortBy("distance");
      setSortDir("asc");
      setCityDetectionState("loading");

      try {
        const place = await reverseGeocode(position);
        if (requestId !== locationRequestRef.current) return;
        setDetectedCity(place.city);
        setDetectedLocality(place.locality);
        setDetectedRegion(place.region);
        setCityDetectionState("ready");
      } catch (err) {
        if (requestId !== locationRequestRef.current) return;
        setCityDetectionState("error");
        setCityDetectionError(errorMessage(err, "City detection is unavailable right now."));
      }
    } catch (err) {
      if (requestId !== locationRequestRef.current) return;
      setLocationStatus("error");
      setLocationError(errorMessage(err, "Current location is unavailable."));
      setCoords(null);
    }
  };

  const clearLocation = () => {
    clearLocationState();
    if (sortBy === "distance") {
      setSortBy("name");
      setSortDir("asc");
    }
  };

  const handleManualCityChange = (value: string) => {
    setCity(value || "All");
    clearLocationState();
    setSortBy("name");
    setSortDir("asc");
  };

  const handleGeocodeSearch = async (event?: React.FormEvent) => {
    event?.preventDefault();
    const q = geocodeQuery.trim();
    if (q.length < 2) {
      setGeocodeError("Enter at least two characters to search for a location.");
      setGeocodeResults([]);
      return;
    }
    const requestId = ++geocodeRequestRef.current;
    setGeocodeLoading(true);
    setGeocodeError(null);
    try {
      const result = await fetchGeocodeSearch(q);
      if (requestId !== geocodeRequestRef.current) return;
      setGeocodeResults(result.data.results);
      if (result.data.results.length === 0) {
        setGeocodeError("No matching location found. Try a different spelling or a broader place name.");
      }
    } catch (err) {
      if (requestId !== geocodeRequestRef.current) return;
      setGeocodeResults([]);
      setGeocodeError(errorMessage(err, "Location search is unavailable right now."));
    } finally {
      if (requestId === geocodeRequestRef.current) setGeocodeLoading(false);
    }
  };

  const handleSelectGeocodeResult = (result: GeocodeResult) => {
    if (!isValidCoordinates(result.latitude, result.longitude)) {
      setGeocodeError("The selected location has invalid coordinates.");
      return;
    }
    locationRequestRef.current += 1;
    placesRequestRef.current += 1;
    geocodeRequestRef.current += 1;
    setCoords({ latitude: result.latitude, longitude: result.longitude });
    setManualCoords({ latitude: result.latitude, longitude: result.longitude });
    setManualLabel(result.display_name ?? result.city ?? "Selected location");
    setLocationMode("manual");
    setDetectedCity(null);
    setDetectedLocality(null);
    setDetectedRegion(null);
    setCityDetectionState("idle");
    setCityDetectionError(null);
    setLocationStatus("ready");
    setLocationError(null);
    setCity("All");
    setSortBy("distance");
    setSortDir("asc");
    setPracticeByGround({});
    setNearbyPlacesState({ loading: false, data: null, error: null });
    setFacilityTypeFilter("all");
    setEnvironmentByPlace({});
    setReportByPlace({});
    setGeocodeResults([]);
  };

  const clearManualLocation = () => {
    clearLocationState();
    if (sortBy === "distance") {
      setSortBy("name");
      setSortDir("asc");
    }
  };

  const clearFilters = () => {
    setQuery("");
    setCity("All");
    setObservedFilter("all");
    setForecastFilter("all");
    setSortBy(locationActive ? "distance" : "name");
    setSortDir("asc");
  };

  const nextRadius = SEARCH_RADII_KM.find((radius) => radius > radiusKm) ?? null;

  if (loading) {
    return (
      <div className="space-y-6" role="status" aria-live="polite">
        <span className="sr-only">Loading grounds...</span>
        <h1 className="font-display text-3xl text-ink">Grounds</h1>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3" aria-hidden="true">
          {Array.from({ length: 6 }).map((_, i) => (
            <div key={i} className="h-40 animate-pulse rounded-lg border border-line bg-panel" />
          ))}
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="space-y-6">
        <h1 className="font-display text-3xl text-ink">Grounds</h1>
        <EmptyState
          headingLevel={2}
          title="Unable to load grounds"
          description={error.message}
          icon={<RefreshCw className="h-8 w-8" aria-hidden="true" />}
          action={
            <Button type="button" variant="secondary" onClick={reload}>
              Retry grounds
            </Button>
          }
        />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-3xl text-ink">Grounds</h1>
          <p className="mt-1 text-sm text-muted">Discover and compare registered cricket grounds.</p>
          {dataMode && <p className="mt-1 text-xs text-muted">Data mode: {dataMode}</p>}
        </div>
        <Badge tone="info">{items.length} grounds</Badge>
      </div>

      <Card className="min-w-0">
        <section aria-labelledby="location-discovery-heading" className="space-y-4">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <MapPin className="h-4 w-4 shrink-0 text-accent" aria-hidden="true" />
              <h2 id="location-discovery-heading" className="text-lg font-semibold text-ink">
                Find grounds near you
              </h2>
            </div>
            <p className="mt-1 text-sm text-muted">
              Allow location access only when you choose. VAYORA uses your device location to find
              mapped cricket facilities from OpenStreetMap within your selected radius (maximum
              50 km) and to detect your city. Location is not tracked or stored in this browser;
              city detection uses rounded coordinates.
            </p>
          </div>

          {locationStatus === "idle" && (
            <div className="flex flex-wrap items-end gap-3">
              <Button type="button" onClick={handleLocate}>
                <LocateFixed className="h-4 w-4" aria-hidden="true" />
                Use my location
              </Button>
            </div>
          )}

          {locationStatus === "requesting" && (
            <LoadingState message="Requesting your location..." />
          )}

          {locationStatus === "error" && (
            <div className="space-y-3">
              <Alert tone="warn" title="Location unavailable">
                {locationError ?? "Current location is unavailable. Search by city instead."}
              </Alert>
              <Button type="button" variant="secondary" onClick={handleLocate}>
                <LocateFixed className="h-4 w-4" aria-hidden="true" />
                Try location again
              </Button>
            </div>
          )}

          {locationActive && (
            <div className="space-y-4">
              {cityDetectionState === "loading" && (
                <p className="text-sm text-muted" aria-live="polite">
                  Detecting city...
                </p>
              )}
              {cityDetectionState === "ready" && detectedCity && (
                <p className="text-sm text-ink" aria-live="polite">
                  <span className="font-medium">Detected city:</span> {detectedCity}
                  {detectedLocality ? ` · ${detectedLocality}` : ""}
                  {detectedRegion ? `, ${detectedRegion}` : ""}
                </p>
              )}
              {cityDetectionState === "error" && (
                <Alert tone="warn" title="City not detected">
                  {cityDetectionError ?? "City detection is unavailable right now."} Nearby grounds are
                  still shown using your location. Choose a city manually to browse by city.
                </Alert>
              )}

              <div className="flex flex-wrap items-end gap-3">
                <div>
                  <label
                    htmlFor="nearby-radius"
                    className="block text-xs font-medium text-muted"
                  >
                    Search radius
                  </label>
                  <Select
                    id="nearby-radius"
                    value={radiusKm}
                    onChange={(event) =>
                      setRadiusKm(Number(event.target.value) as SearchRadiusKm)
                    }
                    aria-label="Search radius"
                    className="mt-1 w-36"
                  >
                    {SEARCH_RADII_KM.map((radius) => (
                      <option key={radius} value={radius}>
                        Within {radius} km
                      </option>
                    ))}
                  </Select>
                </div>
                <Button type="button" variant="secondary" onClick={handleLocate}>
                  <RefreshCw className="h-4 w-4" aria-hidden="true" />
                  Refresh location
                </Button>
                <Button type="button" variant="ghost" onClick={clearLocation}>
                  Clear location
                </Button>
              </div>
              <p className="text-xs text-muted" role="status" aria-live="polite">
                {locationMode === "manual"
                  ? "Searching around your selected location."
                  : `Searching for cricket facilities within ${radiusKm} km of your location.`}
              </p>
              <p className="text-xs text-muted">
                Precise coordinates stay in this page&apos;s memory only and are not displayed or
                saved in browser storage.
              </p>
            </div>
          )}

          <div className="space-y-3 rounded-md border border-line bg-surface p-3">
            <div>
              <label htmlFor="manual-location-search" className="block text-xs font-medium text-muted">
                Manual location search
              </label>
              <p className="mt-1 text-xs text-muted">
                Search for a city, locality, area or recognised place name without granting location
                access. Results come from OpenStreetMap Nominatim; select the correct match before
                searching.
              </p>
            </div>
            <form className="flex flex-wrap items-end gap-2" onSubmit={handleGeocodeSearch}>
              <Input
                id="manual-location-search"
                value={geocodeQuery}
                onChange={(event) => setGeocodeQuery(event.target.value)}
                placeholder="e.g. Hayathnagar, Hyderabad"
                aria-label="Manual location search"
                className="min-w-[12rem] flex-1"
              />
              <Button type="submit" variant="secondary" loading={geocodeLoading}>
                <Search className="h-4 w-4" aria-hidden="true" />
                Search location
              </Button>
            </form>
            {geocodeError && (
              <Alert tone="warn" title="Location search unavailable">
                {geocodeError}
              </Alert>
            )}
            {geocodeResults.length > 0 && (
              <ul className="space-y-2" aria-label="Location search results">
                {geocodeResults.map((result, index) => (
                  <li key={`${result.latitude}-${result.longitude}-${index}`}>
                    <Button
                      type="button"
                      variant="ghost"
                      className="w-full justify-start text-left"
                      onClick={() => handleSelectGeocodeResult(result)}
                    >
                      <span className="block text-sm font-medium text-ink">
                        {result.display_name ?? "Unnamed location"}
                      </span>
                      <span className="block text-xs text-muted">
                        {[result.city, result.country].filter(Boolean).join(" · ") ||
                          "Coordinates available"}
                      </span>
                    </Button>
                  </li>
                ))}
              </ul>
            )}
            {locationMode === "manual" && manualLabel && (
              <div className="flex flex-wrap items-center gap-2">
                <p className="text-xs text-ink" aria-live="polite">
                  <span className="font-medium">Selected location:</span> {manualLabel} ·{" "}
                  {manualCoords?.latitude.toFixed(4)}, {manualCoords?.longitude.toFixed(4)}
                </p>
                <Button type="button" variant="ghost" size="sm" onClick={clearManualLocation}>
                  Clear selected location
                </Button>
              </div>
            )}
          </div>

          <div className="max-w-xs">
            <label htmlFor="manual-city" className="block text-xs font-medium text-muted">
              Manual city search
            </label>
            <Select
              id="manual-city"
              value={city === "All" ? "" : city}
              onChange={(event) => handleManualCityChange(event.target.value)}
              aria-label="Manual city search"
              className="mt-1 w-full"
            >
              <option value="">Choose a city</option>
              {cities
                .filter((item) => item !== "All")
                .map((item) => (
                  <option key={item} value={item}>
                    {item}
                  </option>
                ))}
            </Select>
          </div>
        </section>
      </Card>

      {locationActive && (
        <Card className="min-w-0">
          <section aria-labelledby="discovered-places-heading" className="space-y-4">
            <div className="min-w-0">
              <h2 id="discovered-places-heading" className="text-lg font-semibold text-ink">
                Nearby cricket facilities
              </h2>
              <p className="mt-1 text-sm text-muted">
                Mapped places from OpenStreetMap are listed separately from grounds registered in
                VAYORA. Classification uses OSM tags only and is not a field inspection. Distances
                use each place&apos;s mapped coordinates from your {locationMode === "manual" ? "selected location" : "actual location"}.
              </p>
            </div>

            {nearbyPlacesState.loading && (
              <LoadingState message="Searching OpenStreetMap Overpass..." />
            )}

            {nearbyPlacesState.error && (
              <Alert tone="warn" title="Nearby facility search unavailable">
                {nearbyPlacesState.error} No facility can be confirmed from this response. This does
                not mean there are no cricket grounds in the area.
              </Alert>
            )}

            {nearbyData && (
              <div className="space-y-1 text-xs text-muted">
                <p>
                  Provider:{" "}
                  <span className="font-medium text-ink">
                    {providerLabels[nearbyData.provider.name] ?? nearbyData.provider.name}
                  </span>{" "}
                  · Status: {nearbyData.provider.status.replace(/_/g, " ")}
                </p>
                <p>Attribution: {nearbyData.provider.attribution}</p>
                <p>
                  <a
                    href="https://www.openstreetmap.org/copyright"
                    target="_blank"
                    rel="noopener noreferrer"
                    className="rounded-sm font-medium text-accent hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
                  >
                    © OpenStreetMap contributors
                  </a>
                </p>
                {nearbyData.provider.reason && (
                  <p>Provider note: {nearbyData.provider.reason}</p>
                )}
                {nearbyData.provider.warnings.length > 0 && (
                  <p>Provider warnings: {nearbyData.provider.warnings.join(" ")}</p>
                )}
                <p>Search terms used: {nearbyData.search_terms.join(", ")}</p>
                <p>Coverage: {nearbyData.coverage_note}</p>
              </div>
            )}

            {nearbyData &&
              (nearbyData.provider.status === "unavailable" ||
                nearbyData.provider.status === "not_configured") && (
                <Alert
                  tone="warn"
                  title={
                    nearbyData.provider.status === "not_configured"
                      ? "Nearby provider not configured"
                      : "Nearby provider unavailable"
                  }
                >
                  {nearbyData.provider.reason ??
                    "The place provider cannot be used for this search."} No nearby facility results
                  can be confirmed; this is not evidence that there are no cricket grounds in the
                  area.
                </Alert>
              )}

            {nearbyData &&
              (nearbyData.provider.status === "no_results" ||
                (isUsableProviderStatus(nearbyData.provider.status) &&
                  nearbyData.places.length === 0)) && (
                <EmptyState
                  headingLevel={3}
                  title="No mapped cricket grounds found"
                  description={`No mapped cricket grounds found within ${radiusKm} km. OpenStreetMap coverage may be incomplete.`}
                />
              )}

            {nearbyData?.provider.status === "partial" && (
              <Alert tone="warn" title="Incomplete search coverage">
                {nearbyData.provider.reason ? `${nearbyData.provider.reason}. ` : ""}
                {nearbyData.coverage_note} Results are partial and may miss cricket facilities.
                {nearbyData.provider.warnings.length > 0
                  ? ` Warnings: ${nearbyData.provider.warnings.join(" ")}`
                  : ""}
              </Alert>
            )}

            {nearbyData &&
              isUsableProviderStatus(nearbyData.provider.status) &&
              nearbyData.places.length > 0 &&
              verifiedCricketPlaceCount === 0 && (
                <EmptyState
                  headingLevel={3}
                  title="No verified cricket facilities among returned places"
                  description="None of the returned places are classified as confirmed or likely cricket facilities. This does not mean there are no cricket grounds in the area."
                />
              )}

            {nearbyData && nearbyData.places.length > 0 && (
              <div className="space-y-3">
                <div className="flex flex-wrap items-end gap-3">
                  <div>
                    <label
                      htmlFor="facility-type-filter"
                      className="block text-xs font-medium text-muted"
                    >
                      Facility type
                    </label>
                    <Select
                      id="facility-type-filter"
                      value={facilityTypeFilter}
                      onChange={(event) =>
                        setFacilityTypeFilter(event.target.value as FacilityTypeFilter)
                      }
                      aria-label="Filter facilities by type"
                      className="mt-1 w-56"
                    >
                      <option value="all">All facility types</option>
                      <option value="cricket">Confirmed and likely cricket</option>
                      <option value="academies">Cricket academies</option>
                      <option value="nets">Practice nets</option>
                      <option value="general">General sports</option>
                      <option value="unverified">Unverified</option>
                    </Select>
                  </div>
                  <p role="status" aria-live="polite" className="pb-2 text-xs text-muted">
                    Showing {filteredPlaces.length} of {nearbyData.places.length} discovered places
                  </p>
                </div>

                {filteredPlaces.length === 0 ? (
                  <EmptyState
                    headingLevel={3}
                    title="No facilities match your filters"
                    description="Try a different facility type or a different name search. Registered grounds are unaffected."
                    action={
                      <Button
                        type="button"
                        variant="secondary"
                        onClick={() => {
                          setFacilityTypeFilter("all");
                          setQuery("");
                        }}
                      >
                        Clear facility filters
                      </Button>
                    }
                  />
                ) : (
                  <div className="grid gap-4 sm:grid-cols-2">
                    {filteredPlaces.map(({ place, distanceKm }) => {
                      const envState = environmentByPlace[place.place_id];
                      const reportState = reportByPlace[place.place_id];
                      const observedAqi = envState?.data?.observed
                        ? observedAqiFromRecord(envState.data.observed.record)
                        : null;
                      const forecast = envState?.data?.forecast ?? null;
                      return (
                        <Card key={place.place_id} className="min-w-0">
                          <div className="flex flex-wrap items-start justify-between gap-2">
                            <h3 className="break-anywhere font-semibold text-ink">{place.name}</h3>
                            <Badge tone={classificationTones[place.classification]}>
                              {classificationLabels[place.classification]}
                            </Badge>
                          </div>
                          <p className="mt-1 text-xs text-muted">{kindLabels[place.kind]}</p>
                          <p className="mt-1 break-anywhere text-xs text-muted">
                            {[place.address, place.city, place.district].filter(Boolean).join(" · ") ||
                              "Address unavailable"}
                          </p>
                          {distanceKm !== null && (
                            <p className="mt-1 inline-flex items-center gap-1 text-xs font-medium text-info">
                              <MapPin className="h-3 w-3" aria-hidden="true" />
                              {formatDistanceKm(distanceKm)} away
                            </p>
                          )}
                          <p className="mt-2 text-xs text-muted">
                            Registration:{" "}
                            {place.registration_status === "registered_in_vayora" || place.is_registered
                              ? "Registered in VAYORA"
                              : "Discovered externally"}
                            {place.registration_status === "ground_details_verified"
                              ? " · ground details verified"
                              : ""}
                          </p>
                          {place.classification_reasons.length > 0 && (
                            <p className="mt-1 text-xs text-muted">
                              Classification basis: {place.classification_reasons.join(" ")}
                            </p>
                          )}
                          {place.limitations.length > 0 && (
                            <p className="mt-1 text-xs text-muted">
                              Limitations: {place.limitations.join(" ")}
                            </p>
                          )}
                          <p className="mt-1 text-xs text-muted">
                            {place.environmental_intelligence.status === "not_checked"
                              ? "Environmental intelligence not yet available for this ground. "
                              : `Environmental data status: ${place.environmental_intelligence.status}. `}
                            {place.environmental_intelligence.note}
                            {place.environmental_intelligence.reason
                              ? ` ${place.environmental_intelligence.reason}`
                              : ""}
                          </p>
                          {place.source_url ? (
                            <p className="mt-1 text-xs">
                              <a
                                href={place.source_url}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="rounded-sm text-accent hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
                              >
                                Source: {place.attribution}
                              </a>
                            </p>
                          ) : (
                            <p className="mt-1 text-xs text-muted">
                              Source attribution: {place.attribution}
                            </p>
                          )}

                          <div className="mt-3 flex flex-wrap items-center gap-2">
                            <Button
                              type="button"
                              variant="secondary"
                              size="sm"
                              loading={envState?.loading === true}
                              aria-label={`Check environmental data for ${place.name}`}
                              onClick={() => checkPlaceEnvironment(place)}
                            >
                              Check environmental data
                            </Button>
                            <Button
                              type="button"
                              variant="ghost"
                              size="sm"
                              aria-label={`Report issue for ${place.name}`}
                              onClick={() => togglePlaceReport(place.place_id)}
                            >
                              Report issue
                            </Button>
                            {place.source_url && (
                              <a
                                href={place.source_url}
                                target="_blank"
                                rel="noopener noreferrer"
                                aria-label={`View details for ${place.name}`}
                                className="rounded-sm text-sm font-medium text-muted hover:text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
                              >
                                View details
                              </a>
                            )}
                            {place.matched_ground_id && (
                              <Link
                                to={`/grounds/${place.matched_ground_id}`}
                                aria-label={`${place.name} — view registered ground details`}
                                className="rounded-sm text-sm font-medium text-muted hover:text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
                              >
                                View registered ground details
                              </Link>
                            )}
                          </div>

                          {envState?.error && (
                            <Alert tone="warn" title="Environmental data unavailable">
                              {envState.error}
                            </Alert>
                          )}

                          {envState?.data && (
                            <div className="mt-3 space-y-1 rounded-md border border-line bg-surface p-3 text-xs text-ink">
                              <p className="font-medium">
                                Environmental data (requested for this place)
                              </p>
                              <p>Status: {envState.data.status}</p>
                              {envState.data.status === "unavailable" && (
                                <>
                                  <p>Environmental intelligence not yet available for this ground.</p>
                                  <p>
                                    Reason:{" "}
                                    {envState.data.reason ??
                                      "No reason was provided by the provider."}
                                  </p>
                                </>
                              )}
                              {envState.data.station && (
                                <p>
                                  Station: {envState.data.station.station_name} ·{" "}
                                  {formatDistanceKm(envState.data.station.distance_km)} away
                                  {envState.data.station.city
                                    ? ` · ${envState.data.station.city}`
                                    : ""}
                                </p>
                              )}
                              {envState.data.observed && (
                                <div>
                                  <p className="font-medium">
                                    Observed station reading (not modelled)
                                  </p>
                                  {envState.data.observed.available ? (
                                    <p>
                                      AQI from station record:{" "}
                                      {observedAqi !== null
                                        ? formatNumber(observedAqi, 0)
                                        : "not provided in the record"}
                                    </p>
                                  ) : (
                                    <p>Not available: {envState.data.observed.note}</p>
                                  )}
                                  {envState.data.observed.warnings.length > 0 && (
                                    <p>
                                      Warnings: {envState.data.observed.warnings.join(" ")}
                                    </p>
                                  )}
                                </div>
                              )}
                              {forecast && (
                                <div>
                                  <p className="font-medium">
                                    Modelled forecast (not an observation)
                                  </p>
                                  <p>
                                    {forecast.available
                                      ? `${forecast.slot_count} slots · ${forecast.source} · ${forecast.is_mock ? "mock" : "provider"} data`
                                      : "Forecast unavailable"}
                                    · Fetched {formatDate(forecast.fetched_at)}
                                  </p>
                                  <p>
                                    Provenance: {forecast.source} (
                                    {forecast.is_mock ? "mock data" : "provider data"})
                                  </p>
                                  {forecast.warnings.length > 0 && (
                                    <p>Warnings: {forecast.warnings.join(" ")}</p>
                                  )}
                                </div>
                              )}
                              <p>{envState.data.note}</p>
                            </div>
                          )}

                          {reportState?.open && (
                            <div className="mt-3 space-y-2 rounded-md border border-line bg-surface p-3">
                              <div>
                                <label
                                  htmlFor={`report-type-${place.place_id}`}
                                  className="block text-xs font-medium text-muted"
                                >
                                  Report type
                                </label>
                                <Select
                                  id={`report-type-${place.place_id}`}
                                  value={reportState.reportType}
                                  onChange={(event) =>
                                    setReportByPlace((prev) => ({
                                      ...prev,
                                      [place.place_id]: {
                                        ...(prev[place.place_id] ?? reportState),
                                        reportType: event.target.value as DiscoveryReportType,
                                      },
                                    }))
                                  }
                                  aria-label={`Report type for ${place.name}`}
                                  className="mt-1 w-full"
                                >
                                  <option value="incorrect_classification">
                                    Incorrect classification
                                  </option>
                                  <option value="missing_ground">Missing ground</option>
                                  <option value="other">Other</option>
                                </Select>
                              </div>
                              <div>
                                <label
                                  htmlFor={`report-details-${place.place_id}`}
                                  className="block text-xs font-medium text-muted"
                                >
                                  Report details
                                </label>
                                <Textarea
                                  id={`report-details-${place.place_id}`}
                                  value={reportState.details}
                                  onChange={(event) =>
                                    setReportByPlace((prev) => ({
                                      ...prev,
                                      [place.place_id]: {
                                        ...(prev[place.place_id] ?? reportState),
                                        details: event.target.value,
                                      },
                                    }))
                                  }
                                  aria-label={`Report details for ${place.name}`}
                                  rows={2}
                                  className="mt-1"
                                />
                              </div>
                              <Button
                                type="button"
                                size="sm"
                                loading={reportState.submitting}
                                disabled={!reportState.details.trim()}
                                aria-label={`Submit report for ${place.name}`}
                                onClick={() => submitPlaceReport(place)}
                              >
                                Submit report
                              </Button>
                              {reportState.result && (
                                <p role="status" className="text-xs text-accent">
                                  Report received. {reportState.result}
                                </p>
                              )}
                              {reportState.error && (
                                <p role="alert" className="text-xs text-danger">
                                  {reportState.error}
                                </p>
                              )}
                            </div>
                          )}
                        </Card>
                      );
                    })}
                  </div>
                )}
              </div>
            )}
          </section>
        </Card>
      )}

      {items.length === 0 && !locationActive ? (
        <EmptyState
          headingLevel={2}
          title="No grounds registered yet"
          description="Use your location to discover nearby cricket facilities from an external provider, or register grounds in VAYORA to compare them here."
        />
      ) : (
        <>
      <Card className="min-w-0">
        <div className="flex flex-col gap-3">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
            <label htmlFor="grounds-search" className="sr-only">
              Search grounds
            </label>
            <div className="flex flex-1 items-center gap-2">
              <Search className="h-4 w-4 shrink-0 text-muted" aria-hidden="true" />
              <Input
                id="grounds-search"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search by name, city, id or address"
                aria-label="Search grounds"
              />
              {query && (
                <button
                  type="button"
                  onClick={() => setQuery("")}
                  className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-md text-muted hover:bg-surface hover:text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
                  aria-label="Clear search"
                >
                  <X className="h-4 w-4" aria-hidden="true" />
                </button>
              )}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <div className="flex items-center gap-2">
              <Filter className="h-4 w-4 text-muted" aria-hidden="true" />
              <Select value={city} onChange={(e) => setCity(e.target.value)} aria-label="Filter by city">
                {cities.map((c) => (
                  <option key={c} value={c}>{c}</option>
                ))}
              </Select>
            </div>
            <Select value={observedFilter} onChange={(e) => setObservedFilter(e.target.value)} aria-label="Filter by observed data">
              <option value="all">Observed: all</option>
              <option value="available">Observed: available</option>
              <option value="unavailable">Observed: unavailable</option>
            </Select>
            <Select value={forecastFilter} onChange={(e) => setForecastFilter(e.target.value)} aria-label="Filter by forecast data">
              <option value="all">Forecast: all</option>
              <option value="available">Forecast: available</option>
              <option value="unavailable">Forecast: unavailable</option>
            </Select>
            <div className="flex flex-wrap items-center gap-2">
              <ArrowUpDown className="h-4 w-4 text-muted" aria-hidden="true" />
              <Select value={sortBy} onChange={(e) => setSortBy(e.target.value)} aria-label="Sort by">
                {locationActive && <option value="distance">Sort: distance</option>}
                <option value="name">Sort: name</option>
                <option value="city">Sort: city</option>
                <option value="score">Sort: intelligence score</option>
              </Select>
              <Button
                type="button"
                variant="secondary"
                onClick={() => setSortDir((d) => (d === "asc" ? "desc" : "asc"))}
                aria-label={`Toggle sort direction (currently ${sortDir === "asc" ? "ascending" : "descending"})`}
              >
                {sortDir === "asc" ? "Asc" : "Desc"}
              </Button>
            </div>
            <Button type="button" variant="ghost" size="sm" onClick={clearFilters}>
              Clear all filters
            </Button>
          </div>

          <p role="status" aria-live="polite" aria-atomic="true" className="text-xs text-muted">
            {locationActive
              ? `Showing ${filtered.length} of ${nearbyBase.length} nearby grounds within ${radiusKm} km`
              : `Showing ${filtered.length} of ${items.length} grounds`}
          </p>
          {locationActive && (
            <p className="text-xs text-muted">
              Distances use actual registered ground coordinates. Precise location coordinates are not
              shown.
            </p>
          )}
        </div>
      </Card>

      {compareError && (
        <Alert tone="warn" title="Comparison unavailable">
          {compareError}. Registered grounds and available air-quality summaries are still shown; missing scores are
          displayed as unavailable rather than zero.
        </Alert>
      )}

      {locationActive && missingCoordinateCount > 0 && (
        <Alert tone="warn" title="Some grounds lack verified coordinates">
          {missingCoordinateCount} registered{" "}
          {missingCoordinateCount === 1 ? "ground is" : "grounds are"} excluded from nearby results
          because valid coordinates are unavailable.
        </Alert>
      )}

      {locationActive && nearbyBase.length === 0 ? (
        <EmptyState
          headingLevel={2}
          title={`No registered grounds within ${radiusKm} km`}
          description={
            missingCoordinateCount > 0
              ? `No registered grounds with verified coordinates were found within ${radiusKm} km. ${missingCoordinateCount} registered ${
                  missingCoordinateCount === 1 ? "ground lacks" : "grounds lack"
                } valid coordinates. Expand the search radius or choose a city manually.`
              : `No registered grounds with verified coordinates were found within ${radiusKm} km. Expand the search radius or choose a city manually.`
          }
          action={
            nextRadius ? (
              <Button type="button" variant="secondary" onClick={() => setRadiusKm(nextRadius)}>
                Expand to {nextRadius} km
              </Button>
            ) : (
              <p className="text-sm text-muted">Maximum radius selected. Try Manual city search.</p>
            )
          }
        />
      ) : filtered.length === 0 ? (
        <EmptyState
          headingLevel={2}
          title="No grounds match your filters"
          description="Try adjusting search or filters."
          action={
            <Button type="button" variant="secondary" onClick={clearFilters}>
              Clear all filters
            </Button>
          }
        />
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {filtered.map((item) => {
            const g = item.ground;
            const s = item.score;
            const aq = item.airQuality;
            const practice = practiceByGround[g.ground_id];
            const bestWindow =
              practice?.data?.available && practice.data.best_windows.length > 0
                ? practice.data.best_windows[0]
                : null;
            const nextForecastSlot =
              aq?.forecast.available && aq.forecast.slots.length > 0
                ? (aq.forecast.slots.find(
                    (slot) =>
                      slot.pm2_5 !== null ||
                      slot.pm10 !== null ||
                      slot.ozone !== null ||
                      slot.nitrogen_dioxide !== null
                  ) ?? aq.forecast.slots[0])
                : null;
            return (
              <Card
                key={g.ground_id}
                className="relative flex min-w-0 flex-col transition-colors hover:border-accent/50 focus-within:ring-2 focus-within:ring-accent/30"
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <h3 className="break-anywhere font-semibold text-ink">
                      <Link
                        to={`/grounds/${g.ground_id}`}
                        aria-label={`${g.ground_name} — view details`}
                        className="rounded-sm text-ink hover:text-accent focus-visible:outline-none after:absolute after:inset-0 after:rounded-lg after:content-['']"
                      >
                        <span>{g.ground_name}</span>
                        <span className="sr-only"> — view details</span>
                      </Link>
                    </h3>
                    <p className="break-anywhere text-xs text-muted">{g.city} · {g.ground_id}</p>
                    {locationActive && item.distanceKm !== null && (
                      <p className="mt-1 inline-flex items-center gap-1 text-xs font-medium text-info">
                        <MapPin className="h-3 w-3" aria-hidden="true" />
                        {formatDistanceKm(item.distanceKm)} away
                      </p>
                    )}
                  </div>
                  <div className="shrink-0 text-right">
                    <p
                      className="max-w-[7.5rem] text-[10px] font-medium uppercase leading-tight tracking-wide text-muted"
                      title="Ground Intelligence Score"
                    >
                      Ground Intelligence Score
                    </p>
                    <Badge
                      tone={
                        s && s.available !== false && s.score != null
                          ? confidenceTone(s.confidence.confidence_level)
                          : "neutral"
                      }
                    >
                      {s && s.available !== false && s.score != null
                        ? formatNumber(s.score)
                        : "Unavailable"}
                    </Badge>
                  </div>
                </div>
                <p className="mt-2 text-xs text-muted line-clamp-2">{g.address}</p>
                <dl className="mt-3 space-y-2 text-xs">
                  <div className="flex justify-between gap-2">
                    <dt className="shrink-0 text-muted">Observed CPCB AQI</dt>
                    <dd className="min-w-0 break-anywhere text-right text-ink">
                      {aq?.observed.available && aq.observed.record ? (
                        <>
                          <span>
                            {formatNumber(aq.observed.record.cpcb_aqi, 0)} ({aq.observed.effective_status})
                          </span>
                          <span className="block text-[11px] text-muted">
                            Observed {formatDate(aq.observed.record.observed_at)} · {aq.observed.record.source}
                          </span>
                        </>
                      ) : (
                        "Unavailable"
                      )}
                    </dd>
                  </div>
                  <div className="flex justify-between gap-2">
                    <dt className="shrink-0 text-muted">Modelled forecast</dt>
                    <dd className="min-w-0 break-anywhere text-right text-ink">
                      {aq?.forecast.available ? (
                        <>
                          <span>
                            {aq.forecast.slot_count} slots ({aq.forecast.is_stale ? "stale" : aq.forecast.effective_status})
                          </span>
                          {nextForecastSlot && (
                            <span className="block text-[11px] text-muted">
                              Next slot {formatDate(nextForecastSlot.forecast_at)}: PM2.5{" "}
                              {formatNumber(nextForecastSlot.pm2_5)} · PM10{" "}
                              {formatNumber(nextForecastSlot.pm10)}
                            </span>
                          )}
                          <span className="block text-[11px] text-muted">
                            Fetched {formatDate(aq.forecast.fetched_at)} · {aq.forecast.source}
                          </span>
                        </>
                      ) : (
                        "Unavailable"
                      )}
                    </dd>
                  </div>
                  {locationActive && (
                    <div className="flex justify-between gap-2">
                      <dt className="shrink-0 text-muted">Recommended practice window</dt>
                      <dd className="min-w-0 break-anywhere text-right text-ink">
                        {practice?.loading ? (
                          "Loading..."
                        ) : practice?.error ? (
                          "Unavailable (load failed)"
                        ) : bestWindow ? (
                          <>
                            <span>{formatWindow(bestWindow.start, bestWindow.end)}</span>
                            <span className="block text-[11px] text-muted">
                              Score {formatNumber(bestWindow.score)} · confidence{" "}
                              {bestWindow.confidence.confidence_level.replace("_", " ")}
                            </span>
                          </>
                        ) : (
                          "Unavailable"
                        )}
                      </dd>
                    </div>
                  )}
                  <div className="flex justify-between gap-2">
                    <dt className="text-muted">Confidence</dt>
                    <dd className="text-right text-ink">
                      {s && s.available !== false ? s.confidence.confidence_level : "unavailable"}
                    </dd>
                  </div>
                </dl>
                <div className="relative z-10 mt-auto flex items-center gap-3 pt-4">
                  <Link
                    to={`/compare?grounds=${g.ground_id}`}
                    aria-label={`Compare ${g.ground_name}`}
                    className="rounded-sm text-sm font-medium text-muted hover:text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
                  >
                    Compare
                  </Link>
                </div>
              </Card>
            );
          })}
        </div>
      )}
        </>
      )}
    </div>
  );
}

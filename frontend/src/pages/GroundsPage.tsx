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
import { Input } from "../components/ui/Input";
import { Select } from "../components/ui/Select";
import { Button } from "../components/ui/Button";
import { EmptyState } from "../components/ui/EmptyState";
import { Badge } from "../components/ui/Badge";
import { Alert } from "../components/ui/Alert";
import { LoadingState } from "../components/ui/LoadingState";
import { fetchGrounds, fetchCompare, fetchAirQuality, fetchPracticeWindows } from "../api";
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
import type { Ground, GroundScore, AirQualityResponse, PracticeWindowsResult } from "../types";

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
  const [radiusKm, setRadiusKm] = useState<SearchRadiusKm>(10);
  const [detectedCity, setDetectedCity] = useState<string | null>(null);
  const [detectedLocality, setDetectedLocality] = useState<string | null>(null);
  const [detectedRegion, setDetectedRegion] = useState<string | null>(null);
  const [cityDetectionState, setCityDetectionState] = useState<CityDetectionState>("idle");
  const [cityDetectionError, setCityDetectionError] = useState<string | null>(null);
  const [practiceByGround, setPracticeByGround] = useState<Record<string, PracticeState>>({});
  const locationRequestRef = useRef(0);

  useEffect(() => {
    return () => {
      locationRequestRef.current += 1;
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

  const clearLocationState = () => {
    locationRequestRef.current += 1;
    setLocationStatus("idle");
    setLocationError(null);
    setCoords(null);
    setDetectedCity(null);
    setDetectedLocality(null);
    setDetectedRegion(null);
    setCityDetectionState("idle");
    setCityDetectionError(null);
    setPracticeByGround({});
  };

  const handleLocate = async () => {
    const requestId = ++locationRequestRef.current;
    setLocationStatus("requesting");
    setLocationError(null);
    setCoords(null);
    setDetectedCity(null);
    setDetectedLocality(null);
    setDetectedRegion(null);
    setCityDetectionState("idle");
    setCityDetectionError(null);
    setPracticeByGround({});

    try {
      const position = await requestCurrentLocation();
      if (requestId !== locationRequestRef.current) return;
      setCoords(position);
      setLocationStatus("ready");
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

  if (items.length === 0) {
    return (
      <div className="space-y-6">
        <h1 className="font-display text-3xl text-ink">Grounds</h1>
        <EmptyState
          headingLevel={2}
          title="No grounds registered yet"
          description="Grounds registered in VAYORA will appear here with their latest observed and forecast summaries."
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
              registered cricket grounds within your selected radius and to detect your city. Location
              is not tracked or stored in this browser; city detection uses rounded coordinates.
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
              <p className="text-xs text-muted">
                Precise coordinates stay in this page&apos;s memory only and are not displayed or
                saved in browser storage.
              </p>
            </div>
          )}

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
    </div>
  );
}

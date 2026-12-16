/* oxlint-disable */
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Search, Filter, RefreshCw, ArrowUpDown, X } from "lucide-react";
import { Card } from "../components/ui/Card";
import { Input } from "../components/ui/Input";
import { EmptyState } from "../components/ui/EmptyState";
import { Badge } from "../components/ui/Badge";
import { fetchGrounds, fetchCompare, fetchAirQuality } from "../api";
import { useAsync } from "../hooks/useAsync";
import { formatNumber, confidenceTone } from "../utils/format";
import type { Ground, GroundScore, AirQualityResponse } from "../types";

interface EnrichedGround {
  ground: Ground;
  score: GroundScore | null;
  airQuality: AirQualityResponse | null;
}

export function GroundsPage() {
  const { data, loading, error, reload } = useAsync(async () => {
    const groundsRes = await fetchGrounds();
    const grounds = groundsRes.data.grounds;
    const ids = grounds.map((g) => g.ground_id).slice(0, 10);
    const compareRes = ids.length >= 2 ? await fetchCompare(ids) : null;
    const scoreMap = new Map(compareRes?.data.grounds.map((s) => [s.ground_id, s]) ?? []);
    const aqResults = await Promise.allSettled(grounds.map((g) => fetchAirQuality(g.ground_id, 24)));
    const items: EnrichedGround[] = grounds.map((g, i) => {
      const aq = aqResults[i];
      return {
        ground: g,
        score: scoreMap.get(g.ground_id) ?? null,
        airQuality: aq.status === "fulfilled" ? aq.value.data : null,
      };
    });
    return { items, meta: groundsRes.meta };
  }, []);

  const items = data?.items ?? [];
  const dataMode = data?.meta.data_mode ?? null;

  const [query, setQuery] = useState("");
  const [city, setCity] = useState("All");
  const [observedFilter, setObservedFilter] = useState("all");
  const [forecastFilter, setForecastFilter] = useState("all");
  const [sortBy, setSortBy] = useState("name");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("asc");
  const [selected, setSelected] = useState<string | null>(null);

  const cities = useMemo(() => ["All", ...new Set(items.map((i) => i.ground.city))], [items]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    let result = items.filter((item) => {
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
      let cmp = 0;
      if (sortBy === "name") cmp = a.ground.ground_name.localeCompare(b.ground.ground_name);
      else if (sortBy === "city") cmp = a.ground.city.localeCompare(b.ground.city);
      else if (sortBy === "score") {
        const sa = a.score?.score ?? null;
        const sb = b.score?.score ?? null;
        if (sa === null && sb === null) cmp = 0;
        else if (sa === null) cmp = 1;
        else if (sb === null) cmp = -1;
        else cmp = sa - sb;
      }
      return sortDir === "asc" ? cmp : -cmp;
    });
    return result;
  }, [items, query, city, observedFilter, forecastFilter, sortBy, sortDir]);

  const selectedGround = items.find((i) => i.ground.ground_id === selected) ?? null;

  const clearFilters = () => {
    setQuery("");
    setCity("All");
    setObservedFilter("all");
    setForecastFilter("all");
    setSortBy("name");
    setSortDir("asc");
  };

  if (loading) {
    return (
      <div className="space-y-6">
        <h1 className="font-display text-3xl text-ink">Grounds</h1>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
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
        <EmptyState title="Unable to load grounds" description={error.message} icon={<RefreshCw className="h-8 w-8" />} />
        <button type="button" onClick={reload} className="text-sm font-medium text-accent hover:underline">
          Retry
        </button>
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
        <div className="flex flex-col gap-3">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
            <div className="flex flex-1 items-center gap-2">
              <Search className="h-4 w-4 text-muted" aria-hidden="true" />
              <Input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search by name, city, id or address"
                aria-label="Search grounds"
              />
              {query && (
                <button type="button" onClick={() => setQuery("")} className="text-muted hover:text-ink" aria-label="Clear search">
                  <X className="h-4 w-4" />
                </button>
              )}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <div className="flex items-center gap-2">
              <Filter className="h-4 w-4 text-muted" aria-hidden="true" />
              <select value={city} onChange={(e) => setCity(e.target.value)} className="h-10 rounded-md border border-line bg-panel px-3 text-sm text-ink" aria-label="Filter by city">
                {cities.map((c) => (
                  <option key={c} value={c}>{c}</option>
                ))}
              </select>
            </div>
            <select value={observedFilter} onChange={(e) => setObservedFilter(e.target.value)} className="h-10 rounded-md border border-line bg-panel px-3 text-sm text-ink" aria-label="Filter by observed data">
              <option value="all">Observed: all</option>
              <option value="available">Observed: available</option>
              <option value="unavailable">Observed: unavailable</option>
            </select>
            <select value={forecastFilter} onChange={(e) => setForecastFilter(e.target.value)} className="h-10 rounded-md border border-line bg-panel px-3 text-sm text-ink" aria-label="Filter by forecast data">
              <option value="all">Forecast: all</option>
              <option value="available">Forecast: available</option>
              <option value="unavailable">Forecast: unavailable</option>
            </select>
            <div className="flex items-center gap-2">
              <ArrowUpDown className="h-4 w-4 text-muted" aria-hidden="true" />
              <select value={sortBy} onChange={(e) => setSortBy(e.target.value)} className="h-10 rounded-md border border-line bg-panel px-3 text-sm text-ink" aria-label="Sort by">
                <option value="name">Sort: name</option>
                <option value="city">Sort: city</option>
                <option value="score">Sort: intelligence score</option>
              </select>
              <button
                type="button"
                onClick={() => setSortDir((d) => (d === "asc" ? "desc" : "asc"))}
                className="h-10 rounded-md border border-line bg-panel px-3 text-sm text-ink"
                aria-label="Toggle sort direction"
              >
                {sortDir === "asc" ? "Asc" : "Desc"}
              </button>
            </div>
            <button type="button" onClick={clearFilters} className="text-sm font-medium text-accent hover:underline">
              Clear all filters
            </button>
          </div>
        </div>
      </Card>

      {filtered.length === 0 ? (
        <EmptyState
          title="No grounds match your filters"
          description="Try adjusting search or filters."
        />
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {filtered.map((item) => {
            const g = item.ground;
            const s = item.score;
            const aq = item.airQuality;
            return (
              <Card key={g.ground_id} className="min-w-0 flex flex-col">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <p className="font-semibold text-ink">{g.ground_name}</p>
                    <p className="text-xs text-muted">{g.city} · {g.ground_id}</p>
                  </div>
                  <Badge tone={s?.score != null ? confidenceTone(s.confidence.confidence_level) : "neutral"}>
                    {s?.score != null ? formatNumber(s.score) : "—"}
                  </Badge>
                </div>
                <p className="mt-2 text-xs text-muted line-clamp-2">{g.address}</p>
                <dl className="mt-3 space-y-1 text-xs">
                  <div className="flex justify-between gap-2">
                    <dt className="text-muted">Observed CPCB AQI</dt>
                    <dd className="text-ink">
                      {aq?.observed.available
                        ? `${formatNumber(aq.observed.record?.cpcb_aqi ?? null, 0)} (${aq.observed.effective_status})`
                        : "Unavailable"}
                    </dd>
                  </div>
                  <div className="flex justify-between gap-2">
                    <dt className="text-muted">Forecast</dt>
                    <dd className="text-ink">
                      {aq?.forecast.available ? `${aq.forecast.slot_count} slots` : "Unavailable"}
                    </dd>
                  </div>
                  <div className="flex justify-between gap-2">
                    <dt className="text-muted">Confidence</dt>
                    <dd className="text-ink">{s?.confidence.confidence_level ?? "unavailable"}</dd>
                  </div>
                </dl>
                <div className="mt-4 flex items-center gap-3">
                  <Link to={`/grounds/${g.ground_id}`} className="text-sm font-medium text-accent hover:underline">
                    View details
                  </Link>
                  <Link to="/compare" className="text-sm font-medium text-muted hover:text-ink">
                    Compare
                  </Link>
                </div>
              </Card>
            );
          })}
        </div>
      )}

      {selectedGround && (
        <Card className="min-w-0">
          <div className="flex items-start justify-between gap-3">
            <div>
              <p className="font-semibold text-ink">{selectedGround.ground.ground_name}</p>
              <p className="text-xs text-muted">{selectedGround.ground.ground_id}</p>
            </div>
            <button type="button" onClick={() => setSelected(null)} className="text-muted hover:text-ink" aria-label="Close">
              <X className="h-4 w-4" />
            </button>
          </div>
          <dl className="mt-3 grid gap-3 sm:grid-cols-2 text-sm">
            <div>
              <dt className="text-xs font-medium uppercase tracking-wide text-muted">City</dt>
              <dd className="mt-1 text-ink">{selectedGround.ground.city}</dd>
            </div>
            <div>
              <dt className="text-xs font-medium uppercase tracking-wide text-muted">Coordinates</dt>
              <dd className="mt-1 tabular text-ink">
                {selectedGround.ground.latitude.toFixed(4)}, {selectedGround.ground.longitude.toFixed(4)}
              </dd>
            </div>
            <div>
              <dt className="text-xs font-medium uppercase tracking-wide text-muted">Station</dt>
              <dd className="mt-1 text-ink">{selectedGround.ground.nearest_monitoring_station_id ?? "Match by city"}</dd>
            </div>
            <div>
              <dt className="text-xs font-medium uppercase tracking-wide text-muted">Score</dt>
              <dd className="mt-1 text-ink">
                {selectedGround.score?.score != null ? formatNumber(selectedGround.score.score) : "Unavailable"}
              </dd>
            </div>
          </dl>
          {Number.isFinite(selectedGround.ground.latitude) && Number.isFinite(selectedGround.ground.longitude) && (
            <div className="mt-4 overflow-hidden rounded-md border border-line">
              <iframe
                title={`Map for ${selectedGround.ground.ground_name}`}
                src={`https://www.openstreetmap.org/export/embed.html?bbox=${selectedGround.ground.longitude - 0.01},${selectedGround.ground.latitude - 0.01},${selectedGround.ground.longitude + 0.01},${selectedGround.ground.latitude + 0.01}&layer=mapnik&marker=${selectedGround.ground.latitude},${selectedGround.ground.longitude}`}
                className="h-40 w-full"
                loading="lazy"
              />
            </div>
          )}
          <div className="mt-4">
            <Link to={`/grounds/${selectedGround.ground.ground_id}`} className="text-sm font-medium text-accent hover:underline">
              Open full detail
            </Link>
          </div>
        </Card>
      )}
    </div>
  );
}
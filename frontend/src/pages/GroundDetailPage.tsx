/* oxlint-disable */
import { useParams, Link } from "react-router-dom";
import { Cloud, RefreshCw } from "lucide-react";
import { Card, CardHeader } from "../components/ui/Card";
import { EmptyState } from "../components/ui/EmptyState";
import { Badge } from "../components/ui/Badge";
import { fetchGround, fetchAirQuality, fetchPracticeWindows, fetchGrounds, fetchCompare } from "../api";
import { useAsync } from "../hooks/useAsync";
import { formatNumber, formatDate, confidenceTone } from "../utils/format";
import type { GroundScore } from "../types";

export function GroundDetailPage() {
  const { groundId } = useParams();
  const id = groundId ?? "";

  const { data, loading, error, reload } = useAsync(async () => {
    const [groundRes, aqRes, pwRes, groundsRes] = await Promise.all([
      fetchGround(id),
      fetchAirQuality(id, 24),
      fetchPracticeWindows(id, { hours: 24, windowHours: 3, limit: 5 }),
      fetchGrounds(),
    ]);
    const ids = groundsRes.data.grounds.map((g) => g.ground_id).slice(0, 10);
    const compareRes = ids.length >= 2 ? await fetchCompare(ids) : null;
    const score = compareRes?.data.grounds.find((s) => s.ground_id === id) ?? null;
    return {
      ground: groundRes.data,
      airQuality: aqRes.data,
      practice: pwRes.data,
      score,
      meta: aqRes.meta,
    };
  }, [id]);

  if (!id) {
    return (
      <div className="space-y-6">
        <h1 className="font-display text-2xl text-ink">Ground not found</h1>
        <EmptyState title="Missing ground id" description="No ground id was provided." />
        <Link to="/grounds" className="text-sm font-medium text-accent hover:underline">Back to grounds</Link>
      </div>
    );
  }

  if (loading) {
    return (
      <div className="space-y-6">
        <h1 className="font-display text-2xl text-ink">Loading ground...</h1>
        <div className="grid gap-4 md:grid-cols-2">
          {Array.from({ length: 4 }).map((_, i) => (
            <div key={i} className="h-32 animate-pulse rounded-lg border border-line bg-panel" />
          ))}
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="space-y-6">
        <h1 className="font-display text-2xl text-ink">Unable to load ground</h1>
        <EmptyState title="Request failed" description={error.message} icon={<RefreshCw className="h-8 w-8" />} />
        <button type="button" onClick={reload} className="text-sm font-medium text-accent hover:underline">Retry</button>
        <Link to="/grounds" className="text-sm font-medium text-accent hover:underline">Back to grounds</Link>
      </div>
    );
  }

  const ground = data!.ground;
  const aq = data!.airQuality;
  const pw = data!.practice;
  const score = data!.score as GroundScore | null;
  const dataMode = data!.meta.data_mode;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl text-ink">{ground.ground_name}</h1>
          <p className="mt-1 text-sm text-muted">{ground.ground_id}</p>
          {dataMode && <p className="mt-1 text-xs text-muted">Data mode: {dataMode}</p>}
        </div>
        <Badge tone="info">{ground.city}</Badge>
      </div>

      <Card>
        <CardHeader title="Ground overview" description="Registered ground information." />
        <dl className="grid gap-3 sm:grid-cols-2">
          <div>
            <dt className="text-xs font-medium uppercase tracking-wide text-muted">City</dt>
            <dd className="mt-1 text-sm text-ink">{ground.city}</dd>
          </div>
          <div>
            <dt className="text-xs font-medium uppercase tracking-wide text-muted">Address</dt>
            <dd className="mt-1 text-sm text-ink">{ground.address}</dd>
          </div>
          <div>
            <dt className="text-xs font-medium uppercase tracking-wide text-muted">Coordinates</dt>
            <dd className="mt-1 text-sm tabular text-ink">
              {Number.isFinite(ground.latitude) && Number.isFinite(ground.longitude)
                ? `${ground.latitude.toFixed(4)}, ${ground.longitude.toFixed(4)}`
                : "Unavailable"}
            </dd>
          </div>
          <div>
            <dt className="text-xs font-medium uppercase tracking-wide text-muted">Nearest monitoring station</dt>
            <dd className="mt-1 text-sm text-ink">{ground.nearest_monitoring_station_id ?? "Match by city"}</dd>
          </div>
        </dl>
      </Card>

      {Number.isFinite(ground.latitude) && Number.isFinite(ground.longitude) && (
        <Card>
          <CardHeader title="Location map" description="Approximate ground location from registered coordinates." />
          <div className="overflow-hidden rounded-md border border-line">
            <iframe
              title={`Map for ${ground.ground_name}`}
              src={`https://www.openstreetmap.org/export/embed.html?bbox=${ground.longitude - 0.01},${ground.latitude - 0.01},${ground.longitude + 0.01},${ground.latitude + 0.01}&layer=mapnik&marker=${ground.latitude},${ground.longitude}`}
              className="h-56 w-full"
              loading="lazy"
            />
          </div>
          <p className="mt-2 text-xs text-muted">
            Map tiles from OpenStreetMap. Coordinates: {ground.latitude.toFixed(4)}, {ground.longitude.toFixed(4)}.
          </p>
        </Card>
      )}

      <div className="grid gap-6 md:grid-cols-2">
        <Card>
          <CardHeader title="Observed CPCB AQI" description="Indian CPCB scale (0-500). Latest station reading." />
          {aq.observed.available && aq.observed.record ? (
            <div className="space-y-2 text-sm">
              <p className="font-medium text-ink">{aq.observed.record.station_name}</p>
              <p className="text-muted">AQI: {formatNumber(aq.observed.record.cpcb_aqi, 0)} · Status: {aq.observed.effective_status}</p>
              <p className="text-muted">Distance: {formatNumber(aq.observed.record.station_distance_km)} km · Age: {formatNumber(aq.observed.data_age_minutes, 0)} min</p>
              <p className="text-muted">Station: {aq.observed.record.station_id ?? "city match"} · {aq.observed.record.city ?? ""}</p>
              <p className="text-muted">Source: {aq.observed.record.source} ({aq.observed.record.source_type})</p>
              <p className="text-muted">Observed at: {formatDate(aq.observed.record.observed_at)}</p>
              {Object.keys(aq.observed.record.pollutant_subindices).length > 0 && (
                <div className="mt-2">
                  <p className="text-xs font-medium uppercase tracking-wide text-muted">Sub-indices</p>
                  <ul className="text-xs text-muted">
                    {Object.entries(aq.observed.record.pollutant_subindices).map(([k, v]) => (
                      <li key={k}>{k}: {formatNumber(v, 0)}</li>
                    ))}
                  </ul>
                </div>
              )}
              {aq.observed.record.is_mock && <p className="text-xs text-warn">Synthetic mock observation; not a real CPCB reading.</p>}
              {aq.observed.warnings.length > 0 && (
                <ul className="list-disc pl-5 text-xs text-muted">
                  {aq.observed.warnings.map((w) => <li key={w}>{w}</li>)}
                </ul>
              )}
            </div>
          ) : (
            <EmptyState title="No observed data" description={aq.observed.note || "Observed data unavailable."} icon={<Cloud className="h-8 w-8" />} />
          )}
        </Card>
        <Card>
          <CardHeader title="Modelled forecast" description="Regional Open-Meteo output. Not a ground-level measurement." />
          <p className="text-sm text-muted">
            {aq.forecast.available
              ? `${aq.forecast.slot_count} hourly slots · status ${aq.forecast.effective_status} · ${aq.forecast.is_stale ? "stale" : "fresh"}`
              : "Forecast unavailable."}
          </p>
          <p className="mt-2 text-xs text-muted">
            Source: {aq.forecast.source} · fetched {formatDate(aq.forecast.fetched_at)} · {aq.forecast.returned_hours} hours
          </p>
          {aq.forecast.warnings.length > 0 && (
            <ul className="mt-2 list-disc pl-5 text-xs text-muted">
              {aq.forecast.warnings.map((w) => <li key={w}>{w}</li>)}
            </ul>
          )}
          {aq.notes.length > 0 && (
            <ul className="mt-3 list-disc pl-5 text-xs text-muted">
              {aq.notes.map((n) => <li key={n}>{n}</li>)}
            </ul>
          )}
        </Card>
      </div>

      <Card>
        <CardHeader title="Ground intelligence" description="Comparative planning score from the backend." />
        {score ? (
          <div className="space-y-3">
            <div className="flex items-center gap-3">
              <p className="text-2xl font-bold tabular text-ink">{formatNumber(score.score)}</p>
              <Badge tone={confidenceTone(score.confidence.confidence_level)}>{score.confidence.confidence_level}</Badge>
            </div>
            <p className="text-sm text-muted">{score.explanation}</p>
            <p className="text-xs text-muted">Observed AQI: {score.observed_aqi != null ? formatNumber(score.observed_aqi, 0) : "unavailable"}</p>
            <p className="text-xs text-muted">Forecast score: {score.forecast_score != null ? formatNumber(score.forecast_score) : "unavailable"}</p>
            <p className="text-xs text-muted">Station distance: {score.station_distance_km != null ? `${formatNumber(score.station_distance_km)} km` : "unavailable"}</p>
            {score.limitations.length > 0 && (
              <ul className="list-disc pl-5 text-xs text-muted">
                {score.limitations.map((l) => <li key={l}>{l}</li>)}
              </ul>
            )}
          </div>
        ) : (
          <EmptyState title="Ground intelligence unavailable" description="No comparative score is available for this ground." />
        )}
      </Card>

      <Card>
        <CardHeader title="Practice intelligence preview" description="Best available practice windows." />
        {pw.available && pw.best_windows.length > 0 ? (
          <div className="space-y-3">
            <ul className="space-y-2 text-sm">
              {pw.best_windows.map((w) => (
                <li key={w.window_id} className="border-b border-line pb-2 last:border-0">
                  <p className="font-medium text-ink">{formatDate(w.start)} to {formatDate(w.end)}</p>
                  <p className="text-xs text-muted">
                    Score {formatNumber(w.score)} · {w.hourly_slot_count} hours ·{" "}
                    <Badge tone={confidenceTone(w.confidence.confidence_level)}>{w.confidence.confidence_level}</Badge>
                  </p>
                </li>
              ))}
            </ul>
            {pw.confidence.limitations.length > 0 && (
              <ul className="list-disc pl-5 text-xs text-muted">
                {pw.confidence.limitations.map((l) => <li key={l}>{l}</li>)}
              </ul>
            )}
          </div>
        ) : (
          <p className="text-sm text-muted">No practice windows available.</p>
        )}
        <div className="mt-4">
          <Link to={`/practice-windows?ground=${ground.ground_id}`} className="text-sm font-medium text-accent hover:underline">
            Explore practice windows
          </Link>
        </div>
      </Card>

      <Card>
        <CardHeader title="Actions" description="Next steps." />
        <div className="flex flex-wrap items-center gap-3">
          <Link to="/compare" className="text-sm font-medium text-accent hover:underline">Compare this ground</Link>
          <Link to={`/air-quality?ground=${ground.ground_id}`} className="text-sm font-medium text-accent hover:underline">View air quality</Link>
          <Link to="/grounds" className="text-sm font-medium text-muted hover:text-ink">Back to grounds</Link>
        </div>
      </Card>
    </div>
  );
}
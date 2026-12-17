/* oxlint-disable */
import { useParams, Link } from "react-router-dom";
import { Cloud, RefreshCw } from "lucide-react";
import { Card, CardHeader } from "../components/ui/Card";
import { EmptyState } from "../components/ui/EmptyState";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { Alert } from "../components/ui/Alert";
import { LoadingState } from "../components/ui/LoadingState";
import { HistoricalConditionsSection } from "../components/historical/HistoricalConditionsSection";
import { fetchGround, fetchAirQuality, fetchPracticeWindows, fetchGrounds, fetchCompare } from "../api";
import { useAsync } from "../hooks/useAsync";
import { formatNumber, formatDate, confidenceTone, confidenceLabel } from "../utils/format";
import type { Ground, GroundScore, AirQualityResponse, PracticeWindowsResult } from "../types";

interface GroundDetailData {
  ground: Ground;
  airQuality: AirQualityResponse | null;
  airQualityError: string | null;
  practice: PracticeWindowsResult | null;
  practiceError: string | null;
  score: GroundScore | null;
  scoreError: string | null;
  meta: { data_mode: string } | null;
}

function errorMessage(err: unknown, fallback: string): string {
  return err instanceof Error ? err.message : fallback;
}

export function GroundDetailPage() {
  const { groundId } = useParams();
  const id = groundId ?? "";

  const { data, loading, error, reload } = useAsync(async (): Promise<GroundDetailData> => {
    const groundRes = await fetchGround(id);
    const [aqResult, practiceResult, groundsResult] = await Promise.allSettled([
      fetchAirQuality(id, 24),
      fetchPracticeWindows(id, { hours: 24, windowHours: 3, limit: 5 }),
      fetchGrounds(),
    ]);

    let score: GroundScore | null = null;
    let scoreError: string | null = null;
    if (groundsResult.status === "fulfilled") {
      const ids = groundsResult.value.data.grounds.map((g) => g.ground_id).slice(0, 10);
      if (ids.length >= 2) {
        try {
          const compareRes = await fetchCompare(ids);
          score = compareRes.data.grounds.find((s) => s.ground_id === id) ?? null;
        } catch (err) {
          scoreError = errorMessage(err, "Comparison unavailable");
        }
      }
    } else {
      scoreError = errorMessage(groundsResult.reason, "Grounds list unavailable");
    }

    const meta =
      aqResult.status === "fulfilled"
        ? aqResult.value.meta
        : practiceResult.status === "fulfilled"
          ? practiceResult.value.meta
          : groundRes.meta;

    return {
      ground: groundRes.data,
      airQuality: aqResult.status === "fulfilled" ? aqResult.value.data : null,
      airQualityError:
        aqResult.status === "rejected" ? errorMessage(aqResult.reason, "Air quality unavailable") : null,
      practice: practiceResult.status === "fulfilled" ? practiceResult.value.data : null,
      practiceError:
        practiceResult.status === "rejected"
          ? errorMessage(practiceResult.reason, "Practice windows unavailable")
          : null,
      score,
      scoreError,
      meta,
    };
  }, [id]);

  if (!id) {
    return (
      <div className="space-y-6">
        <h1 className="font-display text-2xl text-ink">Ground not found</h1>
        <EmptyState headingLevel={2} title="Missing ground id" description="No ground id was provided." />
        <Link to="/grounds" className="text-sm font-medium text-accent hover:underline">Back to grounds</Link>
      </div>
    );
  }

  if (loading) {
    return (
      <div className="space-y-6" role="status" aria-live="polite">
        <h1 className="font-display text-2xl text-ink">Loading ground...</h1>
        <LoadingState message="Loading ground details, air quality, and practice windows..." className="sr-only" />
        <div className="grid gap-4 md:grid-cols-2" aria-hidden="true">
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
        <EmptyState
          headingLevel={2}
          title="Request failed"
          description={error.message}
          icon={<RefreshCw className="h-8 w-8" aria-hidden="true" />}
          action={
            <Button type="button" variant="secondary" onClick={reload}>
              Retry ground
            </Button>
          }
        />
        <Link to="/grounds" className="text-sm font-medium text-accent hover:underline">Back to grounds</Link>
      </div>
    );
  }

  const ground = data!.ground;
  const aq = data!.airQuality;
  const aqError = data!.airQualityError;
  const pw = data!.practice;
  const practiceError = data!.practiceError;
  const score = data!.score;
  const scoreError = data!.scoreError;
  const dataMode = data!.meta?.data_mode ?? null;
  const forecastStale = Boolean(aq?.forecast.available && aq.forecast.is_stale);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <h1 className="break-anywhere font-display text-2xl text-ink">{ground.ground_name}</h1>
          <p className="break-anywhere mt-1 text-sm text-muted">{ground.ground_id}</p>
          {dataMode && <p className="mt-1 text-xs text-muted">Data mode: {dataMode}</p>}
        </div>
        <Badge tone="info">{ground.city}</Badge>
      </div>

      {forecastStale && aq && (
        <Alert tone="warn" title="Modelled forecast is stale">
          The forecast was fetched {formatDate(aq.forecast.fetched_at)} and is marked stale. Forecast-based planning
          indicators may be less reliable until fresher data is available.
        </Alert>
      )}

      {aqError && (
        <Alert tone="warn" title="Air quality unavailable">
          {aqError}. Ground overview and other available sections are still shown.
        </Alert>
      )}

      {practiceError && (
        <Alert tone="warn" title="Practice windows unavailable">
          {practiceError}. Ground overview and other available sections are still shown.
        </Alert>
      )}

      {scoreError && (
        <Alert tone="warn" title="Comparison unavailable">
          {scoreError}. Ground overview and other available sections are still shown.
        </Alert>
      )}

      <Card className="min-w-0">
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
            <dd className="mt-1 break-anywhere text-sm text-ink">{ground.nearest_monitoring_station_id ?? "Match by city"}</dd>
          </div>
        </dl>
      </Card>

      {Number.isFinite(ground.latitude) && Number.isFinite(ground.longitude) && (
        <Card className="min-w-0">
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
        <Card className="min-w-0">
          <CardHeader title="Observed CPCB AQI" description="Indian CPCB scale (0-500). Latest station reading." />
          {aq?.observed.available && aq.observed.record ? (
            <div className="space-y-2 text-sm">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="break-anywhere font-medium text-ink">{aq.observed.record.station_name}</p>
                <Badge tone={aq.observed.effective_status === "fresh" ? "success" : "warn"}>
                  Observed: {aq.observed.effective_status}
                </Badge>
              </div>
              <p className="text-muted">AQI: {formatNumber(aq.observed.record.cpcb_aqi, 0)} · Status: {aq.observed.effective_status}</p>
              <p className="text-muted">Distance: {formatNumber(aq.observed.record.station_distance_km)} km · Age: {formatNumber(aq.observed.data_age_minutes, 0)} min</p>
              <p className="text-muted">Station: {aq.observed.record.station_id ?? "city match"} · {aq.observed.record.city ?? ""}</p>
              <p className="break-anywhere text-muted">Source: {aq.observed.record.source} ({aq.observed.record.source_type})</p>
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
          ) : aq ? (
            <EmptyState
              title="No observed data"
              description={aq.observed.note || "Observed data unavailable."}
              icon={<Cloud className="h-8 w-8" aria-hidden="true" />}
            />
          ) : (
            <p className="text-sm text-muted">
              {aqError ? "Observed CPCB AQI could not be loaded." : "Observed data unavailable."}
            </p>
          )}
        </Card>
        <Card className="min-w-0">
          <CardHeader title="Modelled forecast" description="Regional Open-Meteo output. Not a ground-level measurement." />
          {aq ? (
            <>
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone={!aq.forecast.available ? "danger" : forecastStale ? "warn" : "success"}>
                  {!aq.forecast.available ? "No usable forecast" : forecastStale ? "Stale forecast" : "Fresh forecast"}
                </Badge>
                {aq.forecast.available && (
                  <span className="text-xs text-muted">
                    {formatNumber(aq.forecast.data_age_minutes, 0)} min old
                  </span>
                )}
              </div>
              <p className="mt-2 text-sm text-muted">
                {aq.forecast.available
                  ? `${aq.forecast.slot_count} hourly slots · status ${aq.forecast.effective_status} · ${aq.forecast.is_stale ? "stale" : "fresh"}`
                  : "Forecast unavailable."}
              </p>
              <p className="break-anywhere mt-2 text-xs text-muted">
                Source: {aq.forecast.source} · fetched {formatDate(aq.forecast.fetched_at)} · {aq.forecast.returned_hours} hours
              </p>
              {aq.forecast.warnings.length > 0 && (
                <ul className="mt-2 list-disc pl-5 text-xs text-muted">
                  {aq.forecast.warnings.map((w) => (
                    <li key={w}>{w}</li>
                  ))}
                </ul>
              )}
              {aq.notes.length > 0 && (
                <ul className="mt-3 list-disc pl-5 text-xs text-muted">
                  {aq.notes.map((n) => (
                    <li key={n}>{n}</li>
                  ))}
                </ul>
              )}
            </>
          ) : (
            <p className="text-sm text-muted">
              {aqError ? "Modelled forecast could not be loaded." : "Modelled forecast unavailable."}
            </p>
          )}
        </Card>
      </div>

      <HistoricalConditionsSection groundId={ground.ground_id} />

      <Card className="min-w-0">
        <CardHeader title="Ground intelligence" description="Comparative planning score from the backend." />
        {score ? (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center gap-3">
              <p className="text-2xl font-bold tabular text-ink">{score.score != null ? formatNumber(score.score) : "Not available"}</p>
              <Badge tone={confidenceTone(score.confidence.confidence_level)}>
                Confidence: {confidenceLabel(score.confidence.confidence_level)}
              </Badge>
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
            <p className="text-xs text-muted">
              The Ground Intelligence Score is deterministic, rule-based comparative scoring — not a trained ML model
              and not a medical safety rating.
            </p>
          </div>
        ) : scoreError ? (
          <p className="text-sm text-muted">Ground intelligence could not be loaded. No score was invented.</p>
        ) : (
          <EmptyState title="Ground intelligence unavailable" description="No comparative score is available for this ground." />
        )}
      </Card>

      <Card className="min-w-0">
        <CardHeader title="Practice intelligence preview" description="Best available practice windows." />
        {practiceError ? (
          <p className="text-sm text-muted">Practice windows could not be loaded. No windows were invented.</p>
        ) : pw && pw.available && pw.best_windows.length > 0 ? (
          <div className="space-y-3">
            <ul className="space-y-2 text-sm">
              {pw.best_windows.map((w) => (
                <li key={w.window_id} className="border-b border-line pb-2 last:border-0">
                  <p className="font-medium text-ink">{formatDate(w.start)} to {formatDate(w.end)}</p>
                  <p className="text-xs text-muted">
                    Score {formatNumber(w.score)} · {w.hourly_slot_count} hours ·{" "}
                    <Badge tone={confidenceTone(w.confidence.confidence_level)}>
                      {confidenceLabel(w.confidence.confidence_level)}
                    </Badge>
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

      <Card className="min-w-0">
        <CardHeader title="Actions" description="Next steps." />
        <div className="flex flex-wrap items-center gap-3">
          <Link
            to={`/compare?grounds=${ground.ground_id}`}
            className="rounded-sm text-sm font-medium text-accent hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
          >
            Compare this ground
          </Link>
          <Link
            to={`/air-quality?ground=${ground.ground_id}`}
            className="rounded-sm text-sm font-medium text-accent hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
          >
            View air quality
          </Link>
          <a
            href="#historical-conditions"
            className="rounded-sm text-sm font-medium text-accent hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
          >
            View historical conditions
          </a>
          <Link
            to="/grounds"
            className="rounded-sm text-sm font-medium text-muted hover:text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
          >
            Back to grounds
          </Link>
        </div>
      </Card>
    </div>
  );
}

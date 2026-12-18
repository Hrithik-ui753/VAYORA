/* oxlint-disable */
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, RefreshCw, Target } from "lucide-react";
import { Bar, BarChart, CartesianGrid, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Card, CardHeader } from "../components/ui/Card";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { EmptyState } from "../components/ui/EmptyState";
import { Alert } from "../components/ui/Alert";
import { LoadingState } from "../components/ui/LoadingState";
import {
  fetchGrounds,
  fetchRecommendations,
  fetchCompare,
  fetchPracticeWindows,
  fetchAirQuality,
  fetchHealth,
} from "../api";
import { useAuth } from "../auth";
import type {
  AirQualityResponse,
  CityRecommendationsResult,
  GroundComparisonResult,
  GroundScore,
  HealthResult,
  PracticeWindowsResult,
} from "../types";
import { useAsync } from "../hooks/useAsync";
import {
  confidenceLabel,
  confidenceTone,
  formatDate,
  formatIst,
  formatNumber,
} from "../utils/format";

interface DashboardData {
  city: string;
  grounds: { ground_id: string; ground_name: string; city: string }[];
  recommendations: CityRecommendationsResult | null;
  recommendationError: string | null;
  comparison: GroundComparisonResult | null;
  comparisonError: string | null;
  practice: PracticeWindowsResult | null;
  practiceError: string | null;
  airQuality: AirQualityResponse | null;
  airQualityError: string | null;
  meta: { data_mode: string } | null;
}

// KPI cards are deliberately subdued: the primary visual focus is the best
// practice opportunity, not a row of competing large-value KPIs.
const kpiCardClass = "relative flex min-w-0 flex-col";

export function DashboardPage() {
  const auth = useAuth();
  const [now, setNow] = useState(new Date());

  const { data, loading, error, reload } = useAsync(async (): Promise<DashboardData> => {
    const groundsRes = await fetchGrounds();
    const grounds = groundsRes.data.grounds;
    const city = grounds[0]?.city ?? "";
    const topGroundId = grounds[0]?.ground_id ?? null;

    let recommendations: CityRecommendationsResult | null = null;
    let recommendationError: string | null = null;
    let meta: { data_mode: string } | null = groundsRes.meta;
    if (city) {
      try {
        const recRes = await fetchRecommendations(city);
        recommendations = recRes.data;
        meta = recRes.meta;
      } catch (e) {
        recommendationError = e instanceof Error ? e.message : "Recommendations unavailable";
      }
    }

    const topId = recommendations?.grounds?.[0]?.ground_id ?? topGroundId;
    const ids = grounds.map((g) => g.ground_id).slice(0, 10);

    const [compareSettled, practiceSettled, airSettled] = await Promise.allSettled([
      ids.length >= 2 ? fetchCompare(ids) : Promise.resolve(null),
      topId ? fetchPracticeWindows(topId, { hours: 24, windowHours: 3, limit: 5 }) : Promise.resolve(null),
      topId ? fetchAirQuality(topId, 24) : Promise.resolve(null),
    ]);

    let comparison: GroundComparisonResult | null = null;
    let comparisonError: string | null = null;
    if (compareSettled.status === "fulfilled") {
      comparison = (compareSettled.value as any)?.data ?? null;
    } else {
      comparisonError = compareSettled.reason instanceof Error ? compareSettled.reason.message : "Comparison unavailable";
    }

    let practice: PracticeWindowsResult | null = null;
    let practiceError: string | null = null;
    if (practiceSettled.status === "fulfilled") {
      practice = (practiceSettled.value as any)?.data ?? null;
    } else {
      practiceError = practiceSettled.reason instanceof Error ? practiceSettled.reason.message : "Practice windows unavailable";
    }

    let airQuality: AirQualityResponse | null = null;
    let airQualityError: string | null = null;
    if (airSettled.status === "fulfilled") {
      airQuality = (airSettled.value as any)?.data ?? null;
    } else {
      airQualityError = airSettled.reason instanceof Error ? airSettled.reason.message : "Air quality unavailable";
    }

    return {
      city,
      grounds: grounds.map((g) => ({ ground_id: g.ground_id, ground_name: g.ground_name, city: g.city })),
      recommendations,
      recommendationError,
      comparison,
      comparisonError,
      practice,
      practiceError,
      airQuality,
      airQualityError,
      meta,
    };
  }, []);

  const [health, setHealth] = useState<HealthResult | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);
  const [healthLoading, setHealthLoading] = useState(true);
  const [lastHealthCheck, setLastHealthCheck] = useState<string | null>(null);

  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), 60000);
    return () => clearInterval(timer);
  }, []);

  useEffect(() => {
    let active = true;
    const check = async () => {
      try {
        const res = await fetchHealth();
        if (!active) return;
        setHealth(res.data);
        setHealthError(null);
        setLastHealthCheck(new Date().toISOString());
      } catch (e) {
        if (!active) return;
        setHealth(null);
        setHealthError(e instanceof Error ? e.message : "Backend unavailable");
      } finally {
        if (active) setHealthLoading(false);
      }
    };
    void check();
    const id = setInterval(check, 30000);
    return () => {
      active = false;
      clearInterval(id);
    };
  }, []);

  const city = data?.city ?? "";
  const grounds = data?.grounds ?? [];
  const recs = data?.recommendations ?? null;
  const comparison = data?.comparison ?? null;
  const practice = data?.practice ?? null;
  const airQuality = data?.airQuality ?? null;
  const dataMode = data?.meta?.data_mode ?? health?.data_mode ?? null;

  const scoreSource = useMemo<GroundScore[]>(() => {
    if (comparison?.grounds?.length) return comparison.grounds;
    return (recs?.grounds ?? []).map((r) => ({
      ground_id: r.ground_id,
      ground_name: r.ground_name,
      city,
      score: r.score,
      rank: r.rank,
      available: r.available,
      forecast_only: r.forecast_only,
      pollutants_considered: [],
      data_freshness: {},
      observed_aqi: null,
      observed_scale: null,
      forecast_score: null,
      station_distance_km: null,
      weights_used: {},
      component_scores: {},
      source_information: [],
      explanation: r.explanation,
      limitations: r.limitations,
      confidence: r.confidence,
    }));
  }, [comparison, recs, city]);

  const chartData = useMemo(
    () =>
      scoreSource
        .filter((s) => s.available !== false && s.score !== null)
        .map((s) => ({
          name: s.ground_name,
          score: s.score,
        })),
    [scoreSource]
  );

  const topScore = useMemo(() => {
    if (scoreSource.length === 0) return null;
    return scoreSource.reduce((best, current) =>
      (current.score ?? -Infinity) > (best.score ?? -Infinity) ? current : best
    );
  }, [scoreSource]);

  const bestWindow = useMemo(() => {
    if (practice?.best_windows?.length) return practice.best_windows[0];
    return recs?.grounds?.[0]?.best_window ?? null;
  }, [practice, recs]);

  const timelineValues = useMemo(() => {
    const slots = [...(practice?.hourly_ranking ?? [])].sort(
      (a, b) => new Date(a.forecast_at).getTime() - new Date(b.forecast_at).getTime()
    );
    return slots;
  }, [practice]);

  const lowConfidenceSlotCount = useMemo(
    () =>
      timelineValues.filter((slot) => slot.is_low_confidence || slot.pollutants_missing?.length > 0)
        .length,
    [timelineValues]
  );

  const groundCityMap = useMemo(() => {
    const map = new Map<string, string>();
    grounds.forEach((g) => map.set(g.ground_id, g.city));
    return map;
  }, [grounds]);

  const selectedRecommendation = recs?.grounds?.[0] ?? null;
  const focusGroundName =
    airQuality?.ground.ground_name ??
    practice?.ground_name ??
    selectedRecommendation?.ground_name ??
    topScore?.ground_name ??
    grounds[0]?.ground_name ??
    null;
  const focusGroundId =
    airQuality?.ground.ground_id ??
    practice?.ground_id ??
    selectedRecommendation?.ground_id ??
    topScore?.ground_id ??
    grounds[0]?.ground_id ??
    null;
  const topScoreAvailable = Boolean(topScore && topScore.score !== null && topScore.available !== false);
  const observedAvailable = Boolean(airQuality?.observed.available && airQuality.observed.record);
  const forecastAvailable = Boolean(airQuality?.forecast.available);
  const forecastStale = Boolean(forecastAvailable && airQuality?.forecast.is_stale);
  const airQualityHref = focusGroundId ? `/air-quality?ground=${focusGroundId}` : "/air-quality";
  const practiceHref = practice?.ground_id
    ? `/practice-windows?ground=${practice.ground_id}`
    : focusGroundId
      ? `/practice-windows?ground=${focusGroundId}`
      : "/practice-windows";
  const sessionLabel = auth.isAuthenticated ? "Signed in" : auth.isRequired ? "Sign in required" : "Local mode";

  if (loading) {
    return (
      <div className="space-y-6" role="status" aria-live="polite">
        <span className="sr-only">Loading dashboard...</span>
        <h1 className="font-display text-3xl text-ink">Dashboard</h1>
        <div className="grid gap-4 md:grid-cols-2" aria-hidden="true">
          {Array.from({ length: 4 }).map((_, i) => (
            <div key={i} className="h-28 animate-pulse rounded-lg border border-line bg-panel" />
          ))}
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="space-y-6">
        <h1 className="font-display text-3xl text-ink">Dashboard</h1>
        <EmptyState
          headingLevel={2}
          title="Unable to load dashboard"
          description={error.message}
          icon={<RefreshCw className="h-8 w-8" aria-hidden="true" />}
          action={
            <Button type="button" variant="secondary" onClick={reload}>
              Retry dashboard
            </Button>
          }
        />
      </div>
    );
  }

  if (grounds.length === 0) {
    return (
      <div className="space-y-6">
        <h1 className="font-display text-3xl text-ink">Cricket Practice Command Centre</h1>
        <EmptyState
          headingLevel={2}
          title="No grounds registered yet"
          description="VAYORA needs at least one registered cricket ground before it can show environmental conditions, Ground Intelligence Scores, or practice windows. No city or environmental value has been invented."
          icon={<Target className="h-8 w-8" aria-hidden="true" />}
          action={
            <Link
              to="/grounds"
              className="inline-flex h-10 items-center gap-2 rounded-md border border-line bg-panel px-4 text-sm font-medium text-ink hover:bg-surface focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
            >
              Open grounds
              <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </Link>
          }
        />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h1 className="font-display text-3xl text-ink">Cricket Practice Command Centre</h1>
          <p className="mt-1 max-w-3xl text-sm text-muted">
            Compare registered grounds using observed CPCB AQI, modelled forecasts, and deterministic practice-window
            scores.
          </p>
          <p className="mt-2 text-xs text-muted">
            {city ? `${city} · ` : ""}IST {formatIst(now.toISOString())} · Data mode: {dataMode ?? "unknown"} ·
            Session: {sessionLabel}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone="info">{grounds.length} grounds</Badge>
          <Link
            to="/compare"
            className="inline-flex h-10 items-center gap-2 rounded-md border border-line bg-panel px-3 text-sm font-medium text-ink hover:bg-surface focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
          >
            Compare grounds
          </Link>
          <Link
            to="/practice-sessions"
            className="inline-flex h-10 items-center gap-2 rounded-md border border-transparent bg-accent px-3 text-sm font-medium text-white hover:bg-ink-soft focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
          >
            Plan practice session
            <ArrowRight className="h-4 w-4" aria-hidden="true" />
          </Link>
        </div>
      </div>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4" data-emphasis="secondary" aria-label="Secondary KPI summary">
        <Card padding="sm" className={kpiCardClass}>
          <p className="text-xs font-medium uppercase tracking-wide text-muted">Ground Intelligence Score</p>
          {topScoreAvailable && topScore ? (
            <>
              <p className="mt-2 text-xl font-semibold tabular text-ink-soft">
                {formatNumber(topScore.score)}
                <span className="text-sm font-medium text-muted"> / 100</span>
              </p>
              <p className="break-anywhere text-xs text-muted">{topScore.ground_name}</p>
              <div className="mt-2 flex flex-wrap items-center gap-2">
                <Badge tone={confidenceTone(topScore.confidence.confidence_level)}>
                  Confidence: {confidenceLabel(topScore.confidence.confidence_level)}
                </Badge>
                <span className="text-xs text-muted">
                  {topScore.forecast_only ? "Forecast-only" : "Observed + forecast"}
                </span>
              </div>
              <Link
                to={`/grounds/${topScore.ground_id}`}
                className="mt-2 inline-block rounded-sm text-xs font-medium text-accent hover:underline focus-visible:outline-none after:absolute after:inset-0 after:rounded-lg after:content-['']"
              >
                View details for {topScore.ground_name}
              </Link>
            </>
          ) : (
            <>
              <p className="mt-2 text-xl font-semibold text-ink-soft">Not available</p>
              <p className="text-xs text-muted">No usable data for a comparative score.</p>
              <Link
                to="/grounds"
                className="mt-2 inline-block rounded-sm text-xs font-medium text-accent hover:underline focus-visible:outline-none after:absolute after:inset-0 after:rounded-lg after:content-['']"
              >
                Browse grounds
              </Link>
            </>
          )}
        </Card>

        <Card padding="sm" className={kpiCardClass}>
          <p className="text-xs font-medium uppercase tracking-wide text-muted">Observed CPCB AQI</p>
          <p className="mt-2 text-xl font-semibold tabular text-ink-soft">
            {observedAvailable && airQuality?.observed.record
              ? formatNumber(airQuality.observed.record.cpcb_aqi, 0)
              : "—"}
          </p>
          {observedAvailable && airQuality?.observed.record ? (
            <>
              <p className="break-anywhere text-xs text-muted">
                {airQuality.observed.record.station_name} · {airQuality.observed.effective_status} ·{" "}
                {formatNumber(airQuality.observed.data_age_minutes, 0)} min old
              </p>
              <p className="mt-1 text-xs text-muted">
                Observed {formatDate(airQuality.observed.record.observed_at)} · {airQuality.observed.record.source}
              </p>
            </>
          ) : (
            <p className="text-xs text-muted">
              {airQuality?.observed.note || "No current observed CPCB reading is available."}
            </p>
          )}
          <Link
            to={airQualityHref}
            className="mt-2 inline-block rounded-sm text-xs font-medium text-accent hover:underline focus-visible:outline-none after:absolute after:inset-0 after:rounded-lg after:content-['']"
          >
            {focusGroundName ? `View observed air quality for ${focusGroundName}` : "Open air quality"}
          </Link>
        </Card>

        <Card padding="sm" className={kpiCardClass}>
          <p className="text-xs font-medium uppercase tracking-wide text-muted">Modelled forecast</p>
          <p className="mt-2 text-xl font-semibold text-ink-soft">
            {forecastAvailable && airQuality
              ? `${airQuality.forecast.slot_count} hourly slots`
              : "Unavailable"}
          </p>
          {forecastAvailable && airQuality ? (
            <>
              <div className="mt-1 flex flex-wrap items-center gap-2">
                <Badge tone={forecastStale ? "warn" : "success"}>
                  {forecastStale ? "Stale forecast" : "Fresh forecast"}
                </Badge>
                <span className="text-xs text-muted">
                  {formatNumber(airQuality.forecast.data_age_minutes, 0)} min old
                </span>
              </div>
              <p className="mt-1 break-anywhere text-xs text-muted">
                Source: {airQuality.forecast.source} · fetched {formatDate(airQuality.forecast.fetched_at)}
              </p>
            </>
          ) : (
            <p className="text-xs text-muted">
              {data?.airQualityError ? "Forecast data could not be loaded." : "No forecast data available."}
            </p>
          )}
          <Link
            to={airQualityHref}
            className="mt-2 inline-block rounded-sm text-xs font-medium text-accent hover:underline focus-visible:outline-none after:absolute after:inset-0 after:rounded-lg after:content-['']"
          >
            {focusGroundName ? `View modelled forecast for ${focusGroundName}` : "Open air quality"}
          </Link>
        </Card>

        <Card padding="sm" className={kpiCardClass}>
          <p className="text-xs font-medium uppercase tracking-wide text-muted">Practice opportunities</p>
          <p className="mt-2 text-xl font-semibold tabular text-ink-soft">
            {practice ? practice.best_windows.length : "—"}
          </p>
          <p className="break-anywhere text-xs text-muted">
            {practice
              ? practice.best_windows.length > 0
                ? `Best windows for ${practice.ground_name}`
                : "No usable practice window was found."
              : "Practice windows are not available."}
          </p>
          <Link
            to={practiceHref}
            className="mt-2 inline-block rounded-sm text-xs font-medium text-accent hover:underline focus-visible:outline-none after:absolute after:inset-0 after:rounded-lg after:content-['']"
          >
            {practice?.ground_name ? `Open practice windows for ${practice.ground_name}` : "Open practice windows"}
          </Link>
        </Card>
      </div>

      {(data?.recommendationError ||
        data?.comparisonError ||
        data?.practiceError ||
        data?.airQualityError) && (
        <div className="space-y-2" role="status" aria-live="polite">
          {data.recommendationError && (
            <Alert tone="warn" title="Recommendations unavailable">
              {data.recommendationError}
            </Alert>
          )}
          {data.comparisonError && (
            <Alert tone="warn" title="Comparison unavailable">
              {data.comparisonError}
            </Alert>
          )}
          {data.practiceError && (
            <Alert tone="warn" title="Practice windows unavailable">
              {data.practiceError}
            </Alert>
          )}
          {data.airQualityError && (
            <Alert tone="warn" title="Air quality unavailable">
              {data.airQualityError}
            </Alert>
          )}
        </div>
      )}

      {(focusGroundName || airQuality) && (
        <div className="space-y-2" role="status" aria-live="polite">
          {focusGroundName && (
            <p className="text-xs text-muted">
              Environmental snapshot ground: <span className="font-medium text-ink">{focusGroundName}</span>
              {city ? ` · ${city}` : ""}
            </p>
          )}
          {airQuality && !observedAvailable && (
            <Alert tone="info" title="Observed CPCB AQI unavailable">
              Observed air quality is unavailable for {focusGroundName ?? "this ground"}. Forecast-only planning may be
              shown; missing values are never treated as zero.
            </Alert>
          )}
          {forecastStale && (
            <Alert tone="warn" title="Modelled forecast is stale">
              The forecast was fetched {formatDate(airQuality?.forecast.fetched_at)} and is marked stale. Treat
              recommendations with caution until fresher data is available.
            </Alert>
          )}
          {airQuality && !forecastAvailable && (
            <Alert tone="warn" title="Modelled forecast unavailable">
              No hourly modelled forecast is available for {focusGroundName ?? "this ground"}. Practice windows and
              forecast-based scores may be unavailable.
            </Alert>
          )}
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        <section
          data-primary-focus="best-practice-opportunity"
          aria-labelledby="best-practice-heading"
          className="min-w-0"
        >
          <Card className="min-w-0 shadow-md ring-1 ring-accent/30">
            <CardHeader
              titleId="best-practice-heading"
              title="Best practice opportunity"
              description={
                practice?.ground_name
                  ? `Top ranked window for ${practice.ground_name} from the backend.`
                  : "Top ranked window from the backend."
              }
              action={<Badge tone="success">Primary focus</Badge>}
            />
            {bestWindow ? (
              <div className="space-y-3">
                <div className="rounded-md border-2 border-accent bg-accent-soft/40 p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="text-xs font-medium uppercase tracking-wide text-accent">Best window</p>
                    <Badge tone={confidenceTone(bestWindow.confidence.confidence_level)}>
                      Confidence: {confidenceLabel(bestWindow.confidence.confidence_level)}
                    </Badge>
                  </div>
                  <p className="mt-2 text-lg font-semibold text-ink">
                    {formatDate(bestWindow.start)} to {formatDate(bestWindow.end)}
                  </p>
                  <p className="text-sm text-muted">Duration: {bestWindow.hourly_slot_count} hours</p>
                  <div className="mt-3 grid gap-3 sm:grid-cols-3">
                    <div>
                      <p className="text-xs font-medium uppercase tracking-wide text-muted">Score</p>
                      <p className="mt-1 text-2xl font-bold tabular text-ink">{formatNumber(bestWindow.score)}</p>
                    </div>
                    <div>
                      <p className="text-xs font-medium uppercase tracking-wide text-muted">Rank</p>
                      <p className="mt-1 text-2xl font-bold tabular text-ink">{bestWindow.rank}</p>
                    </div>
                    <div>
                      <p className="text-xs font-medium uppercase tracking-wide text-muted">Confidence score</p>
                      <p className="mt-1 text-2xl font-bold tabular text-ink">
                        {formatNumber(bestWindow.confidence.confidence_score)}
                      </p>
                    </div>
                  </div>
                  <p className="mt-3 text-sm text-muted">{bestWindow.explanation}</p>
                  {bestWindow.warnings?.length > 0 && (
                    <ul className="mt-2 list-disc pl-5 text-xs text-muted">
                      {bestWindow.warnings.map((w: string) => (
                        <li key={w}>{w}</li>
                      ))}
                    </ul>
                  )}
                </div>
                <p className="text-xs text-muted">
                  This is a comparatively better environmental planning window, not a medical safety guarantee.
                </p>
                {practice?.best_windows && practice.best_windows.length > 1 && (
                  <div>
                    <p className="text-xs font-medium uppercase tracking-wide text-muted">Alternative windows</p>
                    <ul className="mt-2 space-y-2 text-sm">
                      {practice.best_windows.slice(1).map((w) => (
                        <li key={w.window_id} className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-2 last:border-0">
                          <span className="text-ink">{formatDate(w.start)} to {formatDate(w.end)}</span>
                          <Badge tone={confidenceTone(w.confidence.confidence_level)}>{formatNumber(w.score)}</Badge>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
                {practice?.limitations && practice.limitations.length > 0 && (
                  <ul className="list-disc pl-5 text-xs text-muted">
                    {practice.limitations.map((l) => (
                      <li key={l}>{l}</li>
                    ))}
                  </ul>
                )}
                <Link
                  to={`/practice-windows?ground=${practice?.ground_id ?? topScore?.ground_id ?? ""}`}
                  className="inline-flex items-center gap-1 py-1 text-sm font-medium text-accent hover:underline"
                >
                  Open full practice windows
                </Link>
              </div>
            ) : (
              <EmptyState
                title="No practice window available"
                description="No usable forecast windows were returned."
                icon={<Target className="h-8 w-8" aria-hidden="true" />}
              />
            )}
          </Card>
        </section>

        <Card className="min-w-0">
          <CardHeader
            title="Practice window timeline"
            description={
              practice?.ground_name
                ? `Chronological hourly suitability for ${practice.ground_name} (times in IST).`
                : "Chronological hourly suitability for the top ground (times in IST)."
            }
          />
          <p className="mb-2 text-xs font-medium text-muted">Hourly suitability unit: /100 · times in IST</p>
          <div className="overflow-x-auto">
            <div
              className="flex h-28 items-end gap-1"
              style={{ minWidth: `${Math.max(320, timelineValues.length * 14)}px` }}
              role="img"
              aria-label={
                timelineValues.length > 0
                  ? `Practice suitability timeline for ${practice?.ground_name ?? "the selected ground"}: ${timelineValues.length} of ${practice?.horizon_hours ?? timelineValues.length} hourly slots shown, ${lowConfidenceSlotCount} low-confidence or incomplete.`
                  : "Practice suitability timeline with no hourly data."
              }
            >
              {timelineValues.length > 0 ? (
                timelineValues.map((slot) => {
                  const low = slot.is_low_confidence;
                  const missing = slot.pollutants_missing?.length > 0;
                  return (
                    <div
                      key={slot.forecast_at}
                      className={`flex-1 rounded-t-sm ${low || missing ? "timeline-warn" : "bg-accent"}`}
                      style={{ height: `${Math.max(2, (slot.score / 100) * 100)}%` }}
                      title={`${formatDate(slot.forecast_at)}: ${Number(slot.score).toFixed(1)}/100${low || missing ? " (low confidence or missing pollutants)" : ""}`}
                    />
                  );
                })
              ) : (
                <p className="text-sm text-muted">No hourly data.</p>
              )}
            </div>
          </div>
          {timelineValues.length > 0 && (
            <>
              <div className="mt-3 flex flex-wrap gap-3 text-xs text-muted">
                <span className="flex items-center gap-1">
                  <span className="h-3 w-3 rounded-sm bg-accent" aria-hidden="true" />
                  Available
                </span>
                <span className="flex items-center gap-1">
                  <span className="h-3 w-3 rounded-sm timeline-warn" aria-hidden="true" />
                  Low confidence or missing pollutants
                </span>
              </div>
              <ul className="sr-only" aria-label="Hourly practice suitability values">
                {timelineValues.map((slot) => (
                  <li key={slot.forecast_at}>
                    {formatDate(slot.forecast_at)}: suitability {Number(slot.score).toFixed(1)} out of 100
                    {slot.is_low_confidence || (slot.pollutants_missing?.length ?? 0) > 0
                      ? ", low confidence or incomplete"
                      : ""}
                  </li>
                ))}
              </ul>
            </>
          )}
          {practice && (
            <p className="mt-2 text-xs text-muted">
              Coverage: {timelineValues.length} of {practice.horizon_hours} hourly slots. Missing values are not shown as zero.
            </p>
          )}
        </Card>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card className="min-w-0">
          <CardHeader title="Ground intelligence shortlist" description="Ranked recommended grounds." />
          {recs?.grounds?.length ? (
            <ul className="space-y-3">
              {recs.grounds.slice(0, 5).map((r) => (
                <li key={r.ground_id} className="flex items-start justify-between gap-3 border-b border-line pb-3 last:border-0 last:pb-0">
                  <div className="min-w-0">
                    <p className="break-anywhere text-sm font-semibold text-ink">{r.ground_name}</p>
                    <p className="text-xs text-muted">
                      {groundCityMap.get(r.ground_id) || city} · {r.available ? "Forecast available" : "Forecast unavailable"} ·{" "}
                      {r.forecast_only ? "Observed not used" : "Observed used"}
                    </p>
                    <Link to={`/grounds/${r.ground_id}`} className="mt-1 inline-block py-0.5 text-xs font-medium text-accent hover:underline">
                      View details
                    </Link>
                  </div>
                  <div className="shrink-0 text-right">
                    <Badge tone={r.available ? confidenceTone(r.confidence.confidence_level) : "neutral"}>
                      {r.available ? formatNumber(r.score) : "Not ranked"}
                    </Badge>
                    <p className="mt-1 text-xs text-muted">
                      {r.confidence ? `Confidence: ${confidenceLabel(r.confidence.confidence_level)}` : "Confidence unavailable"}
                    </p>
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted">No recommended grounds available.</p>
          )}
          <div className="mt-4 flex flex-wrap items-center gap-4">
            <Link to="/grounds" className="py-1 text-sm font-medium text-accent hover:underline">
              Explore all grounds
            </Link>
            <Link to="/compare" className="py-1 text-sm font-medium text-accent hover:underline">
              Compare grounds
            </Link>
          </div>
        </Card>

        <Card className="min-w-0">
          <CardHeader title="Quick actions" description="Shortcuts to VAYORA features." />
          <div className="grid gap-2 sm:grid-cols-2">
            {[
              { to: "/grounds", label: "Explore grounds" },
              { to: "/compare", label: "Compare grounds" },
              { to: "/air-quality", label: "View air quality" },
              { to: "/practice-windows", label: "Find practice windows" },
              { to: "/recommendations", label: "View recommendations" },
              { to: "/practice-sessions", label: "Plan practice session" },
              { to: "/notifications", label: "Configure notifications" },
            ].map((action) => (
              <Link
                key={action.to}
                to={action.to}
                className="flex min-h-10 items-center rounded-md border border-line bg-panel px-3 py-2 text-sm font-medium text-ink hover:bg-surface focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
              >
                {action.label}
              </Link>
            ))}
          </div>
          <p className="mt-3 text-xs text-muted">
            Notification preferences are managed on the Notifications page. SNS email subscriptions may require
            recipient confirmation before delivery starts.
          </p>
        </Card>
      </div>

      <Card className="min-w-0">
        <CardHeader title="Ground ranking" description="Comparative planning scores." />
        <p className="mb-2 text-xs font-medium text-muted">Ground score unit: /100 · comparative planning indicator</p>
        {chartData.length > 0 ? (
          <div className="overflow-x-auto">
            <div
              className="h-64 min-w-[320px]"
              role="img"
              aria-label={`Bar chart comparing Ground Intelligence Scores for ${chartData.length} grounds. Scores are comparative planning indicators, not medical safety ratings.`}
            >
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chartData} margin={{ top: 16, right: 8, left: 0, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#d9dde3" />
                  <XAxis dataKey="name" tick={{ fontSize: 11 }} />
                  <YAxis
                    domain={[0, 100]}
                    tick={{ fontSize: 11 }}
                    label={{ value: "/100", angle: -90, position: "insideLeft", fontSize: 10 }}
                  />
                  <Tooltip cursor={{ fill: "#f6f7f9" }} />
                  <Bar dataKey="score" fill="#1f7a4d" radius={[4, 4, 0, 0]} unit=" / 100">
                    <LabelList dataKey="score" position="top" fontSize={10} fill="#0b1220" />
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
        ) : (
          <EmptyState title="No ranking data" description="No grounds available to compare." />
        )}
        {scoreSource.length > 0 && (
          <ul className="sr-only" aria-label="Ground Intelligence Score values">
            {scoreSource.map((s) => (
              <li key={s.ground_id}>
                {s.ground_name}:{" "}
                {s.available !== false && s.score !== null
                  ? `${formatNumber(s.score)} out of 100`
                  : "score unavailable"}
              </li>
            ))}
          </ul>
        )}
        <p className="mt-2 text-xs text-muted">Scores compare grounds within this set. They are not medical safety ratings.</p>
      </Card>

      <Card className="min-w-0">
        <CardHeader
          title="Data freshness and system status"
          description="Source, timestamp, backend health, and known limits."
        />
        <div className="grid gap-6 md:grid-cols-2">
          <ul className="space-y-2 text-sm text-muted">
            <li>Observed CPCB AQI uses the Indian CPCB scale and comes from monitoring stations. It is shown separately from modelled forecasts.</li>
            <li>Forecast values are modelled Open-Meteo estimates and may not represent the exact ground.</li>
            <li>Observed and forecast values are never mixed. Missing values stay null and are never set to zero.</li>
            <li>Confidence comes from backend metadata such as sources, freshness, coverage, completeness, and reliability. It is a heuristic indicator, not a statistical probability.</li>
            <li>The Ground Intelligence Score is deterministic, rule-based comparative scoring — not a trained ML model and not a medical safety rating.</li>
            {airQuality?.observed.available && airQuality.observed.record && (
              <li>
                Observed reading: {airQuality.observed.record.station_name}, observed{" "}
                {formatDate(airQuality.observed.record.observed_at)} ({formatNumber(airQuality.observed.data_age_minutes, 0)} minutes old).
              </li>
            )}
            {forecastAvailable && airQuality && (
              <li>
                Modelled forecast provider: {airQuality.forecast.source}, fetched {formatDate(airQuality.forecast.fetched_at)} (
                {forecastStale ? "stale" : "fresh"}).
              </li>
            )}
            {health && lastHealthCheck && <li>Backend checked: {formatIst(lastHealthCheck)}.</li>}
          </ul>
          <div className="min-w-0">
            <h3 className="text-sm font-semibold text-ink">Backend connection</h3>
            <p className="mt-1 text-xs text-muted">Health check every 30 seconds. Backend availability is separate from environmental data freshness.</p>
            <div className="mt-3">
              {healthLoading ? (
                <LoadingState message="Checking backend..." />
              ) : healthError ? (
                <div className="text-sm text-danger" role="alert">
                  <p className="font-medium">Backend unavailable</p>
                  <p className="text-muted">{healthError}</p>
                </div>
              ) : health ? (
                <dl className="grid gap-3 text-sm sm:grid-cols-2">
                  <div>
                    <dt className="text-xs font-medium uppercase tracking-wide text-muted">Status</dt>
                    <dd className="mt-1 text-ink">{health.status}</dd>
                  </div>
                  <div>
                    <dt className="text-xs font-medium uppercase tracking-wide text-muted">Data mode</dt>
                    <dd className="mt-1 text-ink">{health.data_mode} ({health.mock_mode ? "mock" : "live"})</dd>
                  </div>
                  <div>
                    <dt className="text-xs font-medium uppercase tracking-wide text-muted">Last successful check</dt>
                    <dd className="mt-1 text-ink">{lastHealthCheck ? formatIst(lastHealthCheck) : "—"}</dd>
                  </div>
                  <div>
                    <dt className="text-xs font-medium uppercase tracking-wide text-muted">Forecast provider</dt>
                    <dd className="mt-1 text-ink">{health.forecast_provider}</dd>
                  </div>
                </dl>
              ) : (
                <p className="text-sm text-muted">No health data.</p>
              )}
            </div>
          </div>
        </div>
      </Card>
    </div>
  );
}

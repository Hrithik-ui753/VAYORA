/* oxlint-disable */
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { RefreshCw, Target } from "lucide-react";
import { Bar, BarChart, CartesianGrid, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Card, CardHeader } from "../components/ui/Card";
import { Badge } from "../components/ui/Badge";
import { EmptyState } from "../components/ui/EmptyState";
import {
  fetchGrounds,
  fetchRecommendations,
  fetchCompare,
  fetchPracticeWindows,
  fetchAirQuality,
  fetchHealth,
} from "../api";
import { useAuth } from "../auth";
import type { AirQualityResponse, HealthResult, PracticeWindowsResult } from "../types";
import { useAsync } from "../hooks/useAsync";
import { formatNumber, formatDate, confidenceTone } from "../utils/format";

interface DashboardData {
  city: string;
  grounds: { ground_id: string; ground_name: string; city: string }[];
  recommendations: ReturnType<typeof Object> | null;
  recommendationError: string | null;
  comparison: any | null;
  comparisonError: string | null;
  practice: PracticeWindowsResult | null;
  practiceError: string | null;
  airQuality: AirQualityResponse | null;
  airQualityError: string | null;
  meta: { data_mode: string } | null;
}

export function DashboardPage() {
  const auth = useAuth();
  const [now, setNow] = useState(new Date());

  const { data, loading, error, reload } = useAsync(async (): Promise<DashboardData> => {
    const groundsRes = await fetchGrounds();
    const grounds = groundsRes.data.grounds;
    const city = grounds[0]?.city ?? "Bengaluru";
    const topGroundId = grounds[0]?.ground_id ?? null;

    let recommendations: any = null;
    let recommendationError: string | null = null;
    let meta: { data_mode: string } | null = groundsRes.meta as any;
    try {
      const recRes = await fetchRecommendations(city);
      recommendations = recRes.data;
      meta = recRes.meta as any;
    } catch (e) {
      recommendationError = e instanceof Error ? e.message : "Recommendations unavailable";
    }

    const topId = recommendations?.grounds?.[0]?.ground_id ?? topGroundId;
    const ids = grounds.map((g) => g.ground_id).slice(0, 10);

    const [compareSettled, practiceSettled, airSettled] = await Promise.allSettled([
      ids.length >= 2 ? fetchCompare(ids) : Promise.resolve(null),
      topId ? fetchPracticeWindows(topId, { hours: 24, windowHours: 3, limit: 5 }) : Promise.resolve(null),
      topId ? fetchAirQuality(topId, 24) : Promise.resolve(null),
    ]);

    let comparison: any = null;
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

  const scoreSource = useMemo(() => {
    if (comparison?.grounds?.length) return comparison.grounds;
    return (recs?.grounds ?? []).map((r: any) => ({
      ground_id: r.ground_id,
      ground_name: r.ground_name,
      city,
      score: r.score,
      rank: r.rank,
      available: r.available,
      forecast_only: r.forecast_only,
      pollutants_considered: [] as string[],
      data_freshness: {} as Record<string, unknown>,
      observed_aqi: null as number | null,
      observed_scale: null as string | null,
      forecast_score: null as number | null,
      station_distance_km: null as number | null,
      weights_used: {} as Record<string, number>,
      component_scores: {} as Record<string, number | null>,
      source_information: [] as string[],
      explanation: r.explanation,
      limitations: r.limitations,
      confidence: r.confidence,
    }));
  }, [comparison, recs, city]);

  const chartData = useMemo(
    () =>
      scoreSource.map((s: any) => ({
        name: s.ground_name.replace(" (Demo)", "").replace("Sample Turf Ground ", "G"),
        score: s.score,
      })),
    [scoreSource]
  );

  const topScore = useMemo(() => {
    if (scoreSource.length === 0) return null;
    return scoreSource.reduce((best: any, current: any) =>
      (current.score ?? -Infinity) > (best.score ?? -Infinity) ? current : best
    );
  }, [scoreSource]);

  const bestWindow = useMemo(() => {
    if (practice?.best_windows?.length) return practice.best_windows[0];
    return recs?.grounds?.[0]?.best_window ?? null;
  }, [practice, recs]);

  const timelineValues = useMemo(() => {
    const slots = [...(practice?.hourly_ranking ?? [])].sort(
      (a: any, b: any) => new Date(a.forecast_at).getTime() - new Date(b.forecast_at).getTime()
    );
    return slots;
  }, [practice]);

  const groundCityMap = useMemo(() => {
    const map = new Map<string, string>();
    grounds.forEach((g) => map.set(g.ground_id, g.city));
    return map;
  }, [grounds]);

  const selectedRecommendation = recs?.grounds?.[0] ?? null;

  if (loading) {
    return (
      <div className="space-y-6">
        <h1 className="font-display text-3xl text-ink">Dashboard</h1>
        <div className="grid gap-4 md:grid-cols-2">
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
        <EmptyState title="Unable to load dashboard" description={error.message} icon={<RefreshCw className="h-8 w-8" />} />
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
          <h1 className="font-display text-3xl text-ink">Cricket Practice Command Centre</h1>
          <p className="mt-1 text-sm text-muted">
            Welcome. Plan cricket practice using observed CPCB AQI, modelled forecasts, ranked grounds, and practice windows.
          </p>
          <p className="mt-2 text-xs text-muted">
            Selected city: {city || "—"} · Local time: {now.toLocaleString()} · Data mode: {dataMode ?? "unknown"}
          </p>
        </div>
        <Badge tone="info">{grounds.length} grounds</Badge>
      </div>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Card padding="sm" className="min-h-[108px]">
          <p className="text-xs font-medium uppercase tracking-wide text-muted">Selected city</p>
          <p className="mt-2 text-2xl font-bold text-ink">{city || "—"}</p>
          <p className="text-xs text-muted">{grounds.length} registered grounds</p>
        </Card>
        <Card padding="sm" className="min-h-[108px]">
          <p className="text-xs font-medium uppercase tracking-wide text-muted">Observed CPCB AQI</p>
          <p className="mt-2 text-2xl font-bold tabular text-ink">
            {airQuality?.observed.available ? formatNumber(airQuality.observed.record?.cpcb_aqi ?? null, 0) : "—"}
          </p>
          <p className="text-xs text-muted">
            {airQuality?.observed.available
              ? `${airQuality.observed.effective_status} · ${formatNumber(airQuality.observed.data_age_minutes, 0)} min old`
              : airQuality?.observed.note || "Unavailable"}
          </p>
        </Card>
        <Card padding="sm" className="min-h-[108px]">
          <p className="text-xs font-medium uppercase tracking-wide text-muted">Forecast availability</p>
          <p className="mt-2 text-2xl font-bold text-ink">
            {airQuality?.forecast.available ? `${airQuality.forecast.slot_count} slots` : "Unavailable"}
          </p>
          <p className="text-xs text-muted">
            {airQuality?.forecast.available ? `${airQuality.forecast.effective_status} · ${airQuality.forecast.is_stale ? "stale" : "fresh"}` : "No forecast"}
          </p>
        </Card>
        <Card padding="sm" className="min-h-[108px]">
          <p className="text-xs font-medium uppercase tracking-wide text-muted">Practice opportunities</p>
          <p className="mt-2 text-2xl font-bold tabular text-ink">{practice?.best_windows?.length ?? 0}</p>
          <p className="text-xs text-muted">Best windows for the top recommended ground</p>
        </Card>
      </div>

      {data?.recommendationError && (
        <EmptyState title="Recommendations unavailable" description={data.recommendationError} />
      )}
      {data?.comparisonError && (
        <EmptyState title="Comparison unavailable" description={data.comparisonError} />
      )}
      {data?.practiceError && (
        <EmptyState title="Practice windows unavailable" description={data.practiceError} />
      )}
      {data?.airQualityError && (
        <EmptyState title="Air quality unavailable" description={data.airQualityError} />
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader title="Best practice opportunity" description="Top ranked window from the backend." />
          {bestWindow ? (
            <div className="space-y-3">
              <div className="rounded-md border-2 border-accent bg-accent-soft/40 p-4">
                <p className="text-xs font-medium uppercase tracking-wide text-accent">Best window</p>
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
                    <p className="text-xs font-medium uppercase tracking-wide text-muted">Confidence</p>
                    <p className="mt-1 text-2xl font-bold tabular text-ink">{formatNumber(bestWindow.confidence.confidence_score)}</p>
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
                    {practice.best_windows.slice(1).map((w: any) => (
                      <li key={w.window_id} className="flex items-center justify-between border-b border-line pb-2 last:border-0">
                        <span className="text-ink">{formatDate(w.start)} to {formatDate(w.end)}</span>
                        <Badge tone={confidenceTone(w.confidence.confidence_level)}>{formatNumber(w.score)}</Badge>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {practice?.limitations && practice.limitations.length > 0 && (
                <ul className="list-disc pl-5 text-xs text-muted">
                  {practice.limitations.map((l: string) => (
                    <li key={l}>{l}</li>
                  ))}
                </ul>
              )}
              <Link
                to={`/practice-windows?ground=${practice?.ground_id ?? topScore?.ground_id ?? ""}`}
                className="text-sm font-medium text-accent hover:underline"
              >
                Open full practice windows
              </Link>
            </div>
          ) : (
            <EmptyState title="No practice window available" description="No usable forecast windows were returned." icon={<Target className="h-8 w-8" />} />
          )}
        </Card>

        <Card>
          <CardHeader title="Practice window timeline" description="Chronological hourly suitability for the top ground." />
          <div className="overflow-x-auto">
            <div className="flex h-28 items-end gap-1" role="img" aria-label="Practice suitability timeline">
              {timelineValues.length > 0 ? (
                timelineValues.map((slot: any) => {
                  const low = slot.is_low_confidence;
                  const missing = slot.pollutants_missing?.length > 0;
                  return (
                    <div
                      key={slot.forecast_at}
                      className={`flex-1 rounded-t-sm ${low || missing ? "bg-warn" : "bg-accent"}`}
                      style={{ height: `${Math.max(2, (slot.score / 100) * 100)}%` }}
                      title={`${formatDate(slot.forecast_at)}: ${Number(slot.score).toFixed(1)}/100`}
                    />
                  );
                })
              ) : (
                <p className="text-sm text-muted">No hourly data.</p>
              )}
            </div>
          </div>
          {practice && (
            <p className="mt-2 text-xs text-muted">
              Coverage: {timelineValues.length} of {practice.horizon_hours} hourly slots. Missing values are not shown as zero.
            </p>
          )}
        </Card>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader title="Ground intelligence shortlist" description="Ranked recommended grounds." />
          {recs?.grounds?.length ? (
            <ul className="space-y-3">
              {recs.grounds.slice(0, 5).map((r: any) => (
                <li key={r.ground_id} className="flex items-start justify-between gap-3 border-b border-line pb-3 last:border-0 last:pb-0">
                  <div>
                    <p className="text-sm font-semibold text-ink">{r.ground_name}</p>
                    <p className="text-xs text-muted">
                      {groundCityMap.get(r.ground_id) || city} · {r.available ? "Forecast available" : "Forecast unavailable"} ·{" "}
                      {r.forecast_only ? "Observed not used" : "Observed used"}
                    </p>
                    <Link to={`/grounds/${r.ground_id}`} className="mt-1 inline-block text-xs font-medium text-accent hover:underline">
                      View details
                    </Link>
                  </div>
                  <div className="text-right">
                    <Badge tone={confidenceTone(r.confidence.confidence_level)}>{formatNumber(r.score)}</Badge>
                    <p className="mt-1 text-xs text-muted">{r.confidence.confidence_level}</p>
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted">No recommended grounds available.</p>
          )}
          <div className="mt-4">
            <Link to="/grounds" className="text-sm font-medium text-accent hover:underline">
              Explore all grounds
            </Link>
          </div>
        </Card>

        <Card>
          <CardHeader title="Smart recommendation explanation" description="Verifiable fields from the backend." />
          {selectedRecommendation ? (
            <div className="space-y-2 text-sm text-muted">
              <p className="font-medium text-ink">{selectedRecommendation.ground_name}</p>
              <p>{selectedRecommendation.explanation}</p>
              <p>
                Forecast-only: {selectedRecommendation.forecast_only ? "Yes" : "No"} · Available:{" "}
                {selectedRecommendation.available ? "Yes" : "No"}
              </p>
              {selectedRecommendation.limitations?.length > 0 && (
                <ul className="list-disc pl-5 text-xs">
                  {selectedRecommendation.limitations.map((l: string) => (
                    <li key={l}>{l}</li>
                  ))}
                </ul>
              )}
              <p className="text-xs">
                This is a comparative planning indicator, not a medical safety rating.
              </p>
            </div>
          ) : (
            <p className="text-sm text-muted">No recommendation explanation available.</p>
          )}
        </Card>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader title="Ground ranking" description="Comparative planning scores." />
          {chartData.length > 0 ? (
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chartData} margin={{ top: 16, right: 8, left: 0, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#d9dde3" />
                  <XAxis dataKey="name" tick={{ fontSize: 11 }} />
                  <YAxis domain={[0, 100]} tick={{ fontSize: 11 }} />
                  <Tooltip cursor={{ fill: "#f6f7f9" }} />
                  <Bar dataKey="score" fill="#1f7a4d" radius={[4, 4, 0, 0]}>
                    <LabelList dataKey="score" position="top" fontSize={10} fill="#0b1220" />
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <EmptyState title="No ranking data" description="No grounds available to compare." />
          )}
          <p className="mt-2 text-xs text-muted">Scores compare grounds within this set. They are not medical safety ratings.</p>
        </Card>

        <Card>
          <CardHeader title="Quick actions" description="Shortcuts to VAYORA features." />
          <div className="grid gap-2 sm:grid-cols-2">
            {[
              { to: "/grounds", label: "Explore Grounds" },
              { to: "/compare", label: "Compare Grounds" },
              { to: "/air-quality", label: "View Air Quality" },
              { to: "/practice-windows", label: "Find Practice Windows" },
              { to: "/recommendations", label: "View Recommendations" },
              { to: "/notifications", label: "Configure Notifications" },
            ].map((action) => (
              <Link
                key={action.to}
                to={action.to}
                className="rounded-md border border-line bg-panel px-3 py-2 text-sm font-medium text-ink hover:bg-surface"
              >
                {action.label}
              </Link>
            ))}
          </div>
        </Card>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader title="Notification summary" description="Alert setup status." />
          <p className="text-sm text-muted">
            Notification preferences are managed on the Notifications page. The API does not expose saved subscription history.
          </p>
          <p className="mt-2 text-xs text-muted">
            Authentication: {auth.isConfigured ? (auth.isAuthenticated ? "Signed in" : "Sign in required") : "Disabled in local mode"}
          </p>
          <p className="mt-2 text-xs text-muted">
            SNS email subscriptions may require recipient confirmation before delivery starts.
          </p>
          <div className="mt-4">
            <Link to="/notifications" className="text-sm font-medium text-accent hover:underline">
              Configure notifications
            </Link>
          </div>
        </Card>

        <Card>
          <CardHeader title="Data freshness and trust" description="Source, timestamp, and known limits." />
          <ul className="space-y-2 text-sm text-muted">
            <li>Observed CPCB AQI uses the Indian CPCB scale and comes from monitoring stations.</li>
            <li>Forecast values are modelled Open-Meteo estimates and may not represent the exact ground.</li>
            <li>Observed and forecast values are never mixed. Missing values stay null and are never set to zero.</li>
            <li>Confidence comes from backend metadata such as sources, freshness, coverage, completeness, and reliability.</li>
            <li>The Ground Intelligence Score is a comparative planning indicator, not a medical safety rating.</li>
            {airQuality?.observed.available && (
              <li>Observed reading age: {formatNumber(airQuality.observed.data_age_minutes, 0)} minutes.</li>
            )}
            {airQuality?.forecast.available && (
              <li>Forecast fetched: {formatDate(airQuality.forecast.fetched_at)}.</li>
            )}
            {health && <li>Backend checked: {lastHealthCheck ? new Date(lastHealthCheck).toLocaleString() : "—"}</li>}
          </ul>
        </Card>
      </div>

      <Card>
        <CardHeader title="Backend connection" description="Health check every 30 seconds." />
        {healthLoading ? (
          <p className="text-sm text-muted">Checking backend...</p>
        ) : healthError ? (
          <div className="text-sm text-danger">
            <p className="font-medium">Backend unavailable</p>
            <p className="text-muted">{healthError}</p>
          </div>
        ) : health ? (
          <dl className="grid gap-3 sm:grid-cols-2 text-sm">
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
              <dd className="mt-1 text-ink">{lastHealthCheck ? new Date(lastHealthCheck).toLocaleString() : "—"}</dd>
            </div>
            <div>
              <dt className="text-xs font-medium uppercase tracking-wide text-muted">Forecast provider</dt>
              <dd className="mt-1 text-ink">{health.forecast_provider}</dd>
            </div>
          </dl>
        ) : (
          <p className="text-sm text-muted">No health data.</p>
        )}
        <p className="mt-3 text-xs text-muted">
          Backend availability is separate from environmental data freshness.
        </p>
      </Card>
    </div>
  );
}
/* oxlint-disable */
import { useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { RefreshCw, Clock, BarChart3, Info } from "lucide-react";
import { Card, CardHeader } from "../components/ui/Card";
import { Badge } from "../components/ui/Badge";
import { EmptyState } from "../components/ui/EmptyState";
import { Input } from "../components/ui/Input";
import { fetchGrounds, fetchPracticeWindows } from "../api";
import { useAsync } from "../hooks/useAsync";
import { formatNumber, formatDate, confidenceTone, confidenceLabel } from "../utils/format";
import type { HourlySlotScore, PracticeWindowsResult } from "../types";

export function PracticeWindowsPage() {
  const [searchParams] = useSearchParams();
  const groundsState = useAsync(() => fetchGrounds(), []);
  const grounds = groundsState.data?.data.grounds ?? [];
  const [selectedId, setSelectedId] = useState(searchParams.get("ground") ?? "");
  const [groundQuery, setGroundQuery] = useState("");
  const [hours, setHours] = useState(24);
  const [windowHours, setWindowHours] = useState(3);
  const [limit, setLimit] = useState(5);
  const [selectedHour, setSelectedHour] = useState<string | null>(null);

  const effectiveSelectedId = selectedId || grounds[0]?.ground_id || "";

  const filteredGrounds = useMemo(() => {
    const q = groundQuery.trim().toLowerCase();
    if (!q) return grounds;
    return grounds.filter(
      (g) => g.ground_name.toLowerCase().includes(q) || g.city.toLowerCase().includes(q) || g.ground_id.toLowerCase().includes(q)
    );
  }, [grounds, groundQuery]);

  const pwState = useAsync(
    () =>
      effectiveSelectedId
        ? fetchPracticeWindows(effectiveSelectedId, { hours, windowHours, limit })
        : Promise.resolve(null),
    [effectiveSelectedId, hours, windowHours, limit]
  );

  const pw: PracticeWindowsResult | null = pwState.data?.data ?? null;
  const dataMode = pwState.data?.meta.data_mode ?? groundsState.data?.meta.data_mode;

  const timeline = useMemo(() => {
    if (!pw) return [];
    return [...pw.hourly_ranking].sort(
      (a, b) => new Date(a.forecast_at).getTime() - new Date(b.forecast_at).getTime()
    );
  }, [pw]);

  const selectedSlot: HourlySlotScore | null =
    (selectedHour && pw?.hourly_ranking.find((s) => s.forecast_at === selectedHour)) || null;

  const handleHoursChange = (value: number) => {
    setHours(value);
    if (windowHours > value) setWindowHours(value);
  };

  if (groundsState.loading) {
    return (
      <div className="space-y-6">
        <h1 className="font-display text-3xl text-ink">Practice windows</h1>
        <div className="grid gap-4 md:grid-cols-2">
          {Array.from({ length: 4 }).map((_, i) => (
            <div key={i} className="h-32 animate-pulse rounded-lg border border-line bg-panel" />
          ))}
        </div>
      </div>
    );
  }

  if (groundsState.error) {
    return (
      <div className="space-y-6">
        <h1 className="font-display text-3xl text-ink">Practice windows</h1>
        <EmptyState title="Unable to load grounds" description={groundsState.error.message} icon={<RefreshCw className="h-8 w-8" />} />
        <button type="button" onClick={groundsState.reload} className="text-sm font-medium text-accent hover:underline">
          Retry
        </button>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-3xl text-ink">Practice windows</h1>
          <p className="mt-1 text-sm text-muted">
            Ranked forecast windows for cricket practice planning. These are comparative indicators, not medical safety guarantees.
          </p>
          {dataMode && <p className="mt-1 text-xs text-muted">Data mode: {dataMode}</p>}
        </div>
      </div>

      <Card className="min-w-0">
        <CardHeader title="Planning controls" description="Choose a ground and the forecast horizon to evaluate." />
        <div className="grid gap-4 md:grid-cols-2">
          <div className="space-y-2">
            <label className="text-xs font-medium uppercase tracking-wide text-muted">Ground</label>
            <Input
              value={groundQuery}
              onChange={(e) => setGroundQuery(e.target.value)}
              placeholder="Search grounds"
              aria-label="Search grounds"
            />
            <select
              value={effectiveSelectedId}
              onChange={(e) => setSelectedId(e.target.value)}
              className="h-10 w-full rounded-md border border-line bg-panel px-3 text-sm text-ink"
              aria-label="Select ground"
            >
              {filteredGrounds.map((g) => (
                <option key={g.ground_id} value={g.ground_id}>
                  {g.ground_name} — {g.city}
                </option>
              ))}
            </select>
            {filteredGrounds.length === 0 && <p className="text-xs text-muted">No grounds match.</p>}
          </div>
          <div className="flex flex-wrap gap-3 text-sm">
            <label className="flex flex-col gap-1">
              <span className="text-xs font-medium uppercase tracking-wide text-muted">Horizon</span>
              <select
                value={hours}
                onChange={(e) => handleHoursChange(Number(e.target.value))}
                className="h-10 rounded-md border border-line bg-panel px-3"
                aria-label="Forecast horizon"
              >
                {[6, 12, 24, 48].map((h) => (
                  <option key={h} value={h}>{h} hours</option>
                ))}
              </select>
            </label>
            <label className="flex flex-col gap-1">
              <span className="text-xs font-medium uppercase tracking-wide text-muted">Window</span>
              <select
                value={windowHours}
                onChange={(e) => setWindowHours(Number(e.target.value))}
                className="h-10 rounded-md border border-line bg-panel px-3"
                aria-label="Window length"
              >
                {[1, 2, 3, 4, 6].filter((h) => h <= hours).map((h) => (
                  <option key={h} value={h}>{h} hours</option>
                ))}
              </select>
            </label>
            <label className="flex flex-col gap-1">
              <span className="text-xs font-medium uppercase tracking-wide text-muted">Limit</span>
              <select
                value={limit}
                onChange={(e) => setLimit(Number(e.target.value))}
                className="h-10 rounded-md border border-line bg-panel px-3"
                aria-label="Result limit"
              >
                {[1, 3, 5, 10].map((n) => (
                  <option key={n} value={n}>{n}</option>
                ))}
              </select>
            </label>
            <div className="flex items-end">
              <button
                type="button"
                onClick={pwState.reload}
                className="h-10 rounded-md border border-line bg-panel px-3 text-sm text-ink hover:bg-surface"
              >
                Refresh
              </button>
            </div>
          </div>
        </div>
      </Card>

      {pwState.loading && (
        <div className="grid gap-4 md:grid-cols-2">
          {Array.from({ length: 3 }).map((_, i) => (
            <div key={i} className="h-32 animate-pulse rounded-lg border border-line bg-panel" />
          ))}
        </div>
      )}
      {pwState.error && (
        <EmptyState title="Unable to load practice windows" description={pwState.error.message} icon={<RefreshCw className="h-8 w-8" />} />
      )}

      {pw && (
        <>
          <Card className="min-w-0">
            <CardHeader title="Suitability timeline" description="Chronological hourly forecast suitability for the selected horizon." />
            {timeline.length > 0 ? (
              <>
                <div className="overflow-x-auto">
                  <div className="flex h-32 min-w-[320px] items-end gap-1" role="img" aria-label="Practice suitability timeline">
                    {timeline.map((slot) => {
                      const isSelected = selectedHour === slot.forecast_at;
                      const hasMissing = slot.pollutants_missing.length > 0;
                      const lowConfidence = slot.is_low_confidence;
                      const value = slot.score;
                      const height = `${Math.max(2, (value / 100) * 100)}%`;
                      const barClass = lowConfidence
                        ? "bg-warn"
                        : hasMissing
                        ? "bg-warn/70"
                        : "bg-accent";
                      return (
                        <button
                          key={slot.forecast_at}
                          type="button"
                          onClick={() => setSelectedHour(isSelected ? null : slot.forecast_at)}
                          className={`flex-1 rounded-t-sm transition ${barClass} ${isSelected ? "ring-2 ring-ink" : ""}`}
                          style={{ height }}
                          title={`${formatDate(slot.forecast_at)}: ${value.toFixed(1)}/100${hasMissing ? " (missing pollutants)" : ""}`}
                          aria-label={`${formatDate(slot.forecast_at)} suitability ${value.toFixed(1)} out of 100`}
                        />
                      );
                    })}
                  </div>
                </div>
                <div className="mt-2 flex justify-between text-xs text-muted">
                  <span>{formatDate(timeline[0].forecast_at)}</span>
                  <span>{formatDate(timeline[timeline.length - 1].forecast_at)}</span>
                </div>
                <p className="mt-2 text-xs text-muted">
                  Coverage: {timeline.length} of {pw.horizon_hours} hourly slots. Missing or unavailable hours are not shown as zero.
                </p>
                <div className="mt-3 flex flex-wrap gap-3 text-xs text-muted">
                  <span className="flex items-center gap-1"><span className="h-3 w-3 rounded-sm bg-accent" /> Available</span>
                  <span className="flex items-center gap-1"><span className="h-3 w-3 rounded-sm bg-warn" /> Low confidence or missing pollutants</span>
                </div>
                {selectedSlot && (
                  <div className="mt-4 rounded-md border border-line bg-surface p-3 text-sm">
                    <p className="font-medium text-ink">{formatDate(selectedSlot.forecast_at)}</p>
                    <dl className="mt-2 grid gap-2 sm:grid-cols-2 text-xs">
                      <div>
                        <dt className="text-muted">Score</dt>
                        <dd className="text-ink">{formatNumber(selectedSlot.score)}</dd>
                      </div>
                      <div>
                        <dt className="text-muted">Rank</dt>
                        <dd className="text-ink">{selectedSlot.rank}</dd>
                      </div>
                      <div>
                        <dt className="text-muted">Available pollutants</dt>
                        <dd className="text-ink">{selectedSlot.pollutants_available.join(", ") || "—"}</dd>
                      </div>
                      <div>
                        <dt className="text-muted">Missing pollutants</dt>
                        <dd className="text-ink">{selectedSlot.pollutants_missing.join(", ") || "None"}</dd>
                      </div>
                      <div>
                        <dt className="text-muted">Validation status</dt>
                        <dd className="text-ink">{selectedSlot.validation_status}</dd>
                      </div>
                      <div>
                        <dt className="text-muted">Low confidence</dt>
                        <dd className="text-ink">{selectedSlot.is_low_confidence ? "Yes" : "No"}</dd>
                      </div>
                    </dl>
                  </div>
                )}
              </>
            ) : (
              <EmptyState title="No hourly data" description="No usable hourly forecast slots were returned." icon={<BarChart3 className="h-8 w-8" />} />
            )}
          </Card>

          <div className="grid gap-6 lg:grid-cols-2">
            <Card className="min-w-0">
              <CardHeader title="Best practice window" description="Top ranked non-overlapping window from the backend." />
              {pw.available && pw.best_windows.length > 0 ? (
                <div className="space-y-4">
                  <div className="rounded-md border-2 border-accent bg-accent-soft/40 p-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <p className="text-xs font-medium uppercase tracking-wide text-accent">Best window</p>
                      <Badge tone={confidenceTone(pw.best_windows[0].confidence.confidence_level)}>
                        {pw.best_windows[0].confidence.confidence_level}
                      </Badge>
                    </div>
                    <p className="mt-2 text-lg font-semibold text-ink">
                      {formatDate(pw.best_windows[0].start)} to {formatDate(pw.best_windows[0].end)}
                    </p>
                    <p className="text-sm text-muted">Duration: {pw.best_windows[0].hourly_slot_count} hours</p>
                    <div className="mt-3 grid gap-3 sm:grid-cols-3">
                      <div>
                        <p className="text-xs font-medium uppercase tracking-wide text-muted">Score</p>
                        <p className="mt-1 text-2xl font-bold tabular text-ink">{formatNumber(pw.best_windows[0].score)}</p>
                      </div>
                      <div>
                        <p className="text-xs font-medium uppercase tracking-wide text-muted">Rank</p>
                        <p className="mt-1 text-2xl font-bold tabular text-ink">{pw.best_windows[0].rank}</p>
                      </div>
                      <div>
                        <p className="text-xs font-medium uppercase tracking-wide text-muted">Confidence</p>
                        <p className="mt-1 text-2xl font-bold tabular text-ink">{formatNumber(pw.best_windows[0].confidence.confidence_score)}</p>
                      </div>
                    </div>
                    <p className="mt-3 text-sm text-muted">{pw.best_windows[0].explanation}</p>
                    <p className="mt-2 text-xs text-muted">Pollutants considered: {pw.best_windows[0].pollutants_considered.join(", ") || "—"}</p>
                    {pw.best_windows[0].warnings.length > 0 && (
                      <ul className="mt-2 list-disc pl-5 text-xs text-muted">
                        {pw.best_windows[0].warnings.map((w) => <li key={w}>{w}</li>)}
                      </ul>
                    )}
                  </div>
                  <p className="text-xs text-muted">
                    This is a comparatively better environmental planning window for this ground. It is not a guarantee of medical safety.
                  </p>
                </div>
              ) : (
                <EmptyState
                  title="No practice window available"
                  description={pw.explanation}
                  icon={<Clock className="h-8 w-8" />}
                />
              )}
            </Card>

            <Card className="min-w-0">
              <CardHeader title="Alternative windows" description="Other non-overlapping windows returned by the backend." />
              {pw.best_windows.length > 1 ? (
                <ul className="space-y-3">
                  {pw.best_windows.slice(1).map((w) => (
                    <li key={w.window_id} className="rounded-md border border-line p-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <p className="text-sm font-medium text-ink">
                          {formatDate(w.start)} to {formatDate(w.end)}
                        </p>
                        <Badge tone={confidenceTone(w.confidence.confidence_level)}>{formatNumber(w.score)}</Badge>
                      </div>
                      <p className="mt-1 text-xs text-muted">Duration: {w.hourly_slot_count} hours · Confidence: {confidenceLabel(w.confidence.confidence_level)} ({formatNumber(w.confidence.confidence_score)})</p>
                      {w.warnings.length > 0 && (
                        <ul className="mt-2 list-disc pl-5 text-xs text-muted">
                          {w.warnings.map((warning) => <li key={warning}>{warning}</li>)}
                        </ul>
                      )}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-sm text-muted">No alternative windows were returned.</p>
              )}
            </Card>
          </div>

          <Card className="min-w-0">
            <CardHeader title="Confidence explanation" description="Backend confidence metadata for this result." />
            <div className="grid gap-4 md:grid-cols-2">
              <div>
                <p className="text-sm font-medium text-ink">
                  {confidenceLabel(pw.confidence.confidence_level)} ({formatNumber(pw.confidence.confidence_score)}/100)
                </p>
                <p className="mt-1 text-xs text-muted">Data source: {pw.confidence.data_source || "—"}</p>
                <p className="mt-1 text-xs text-muted">Sources: {pw.confidence.sources.join(", ") || "—"}</p>
                <p className="mt-1 text-xs text-muted">Last updated: {formatDate(pw.confidence.last_updated)}</p>
                <p className="mt-1 text-xs text-muted">Station distance: {pw.confidence.station_distance_km != null ? `${formatNumber(pw.confidence.station_distance_km)} km` : "not applicable (forecast-only)"}</p>
                <p className="mt-3 text-xs text-muted">
                  Confidence is generated by the backend from forecast coverage, completeness, freshness, and source reliability. Observed CPCB readings are not used for these windows, so the result is forecast-only.
                </p>
              </div>
              <div>
                {Object.keys(pw.confidence.factors).length > 0 && (
                  <>
                    <p className="text-xs font-medium uppercase tracking-wide text-muted">Factors</p>
                    <dl className="mt-2 space-y-1 text-xs">
                      {Object.entries(pw.confidence.factors).map(([key, value]) => (
                        <div key={key} className="flex justify-between gap-2">
                          <dt className="text-muted">{key}</dt>
                          <dd className="text-ink">{value === null ? "—" : formatNumber(value)}</dd>
                        </div>
                      ))}
                    </dl>
                  </>
                )}
                {pw.confidence.limitations.length > 0 && (
                  <>
                    <p className="mt-3 text-xs font-medium uppercase tracking-wide text-muted">Limitations and warnings</p>
                    <ul className="mt-2 list-disc pl-5 text-xs text-muted">
                      {pw.confidence.limitations.map((l) => <li key={l}>{l}</li>)}
                    </ul>
                  </>
                )}
              </div>
            </div>
            <div className="mt-4 flex items-start gap-2 rounded-md border border-line bg-surface p-3 text-xs text-muted">
              <Info className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              <p>
                Forecast-only windows use modelled Open-Meteo data. Missing pollutant values are not filled with zero; affected slots and windows are flagged as lower confidence.
              </p>
            </div>
          </Card>

          <Card className="min-w-0">
            <CardHeader title="Result explanation" description="Backend explanation and limitations." />
            <p className="text-sm text-muted">{pw.explanation}</p>
            {pw.limitations.length > 0 && (
              <ul className="mt-3 list-disc pl-5 text-xs text-muted">
                {pw.limitations.map((l) => <li key={l}>{l}</li>)}
              </ul>
            )}
          </Card>
        </>
      )}
    </div>
  );
}
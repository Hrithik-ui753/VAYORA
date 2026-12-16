import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Cloud, RefreshCw } from "lucide-react";
import { Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis, CartesianGrid } from "recharts";
import { Card, CardHeader } from "../components/ui/Card";
import { EmptyState } from "../components/ui/EmptyState";
import { fetchGrounds, fetchAirQuality } from "../api";
import { useAsync } from "../hooks/useAsync";
import { formatNumber, formatDate } from "../utils/format";

export function AirQualityPage() {
  const [searchParams] = useSearchParams();
  const groundsState = useAsync(() => fetchGrounds(), []);
  const [selectedId, setSelectedId] = useState(searchParams.get("ground") ?? "");
  const grounds = groundsState.data?.data.grounds ?? [];
  const effectiveSelectedId = selectedId || grounds[0]?.ground_id || "";

  const aqState = useAsync(
    () => (effectiveSelectedId ? fetchAirQuality(effectiveSelectedId, 48) : Promise.resolve(null)),
    [effectiveSelectedId]
  );

  const aq = aqState.data?.data ?? null;

  if (groundsState.loading) {
    return (
      <div className="space-y-6">
        <h1 className="font-display text-3xl text-ink">Air quality</h1>
        <p className="text-sm text-muted">Loading grounds...</p>
      </div>
    );
  }

  if (groundsState.error) {
    return (
      <div className="space-y-6">
        <h1 className="font-display text-3xl text-ink">Air quality</h1>
        <EmptyState title="Unable to load grounds" description={groundsState.error.message} icon={<RefreshCw className="h-8 w-8" />} />
        <button type="button" onClick={groundsState.reload} className="text-sm font-medium text-accent hover:underline">
          Retry
        </button>
      </div>
    );
  }

  const dataMode = aqState.data?.meta.data_mode ?? groundsState.data?.meta.data_mode;

  const chartData = aq
    ? aq.forecast.slots.map((s) => ({
        hour: new Date(s.forecast_at).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit", hour12: false }),
        pm2_5: s.pm2_5,
        pm10: s.pm10,
      }))
    : [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-3xl text-ink">Air quality</h1>
          <p className="mt-1 text-sm text-muted">
            Observed CPCB information is shown separately from modelled forecast data.
          </p>
          {dataMode && <p className="mt-1 text-xs text-muted">Data mode: {dataMode}</p>}
        </div>
        {grounds.length > 0 && (
          <select
            value={effectiveSelectedId}
            onChange={(e) => setSelectedId(e.target.value)}
            className="h-10 rounded-md border border-line bg-panel px-3 text-sm text-ink"
            aria-label="Select ground"
          >
            {grounds.map((g) => (
              <option key={g.ground_id} value={g.ground_id}>
                {g.ground_name}
              </option>
            ))}
          </select>
        )}
      </div>

      {aqState.loading && <p className="text-sm text-muted">Loading air quality...</p>}
      {aqState.error && (
        <EmptyState title="Unable to load air quality" description={aqState.error.message} icon={<RefreshCw className="h-8 w-8" />} />
      )}

      {aq && (
        <>
          <div className="grid gap-6 md:grid-cols-2">
            <Card>
              <CardHeader title="Observed CPCB AQI" description="Indian CPCB scale (0-500). Latest station reading." />
              {aq.observed.available && aq.observed.record ? (
                <div className="space-y-2 text-sm">
                  <p className="font-medium text-ink">{aq.observed.record.station_name}</p>
                  <p className="text-muted">
                    AQI: {formatNumber(aq.observed.record.cpcb_aqi, 0)} · Status: {aq.observed.effective_status}
                  </p>
                  <p className="text-muted">
                    Distance: {formatNumber(aq.observed.record.station_distance_km)} km · Age:{" "}
                    {formatNumber(aq.observed.data_age_minutes, 0)} min
                  </p>
                  <p className="text-muted">
                    Station: {aq.observed.record.station_id ?? "city match"} · {aq.observed.record.city ?? ""}
                  </p>
                  {aq.observed.record.is_mock && (
                    <p className="text-xs text-warn">Synthetic mock observation; not a real CPCB reading.</p>
                  )}
                  {aq.observed.warnings.length > 0 && (
                    <ul className="list-disc pl-5 text-xs text-muted">
                      {aq.observed.warnings.map((w) => (
                        <li key={w}>{w}</li>
                      ))}
                    </ul>
                  )}
                  <div className="mt-2">
                    <p className="text-xs font-medium uppercase tracking-wide text-muted">Sub-indices</p>
                    <ul className="text-xs text-muted">
                      {Object.entries(aq.observed.record.pollutant_subindices).map(([k, v]) => (
                        <li key={k}>
                          {k}: {formatNumber(v, 0)}
                        </li>
                      ))}
                    </ul>
                  </div>
                </div>
              ) : (
                <EmptyState
                  title="No observed data"
                  description={aq.observed.note || "Observed data unavailable."}
                  icon={<Cloud className="h-8 w-8" aria-hidden="true" />}
                />
              )}
            </Card>
            <Card>
              <CardHeader title="Modelled forecast" description="Regional Open-Meteo output. Not a ground-level measurement." />
              <div className="h-48">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={chartData} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#d9dde3" />
                    <XAxis dataKey="hour" tick={{ fontSize: 10 }} />
                    <YAxis tick={{ fontSize: 10 }} />
                    <Tooltip />
                    <Line type="monotone" dataKey="pm2_5" stroke="#1f7a4d" strokeWidth={2} dot={false} name="PM2.5 (µg/m³)" connectNulls={false} />
                    <Line type="monotone" dataKey="pm10" stroke="#1e40af" strokeWidth={2} dot={false} name="PM10 (µg/m³)" connectNulls={false} />
                    <Legend />
                  </LineChart>
                </ResponsiveContainer>
              </div>
              <p className="mt-2 text-xs text-muted">
                {aq.forecast.available
                  ? `${aq.forecast.slot_count} hourly slots · status ${aq.forecast.effective_status} · ${aq.forecast.is_mock ? "synthetic mock" : "modelled"}`
                  : "Forecast unavailable."}
              </p>
              {aq.forecast.warnings.length > 0 && (
                <ul className="mt-2 list-disc pl-5 text-xs text-muted">
                  {aq.forecast.warnings.map((w) => (
                    <li key={w}>{w}</li>
                  ))}
                </ul>
              )}
            </Card>
          </div>

          <Card>
            <CardHeader title="Source and timestamp" description="Data provenance and freshness." />
            <dl className="grid gap-3 sm:grid-cols-2 text-sm">
              <div>
                <dt className="text-xs font-medium uppercase tracking-wide text-muted">Observed CPCB</dt>
                <dd className="mt-1 text-muted">
                  {aq.observed.available
                    ? `${aq.observed.record?.station_name} · ${formatNumber(aq.observed.data_age_minutes, 0)} min old · ${aq.observed.effective_status}`
                    : "Unavailable"}
                </dd>
              </div>
              <div>
                <dt className="text-xs font-medium uppercase tracking-wide text-muted">Modelled forecast</dt>
                <dd className="mt-1 text-muted">
                  {aq.forecast.source} · fetched {formatDate(aq.forecast.fetched_at)} · {aq.forecast.returned_hours} hours
                </dd>
              </div>
            </dl>
            {aq.notes.length > 0 && (
              <ul className="mt-3 list-disc pl-5 text-xs text-muted">
                {aq.notes.map((n) => (
                  <li key={n}>{n}</li>
                ))}
              </ul>
            )}
          </Card>

          <Card>
            <CardHeader title="Reading guide" description="How to interpret the two sources." />
            <ul className="space-y-2 text-sm text-muted">
              <li>Observed CPCB AQI comes from a monitoring station and uses the Indian CPCB scale.</li>
              <li>Forecast values are modelled regional estimates for pollutants such as PM2.5, PM10, O3, and NO2.</li>
              <li>The two are never mixed on one scale. Missing values stay null and are never set to zero.</li>
              <li>Forecasts may not represent conditions at the exact ground.</li>
            </ul>
          </Card>
        </>
      )}
    </div>
  );
}
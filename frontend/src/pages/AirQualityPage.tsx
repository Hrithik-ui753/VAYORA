import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Cloud, RefreshCw } from "lucide-react";
import { Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis, CartesianGrid } from "recharts";
import { Card, CardHeader } from "../components/ui/Card";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { EmptyState } from "../components/ui/EmptyState";
import { Alert } from "../components/ui/Alert";
import { LoadingState } from "../components/ui/LoadingState";
import { Select } from "../components/ui/Select";
import { fetchGrounds, fetchAirQuality } from "../api";
import { useAsync } from "../hooks/useAsync";
import { formatNumber, formatDate, toIstParts } from "../utils/format";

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

  const aq =
    !aqState.loading && !aqState.error && aqState.data?.data && aqState.data.data.ground.ground_id === effectiveSelectedId
      ? aqState.data.data
      : null;

  if (groundsState.loading) {
    return (
      <div className="space-y-6">
        <h1 className="font-display text-3xl text-ink">Air quality</h1>
        <LoadingState message="Loading grounds..." />
      </div>
    );
  }

  if (groundsState.error) {
    return (
      <div className="space-y-6">
        <h1 className="font-display text-3xl text-ink">Air quality</h1>
        <EmptyState
          headingLevel={2}
          title="Unable to load grounds"
          description={groundsState.error.message}
          icon={<RefreshCw className="h-8 w-8" aria-hidden="true" />}
          action={
            <Button type="button" variant="secondary" onClick={groundsState.reload}>
              Retry grounds
            </Button>
          }
        />
      </div>
    );
  }

  if (grounds.length === 0) {
    return (
      <div className="space-y-6">
        <h1 className="font-display text-3xl text-ink">Air quality</h1>
        <EmptyState
          headingLevel={2}
          title="No grounds registered yet"
          description="Register at least one cricket ground before viewing observed CPCB AQI or modelled forecast data."
          icon={<Cloud className="h-8 w-8" aria-hidden="true" />}
        />
      </div>
    );
  }

  const dataMode = (aq ? aqState.data?.meta.data_mode : null) ?? groundsState.data?.meta.data_mode;

  const chartData = aq
    ? aq.forecast.slots.map((s) => ({
        hour: toIstParts(s.forecast_at).time,
        pm2_5: s.pm2_5,
        pm10: s.pm10,
      }))
    : [];

  const forecastHasSlots = Boolean(aq?.forecast.available && aq.forecast.slots.length > 0);
  const forecastStale = Boolean(aq?.forecast.available && aq.forecast.is_stale);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <h1 className="font-display text-3xl text-ink">Air quality</h1>
          <p className="mt-1 text-sm text-muted">
            Observed CPCB information is shown separately from modelled forecast data. Forecast chart times are in IST.
          </p>
          {dataMode && <p className="mt-1 text-xs text-muted">Data mode: {dataMode}</p>}
        </div>
        <div className="flex items-center gap-2">
          <label htmlFor="air-quality-ground" className="text-xs font-medium uppercase tracking-wide text-muted">
            Ground
          </label>
          <Select
            id="air-quality-ground"
            value={effectiveSelectedId}
            onChange={(e) => setSelectedId(e.target.value)}
            aria-label="Select ground"
            className="max-w-[16rem]"
          >
            {grounds.map((g) => (
              <option key={g.ground_id} value={g.ground_id}>
                {g.ground_name}
              </option>
            ))}
          </Select>
        </div>
      </div>

      {aqState.loading && <LoadingState message="Loading air quality..." />}
      {aqState.error && (
        <EmptyState
          headingLevel={2}
          title="Unable to load air quality"
          description={aqState.error.message}
          icon={<RefreshCw className="h-8 w-8" aria-hidden="true" />}
          action={
            <Button type="button" variant="secondary" onClick={aqState.reload}>
              Retry air quality
            </Button>
          }
        />
      )}

      {aq && (
        <>
          {forecastStale && (
            <Alert tone="warn" title="Modelled forecast is stale">
              The forecast was fetched {formatDate(aq.forecast.fetched_at)} and is marked stale. Treat forecast-based
              guidance with caution until fresher data is available.
            </Alert>
          )}

          <div className="grid gap-6 md:grid-cols-2">
            <Card className="min-w-0">
              <CardHeader title="Observed CPCB AQI" description="Indian CPCB scale (0-500). Latest station reading." />
              {aq.observed.available && aq.observed.record ? (
                <div className="space-y-2 text-sm">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="break-anywhere font-medium text-ink">{aq.observed.record.station_name}</p>
                    <Badge tone={aq.observed.effective_status === "fresh" ? "success" : "warn"}>
                      Observed: {aq.observed.effective_status}
                    </Badge>
                  </div>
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
                  <p className="break-anywhere text-muted">
                    Source: {aq.observed.record.source} ({aq.observed.record.source_type}) · Observed{" "}
                    {formatDate(aq.observed.record.observed_at)}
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
            <Card className="min-w-0">
              <CardHeader title="Modelled forecast" description="Regional Open-Meteo output. Not a ground-level measurement." />
              {forecastHasSlots ? (
                <>
                  <div className="mb-3 flex flex-wrap items-center gap-2">
                    <Badge tone={forecastStale ? "warn" : "success"}>
                      {forecastStale ? "Stale forecast" : "Fresh forecast"}
                    </Badge>
                    <span className="text-xs text-muted">
                      {formatNumber(aq.forecast.data_age_minutes, 0)} min old · fetched {formatDate(aq.forecast.fetched_at)}
                    </span>
                  </div>
                  <p className="mb-2 text-xs font-medium text-muted">
                    Forecast concentration unit: µg/m³ · times in IST
                  </p>
                  <div className="overflow-x-auto">
                    <div
                      className="h-48 min-w-[300px]"
                      role="img"
                      aria-label={`Modelled hourly forecast chart for PM2.5 and PM10 at ${aq.ground.ground_name}, ${chartData.length} hourly slots, times in IST. Source and freshness details are listed below.`}
                    >
                      <ResponsiveContainer width="100%" height="100%">
                        <LineChart data={chartData} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                          <CartesianGrid strokeDasharray="3 3" stroke="#d9dde3" />
                          <XAxis dataKey="hour" tick={{ fontSize: 10 }} label={{ value: "IST", position: "insideBottomRight", offset: -2, fontSize: 10 }} />
                          <YAxis
                            tick={{ fontSize: 10 }}
                            label={{ value: "µg/m³", angle: -90, position: "insideLeft", fontSize: 10 }}
                          />
                          <Tooltip />
                          <Line type="monotone" dataKey="pm2_5" stroke="#1f7a4d" strokeWidth={2} dot={false} name="PM2.5" unit=" µg/m³" connectNulls={false} />
                          <Line type="monotone" dataKey="pm10" stroke="#1e40af" strokeWidth={2} dot={false} name="PM10" unit=" µg/m³" connectNulls={false} />
                          <Legend />
                        </LineChart>
                      </ResponsiveContainer>
                    </div>
                  </div>
                  <ul className="sr-only" aria-label="Modelled forecast pollutant values">
                    {chartData.map((slot) => (
                      <li key={slot.hour}>
                        {slot.hour} IST: PM2.5 {formatNumber(slot.pm2_5)} µg/m³, PM10 {formatNumber(slot.pm10)} µg/m³
                      </li>
                    ))}
                  </ul>
                </>
              ) : (
                <EmptyState
                  title="No forecast data"
                  description={aq.forecast.warnings[0] ?? "Modelled forecast data is unavailable for this ground."}
                  icon={<Cloud className="h-8 w-8" aria-hidden="true" />}
                />
              )}
              <p className="mt-2 text-xs text-muted">
                {aq.forecast.available
                  ? `${aq.forecast.slot_count} hourly slots · status ${aq.forecast.effective_status} · ${aq.forecast.is_mock ? "synthetic mock" : "modelled"}`
                  : "Forecast unavailable."}
              </p>
              {aq.forecast.available && (
                <p className="mt-1 break-anywhere text-xs text-muted">
                  Source: {aq.forecast.source} · fetched {formatDate(aq.forecast.fetched_at)}
                </p>
              )}
              {aq.forecast.warnings.length > 0 && (
                <ul className="mt-2 list-disc pl-5 text-xs text-muted">
                  {aq.forecast.warnings.map((w) => (
                    <li key={w}>{w}</li>
                  ))}
                </ul>
              )}
            </Card>
          </div>

          <Card className="min-w-0">
            <CardHeader title="Source and timestamp" description="Data provenance and freshness." />
            <dl className="grid gap-3 sm:grid-cols-2 text-sm">
              <div>
                <dt className="text-xs font-medium uppercase tracking-wide text-muted">Observed CPCB</dt>
                <dd className="mt-1 break-anywhere text-muted">
                  {aq.observed.available && aq.observed.record
                    ? `${aq.observed.record.station_name} · ${aq.observed.record.source} · observed ${formatDate(aq.observed.record.observed_at)} · ${formatNumber(aq.observed.data_age_minutes, 0)} min old · ${aq.observed.effective_status}`
                    : "Unavailable"}
                </dd>
              </div>
              <div>
                <dt className="text-xs font-medium uppercase tracking-wide text-muted">Modelled forecast</dt>
                <dd className="mt-1 break-anywhere text-muted">
                  {aq.forecast.available
                    ? `${aq.forecast.source} · fetched ${formatDate(aq.forecast.fetched_at)} · ${aq.forecast.returned_hours} hours · ${aq.forecast.is_stale ? "stale" : "fresh"}`
                    : "Unavailable"}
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

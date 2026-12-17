import { RefreshCw } from "lucide-react";
import { Card, CardHeader } from "../ui/Card";
import { Badge } from "../ui/Badge";
import { Alert } from "../ui/Alert";
import { Button } from "../ui/Button";
import { EmptyState } from "../ui/EmptyState";
import { LoadingState } from "../ui/LoadingState";
import { ProvenanceBadge } from "../ui/ProvenanceBadge";
import { useHistoricalConditions } from "../../hooks/useHistoricalConditions";
import {
  confidenceLabel,
  confidenceTone,
  formatDate,
} from "../../utils/format";
import {
  ForecastWeatherChart,
  ObservedAqiTrendChart,
  RainfallHistoryChart,
} from "./HistoricalCharts";
import {
  buildRainfallChartRows,
  directionTone,
  finiteNumber,
  formatCoverage,
  formatDirectionLabel,
  formatHumanList,
  formatMetric,
  formatSignedMetric,
  formatTimestamp,
  formatTransportDirection,
  formatTrendChange,
  formatWindDirection,
} from "./historicalUtils";
import type {
  HistoricalConditionsResponse,
  HistoricalValueTrend,
  HistoricalWeatherSlot,
  HistoricalWindCloudWindow,
} from "../../types";

function windowLabel(label: string): string {
  switch (label) {
    case "24h":
      return "Previous 24h";
    case "3d":
      return "Previous 3 days";
    case "7d":
      return "Previous 7 days";
    case "14d":
      return "Previous 14 days";
    case "30d":
      return "Previous 30 days";
    default:
      return label;
  }
}

function humanizeField(field: string): string {
  const spaced = field.replace(/_/g, " ");
  return spaced.charAt(0).toUpperCase() + spaced.slice(1);
}

function MissingText({ children = "Unavailable" }: { children?: string }) {
  return <span className="text-muted">{children}</span>;
}

function WeatherSlotDetails({
  slot,
  title,
}: {
  slot: HistoricalWeatherSlot | null | undefined;
  title: string;
}) {
  if (!slot?.available) {
    return (
      <div className="rounded-md border border-line bg-surface p-3">
        <p className="text-xs font-medium uppercase tracking-wide text-muted">{title}</p>
        <p className="mt-1 text-sm text-muted">Unavailable. No weather value is invented.</p>
      </div>
    );
  }
  return (
    <div className="rounded-md border border-line bg-surface p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs font-medium uppercase tracking-wide text-muted">{title}</p>
        <ProvenanceBadge kind="modelled" />
      </div>
      <dl className="mt-2 grid gap-2 text-xs sm:grid-cols-2">
        <div>
          <dt className="text-muted">Temperature</dt>
          <dd className="text-ink">{formatMetric(slot.temperature_2m, 1, "°C")}</dd>
        </div>
        <div>
          <dt className="text-muted">Relative humidity</dt>
          <dd className="text-ink">{formatMetric(slot.relative_humidity_2m, 0, "%")}</dd>
        </div>
        <div>
          <dt className="text-muted">Dew point</dt>
          <dd className="text-ink">{formatMetric(slot.dew_point_2m, 1, "°C")}</dd>
        </div>
        <div>
          <dt className="text-muted">Temperature–dew point spread</dt>
          <dd className="text-ink">{formatMetric(slot.dew_point_depression_c, 1, "°C")}</dd>
        </div>
        <div>
          <dt className="text-muted">Wind</dt>
          <dd className="text-ink">
            {formatMetric(slot.wind_speed_10m, 1, "km/h")} ·{" "}
            {formatWindDirection(slot.wind_direction_10m)}
          </dd>
        </div>
        <div>
          <dt className="text-muted">Cloud cover</dt>
          <dd className="text-ink">{formatMetric(slot.cloud_cover, 0, "%")}</dd>
        </div>
        <div>
          <dt className="text-muted">Precipitation</dt>
          <dd className="text-ink">{formatMetric(slot.precipitation, 1, "mm")}</dd>
        </div>
        <div>
          <dt className="text-muted">Forecast target</dt>
          <dd className="text-ink">{formatTimestamp(slot.forecast_at)}</dd>
        </div>
      </dl>
      <p className="mt-2 break-anywhere text-xs text-muted">
        Source: {slot.source ?? "Unavailable"}
        {slot.fetched_at ? ` · fetched ${formatDate(slot.fetched_at)}` : ""}
        {slot.is_mock ? " · synthetic mock data" : ""}
      </p>
      {slot.warnings?.length > 0 && (
        <ul className="mt-1 list-disc pl-5 text-xs text-muted">
          {slot.warnings.map((warning) => (
            <li key={warning}>{warning}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

function TrendRow({
  metric,
  trend,
  digits,
  unit,
}: {
  metric: string;
  trend: HistoricalValueTrend | null | undefined;
  digits: number;
  unit: string;
}) {
  const available = Boolean(trend?.available);
  const direction = trend?.direction ?? "insufficient_data";
  const period =
    trend?.first_at || trend?.last_at
      ? `${formatTimestamp(trend?.first_at)} → ${formatTimestamp(trend?.last_at)}`
      : "Unavailable";
  return (
    <tr className="border-b border-line last:border-0">
      <th scope="row" className="px-2 py-2 text-left font-medium text-ink">
        {metric}
      </th>
      <td className="px-2 py-2 text-ink">
        {available ? formatTrendChange(trend, digits, unit) : <MissingText>Insufficient historical coverage</MissingText>}
      </td>
      <td className="px-2 py-2">
        <Badge tone={directionTone(direction)}>{formatDirectionLabel(direction)}</Badge>
      </td>
      <td className="px-2 py-2 text-muted">
        {available ? formatMetric(trend?.sample_count, 0) : "Unavailable"}
      </td>
      <td className="px-2 py-2 text-muted">{available ? period : "Unavailable"}</td>
    </tr>
  );
}

function WindCloudBlock({
  label,
  window,
}: {
  label: string;
  window: HistoricalWindCloudWindow | null | undefined;
}) {
  const available = Boolean(window?.available);
  const direction = window?.wind_direction;
  const warnings = Array.isArray(window?.warnings) ? window.warnings : [];
  return (
    <div className="min-w-0 rounded-md border border-line bg-surface p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-semibold text-ink">{label}</h3>
        <Badge tone={available ? "info" : "neutral"}>
          {available ? "Modelled forecast history" : "Unavailable"}
        </Badge>
      </div>
      <dl className="mt-3 grid gap-2 text-xs sm:grid-cols-2">
        <div>
          <dt className="text-muted">Average wind speed</dt>
          <dd className="text-ink">{formatMetric(window?.wind_speed_mean_kmh, 1, "km/h")}</dd>
        </div>
        <div>
          <dt className="text-muted">Maximum hourly wind speed</dt>
          <dd className="text-ink">{formatMetric(window?.wind_speed_max_kmh, 1, "km/h")}</dd>
        </div>
        <div>
          <dt className="text-muted">Wind from</dt>
          <dd className="text-ink">
            {formatWindDirection(
              direction?.dominant_direction_deg,
              direction?.dominant_direction_cardinal
            )}
          </dd>
        </div>
        <div>
          <dt className="text-muted">Possible transport</dt>
          <dd className="text-ink">{formatTransportDirection(direction)}</dd>
        </div>
        <div>
          <dt className="text-muted">Cloud cover mean</dt>
          <dd className="text-ink">{formatMetric(window?.cloud_cover_mean_percent, 0, "%")}</dd>
        </div>
        <div>
          <dt className="text-muted">Cloud cover max</dt>
          <dd className="text-ink">{formatMetric(window?.cloud_cover_max_percent, 0, "%")}</dd>
        </div>
      </dl>
      <p className="mt-2 text-xs text-muted">
        Wind coverage: {formatCoverage(window?.wind_speed_available_hours, window?.expected_hours)} · Cloud coverage:{" "}
        {formatCoverage(window?.cloud_cover_available_hours, window?.expected_hours)}
      </p>
      <p className="mt-1 text-xs text-muted">
        Maximum hourly wind speed is not a gust measurement; gust measurements are not provided.
        Wind direction is where wind comes from; transport is the opposite direction and is not proof of pollution cause.
      </p>
      {direction?.available && finiteNumber(direction.direction_consistency) !== null && (
        <p className="mt-1 text-xs text-muted">
          Direction consistency index: {formatMetric(direction.direction_consistency, 2)} (0–1, calculated summary).
        </p>
      )}
      {window?.is_mock && <p className="mt-1 text-xs text-warn">Synthetic mock data.</p>}
      {warnings.length > 0 && (
        <ul className="mt-1 list-disc pl-5 text-xs text-muted">
          {warnings.map((warning) => (
            <li key={warning}>{warning}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

function CoverageTable({ data }: { data: HistoricalConditionsResponse }) {
  const history = data.historical_data;
  const labels = Array.isArray(data.windows) ? data.windows : [];
  if (!history || labels.length === 0) {
    return <p className="text-sm text-muted">Historical coverage is unavailable.</p>;
  }
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[720px] text-sm">
        <caption className="sr-only">
          Historical data coverage for each window: observed CPCB AQI records, modelled forecast snapshots and modelled forecast weather.
        </caption>
        <thead className="border-b border-line bg-surface">
          <tr>
            <th scope="col" className="px-3 py-2 text-left font-medium text-muted">Window</th>
            <th scope="col" className="px-3 py-2 text-left font-medium text-muted">Observed CPCB AQI</th>
            <th scope="col" className="px-3 py-2 text-left font-medium text-muted">Modelled forecast snapshots</th>
            <th scope="col" className="px-3 py-2 text-left font-medium text-muted">Modelled forecast weather</th>
          </tr>
        </thead>
        <tbody>
          {labels.map((label) => {
            const window = history.windows?.[label];
            const obs = window?.observations;
            const snap = window?.forecast_snapshots;
            const weather = window?.historical_forecast_weather;
            return (
              <tr key={label} className="border-b border-line align-top last:border-0">
                <th scope="row" className="px-3 py-2 text-left font-medium text-ink">{windowLabel(label)}</th>
                <td className="px-3 py-2 text-xs text-muted">
                  <span className="block text-ink">{formatCoverage(obs?.covered_hours, obs?.expected_hours, obs?.coverage_ratio)}</span>
                  <span>{obs ? `${obs.missing_intervals?.length ?? 0} missing interval(s)` : "Unavailable"}</span>
                  {obs?.is_stale && <span className="block text-warn">Stale records retained and flagged.</span>}
                  {obs?.contains_mock_data && <span className="block text-warn">Synthetic mock records.</span>}
                </td>
                <td className="px-3 py-2 text-xs text-muted">
                  <span className="block text-ink">{formatCoverage(snap?.covered_hours, snap?.expected_hours, snap?.coverage_ratio)}</span>
                  <span>{snap ? `${snap.missing_intervals?.length ?? 0} missing interval(s)` : "Unavailable"}</span>
                  {snap && (
                    <span className="block">
                      {snap.deduped_target_hour_count} target hours deduplicated · {snap.excluded_runs_after_target} later run(s) excluded
                    </span>
                  )}
                </td>
                <td className="px-3 py-2 text-xs text-muted">
                  <span className="block text-ink">{formatCoverage(weather?.hours_with_any_weather, weather?.expected_hours, weather?.coverage_ratio)}</span>
                  <span>{weather ? `${weather.missing_intervals?.length ?? 0} missing interval(s)` : "Unavailable"}</span>
                  {weather && !weather.observed_weather_available && (
                    <span className="block">Modelled forecast history; observed weather is not stored.</span>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export function HistoricalConditionsSection({
  groundId,
  practiceHorizonHours = 24,
}: {
  groundId: string;
  practiceHorizonHours?: number;
}) {
  const { data, loading, error, reload } = useHistoricalConditions(
    groundId,
    practiceHorizonHours
  );

  if (!groundId) return null;

  const heading = "Historical environmental intelligence";

  return (
    <section
      id="historical-conditions"
      aria-labelledby="historical-conditions-heading"
      className="scroll-mt-20 space-y-4"
    >
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <h2 id="historical-conditions-heading" className="font-display text-2xl text-ink">
            {heading}
          </h2>
          <p className="mt-1 max-w-3xl text-sm text-muted">
            Previous 24 hours to 30 days of environmental context. Observed CPCB AQI, modelled forecast
            snapshots and current forecast values stay separate. Heuristics are experimental.
          </p>
        </div>
        <Button type="button" variant="secondary" size="sm" onClick={reload} aria-label="Refresh historical conditions">
          <RefreshCw className="h-4 w-4" aria-hidden="true" />
          Refresh
        </Button>
      </div>

      {loading && (
        <Card className="min-w-0">
          <div role="status" aria-live="polite">
            <LoadingState message="Loading historical environmental intelligence..." />
            <div className="mt-4 grid gap-4 md:grid-cols-2" aria-hidden="true">
              {Array.from({ length: 4 }).map((_, index) => (
                <div key={index} className="h-24 animate-pulse rounded-lg border border-line bg-surface" />
              ))}
            </div>
          </div>
        </Card>
      )}

      {!loading && error && (
        <Card className="min-w-0">
          <Alert tone="warn" title={error.title}>
            {error.message}
          </Alert>
          <div className="mt-3">
            <Button type="button" variant="secondary" onClick={reload}>
              Retry historical conditions
            </Button>
          </div>
        </Card>
      )}

      {!loading && !error && !data && (
        <Card className="min-w-0">
          <EmptyState
            headingLevel={3}
            title="Historical conditions unavailable"
            description="No historical environmental response is available for this ground. No values are invented."
            action={
              <Button type="button" variant="secondary" onClick={reload}>
                Retry historical conditions
              </Button>
            }
          />
        </Card>
      )}

      {!loading && !error && data && (
        <HistoricalConditionsContent data={data} />
      )}
    </section>
  );
}

function HistoricalConditionsContent({ data }: { data: HistoricalConditionsResponse }) {
  const air = data.air_quality_trend;
  const dew = data.dew_and_ground_moisture;
  const regional = dew?.regional_atmospheric_dew_potential;
  const context = regional?.historical_context;
  const currentForecast = context?.current_conditions;
  const previousNight = context?.previous_night;
  const rainfall = context?.recent_rainfall;
  const windCloud = context?.recent_wind_and_cloud;
  const heat = data.heat_persistence;
  const history = data.historical_data;
  const quality = data.data_quality;
  const provenance = data.provenance;
  const practice = data.cricket_practice_impact;
  const mock = Boolean(
    air?.contains_mock_data ||
      dew?.contains_mock_data ||
      heat?.contains_mock_data ||
      provenance?.observations?.contains_mock_data ||
      provenance?.forecast_snapshots?.contains_mock_data ||
      provenance?.current_forecast?.is_mock
  );
  const qualityConfidence = quality?.confidence;
  const observedSources = provenance?.observations?.sources?.join(", ") || "Unavailable";
  const snapshotSources = provenance?.forecast_snapshots?.sources?.join(", ") || "Unavailable";
  const rainfallRows = buildRainfallChartRows(rainfall);
  const current = air?.current_observations;
  const directions = heat?.temperature_trends;
  const streaks = heat?.consecutive_hot_days_and_nights;
  const expectedPeriod = heat?.expected_practice_period;
  const forecastConditions = heat?.forecast_conditions;
  const heatIndex = heat?.official_heat_index;
  const groundExposure = heat?.ground_exposure_and_surface;
  const irrigation = dew?.ground_specific_dew_susceptibility?.reported_irrigation;
  const susceptibility = dew?.ground_specific_dew_susceptibility;
  const moisture = dew?.actual_ground_moisture;
  const groundCharacteristics = dew?.ground_characteristics;
  const heatLevel = typeof heat?.heat_persistence_level === "string" ? heat.heat_persistence_level : "indeterminate";
  const heatLevelTone =
    heatLevel === "high" ? "warn" : heatLevel === "moderate" ? "warn" : heatLevel === "low" ? "success" : "neutral";
  const prev24 = heat?.previous_24h;
  const airDirection = typeof air?.direction === "string" ? air.direction : "insufficient_data";
  const hotDays = streaks?.hot_days;
  const hotNights = streaks?.hot_nights;
  const currentWind24 = windCloud?.["24h"];

  const activityKeys: Array<"batting" | "bowling" | "fielding" | "general_practice"> = [
    "batting",
    "bowling",
    "fielding",
    "general_practice",
  ];

  return (
    <div className="space-y-4">
      <Card className="min-w-0">
        <CardHeader
          title="Historical coverage and provenance"
          description="Coverage, sources, timestamps and freshness for the five historical windows."
          action={<ProvenanceBadge kind="calculated" />}
        />
        {mock && (
          <Alert tone="warn" title="Synthetic mock data">
            One or more historical sources use synthetic mock data. Check each section label before use.
          </Alert>
        )}
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <Badge tone={confidenceTone(qualityConfidence?.level ?? "unknown")}>
            Historical confidence: {confidenceLabel(qualityConfidence?.level ?? "unknown")}
          </Badge>
          <Badge tone="neutral">Practice horizon: {formatMetric(data.practice_horizon_hours, 0, "h")}</Badge>
          <Badge tone="neutral">Generated: {formatTimestamp(data.generated_at)}</Badge>
          <Badge tone={qualityConfidence?.level === "low" ? "warn" : "info"}>
            {qualityConfidence?.level === "low" ? "Limited historical evidence" : "Confidence is heuristic, not a probability"}
          </Badge>
        </div>
        <div className="mt-4">
          <CoverageTable data={data} />
        </div>
        <p className="mt-3 break-anywhere text-xs text-muted">
          Observed source: {observedSources}
          {provenance?.observations?.latest_observed_at
            ? ` · latest ${formatDate(provenance.observations.latest_observed_at)}`
            : ""}
          {" · "}Modelled snapshot source: {snapshotSources}
          {provenance?.forecast_snapshots?.latest_fetched_at
            ? ` · latest fetch ${formatDate(provenance.forecast_snapshots.latest_fetched_at)}`
            : ""}
        </p>
        <details className="mt-3 rounded-md border border-line bg-surface p-3">
          <summary className="cursor-pointer text-sm font-medium text-ink">
            Time alignment, provenance and data-quality notes
          </summary>
          <div className="mt-3 space-y-2 text-xs text-muted">
            {history?.time_alignment && (
              <p>
                Reference time {formatTimestamp(history.time_alignment.reference_time)}. Hourly grid offset:
                minute {formatMetric(history.time_alignment.slot_minute, 0)}, second{" "}
                {formatMetric(history.time_alignment.slot_second, 0)} ({history.time_alignment.slot_offset_source}).
                {" "}{history.time_alignment.window_definition}
              </p>
            )}
            <p>{quality?.observed_vs_forecast ?? "Observed and forecast data are kept separate."}</p>
            <p>{quality?.aqi_scale ?? "Observed CPCB AQI uses the Indian CPCB scale and is not mixed with US AQI."}</p>
            <p>{quality?.missing_values ?? "Missing values remain unavailable and are never zero-filled."}</p>
            <p>{quality?.forecast_not_observation ?? "Forecast and historical forecast snapshot values are modelled, not observed readings."}</p>
            <p>{quality?.double_counting ?? "Forecast snapshots are deduplicated per target hour."}</p>
            <p>{quality?.regional_vs_ground ?? "Regional weather is not adjusted per ground."}</p>
            <p>{quality?.heuristic_label ?? "Heuristics are experimental until validated."}</p>
            <p>{quality?.official_heat_index ?? "No official heat index is calculated."}</p>
            <p>{quality?.causation ?? "Historical weather is context only and does not prove pollution cause."}</p>
            {qualityConfidence?.basis?.length > 0 && (
              <ul className="list-disc pl-5">
                {qualityConfidence.basis.map((basis) => (
                  <li key={basis}>{basis}</li>
                ))}
              </ul>
            )}
            {history?.notes?.map((note) => (
              <p key={note}>{note}</p>
            ))}
            {data.provenance?.truncation &&
              (data.provenance.truncation.observations_truncated ||
                data.provenance.truncation.forecast_snapshots_truncated) && (
                <p className="text-warn">Historical record pagination was truncated; coverage may be incomplete.</p>
              )}
          </div>
        </details>
      </Card>

      <Card className="min-w-0">
        <CardHeader
          title="Air quality history"
          description="Observed CPCB AQI and modelled forecast pollutant trends are shown separately and never mixed."
          action={
            <div className="flex flex-wrap gap-2">
              <ProvenanceBadge kind="observed" />
              <ProvenanceBadge kind="modelled" />
            </div>
          }
        />
        {current?.available ? (
          <div className="rounded-md border border-line bg-surface p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-xs font-medium uppercase tracking-wide text-muted">
                Latest observed CPCB AQI
              </p>
              <Badge tone={current.is_stale ? "warn" : "success"}>
                {current.is_stale ? "Stale observation" : "Observed"}
              </Badge>
            </div>
            <p className="mt-1 text-2xl font-bold tabular text-ink">
              {formatMetric(current.cpcb_aqi, 0)}
            </p>
            <p className="text-sm text-muted">
              Indian CPCB scale (0–500) · {current.station_name ?? "Station unavailable"}
            </p>
            <dl className="mt-3 grid gap-2 text-xs sm:grid-cols-3">
              <div>
                <dt className="text-muted">PM2.5 sub-index</dt>
                <dd className="text-ink">{formatMetric(current.pm2_5_subindex, 0)}</dd>
              </div>
              <div>
                <dt className="text-muted">PM10 sub-index</dt>
                <dd className="text-ink">{formatMetric(current.pm10_subindex, 0)}</dd>
              </div>
              <div>
                <dt className="text-muted">NO2 sub-index (if available)</dt>
                <dd className="text-ink">{formatMetric(current.no2_subindex, 0)}</dd>
              </div>
            </dl>
            <p className="mt-2 break-anywhere text-xs text-muted">
              Observed {formatTimestamp(current.observed_at)} · Source: {current.source ?? "Unavailable"} (
              {current.source_type ?? "unavailable"}) · Age:{" "}
              {formatMetric(current.data_age_minutes, 0, "min old")}
            </p>
            {current.is_mock && (
              <p className="mt-1 text-xs text-warn">Synthetic mock observation; not a real CPCB reading.</p>
            )}
            {current.warnings?.length > 0 && (
              <ul className="mt-1 list-disc pl-5 text-xs text-muted">
                {current.warnings.map((warning) => (
                  <li key={warning}>{warning}</li>
                ))}
              </ul>
            )}
          </div>
        ) : (
          <div className="rounded-md border border-dashed border-line bg-surface p-3">
            <p className="text-sm font-medium text-ink">No observed CPCB AQI is available.</p>
            <p className="mt-1 text-xs text-muted">
              {current?.note || "Observed air quality is unavailable for this ground. Missing values stay unavailable and are not shown as zero."}
            </p>
          </div>
        )}

        <div className="mt-4 flex flex-wrap items-center gap-2">
          <span className="text-sm font-medium text-ink">Historical pollution direction:</span>
          <Badge tone={directionTone(airDirection)}>{formatDirectionLabel(airDirection)}</Badge>
          <ProvenanceBadge kind={airDirection === "insufficient_data" ? "insufficient" : "experimental"} />
          {air?.direction_basis && (
            <span className="text-xs text-muted">Basis: {air.direction_basis.replace(/_/g, " ")}</span>
          )}
        </div>
        <p className="mt-1 text-xs text-muted">
          Weather and wind are context only. Historical weather alone does not prove the cause of pollution changes.
        </p>

        <div className="mt-4 space-y-4">
          <div>
            <h3 className="flex flex-wrap items-center gap-2 text-sm font-semibold text-ink">
              Observed CPCB trends <ProvenanceBadge kind="observed" />
            </h3>
            <p className="mt-1 text-xs text-muted">
              Indian CPCB AQI scale (0–500), lower values are improving. Pollutant values are CPCB sub-indices, not concentrations.
            </p>
            <div className="mt-2 overflow-x-auto">
              <table className="w-full min-w-[680px] text-xs">
                <caption className="sr-only">Observed CPCB AQI and PM2.5 and PM10 sub-index trends for 24 hours and 7 days</caption>
                <thead className="border-b border-line bg-surface">
                  <tr>
                    <th scope="col" className="px-2 py-2 text-left font-medium text-muted">Metric</th>
                    <th scope="col" className="px-2 py-2 text-left font-medium text-muted">Earlier → recent half</th>
                    <th scope="col" className="px-2 py-2 text-left font-medium text-muted">Direction</th>
                    <th scope="col" className="px-2 py-2 text-left font-medium text-muted">Samples</th>
                    <th scope="col" className="px-2 py-2 text-left font-medium text-muted">Observed period</th>
                  </tr>
                </thead>
                <tbody>
                  {(["24h", "7d"] as const).map((label) => {
                    const trendWindow = air?.trends?.[label];
                    return [
                      <tr key={`${label}-heading`} className="bg-surface/60">
                        <th colSpan={5} scope="colgroup" className="px-2 py-1.5 text-left font-semibold text-muted">
                          {windowLabel(label)}
                        </th>
                      </tr>,
                      <TrendRow key={`${label}-aqi`} metric="Observed CPCB AQI" trend={trendWindow?.observed_cpcb_aqi} digits={0} unit="" />,
                      <TrendRow key={`${label}-pm25`} metric="Observed PM2.5 sub-index" trend={trendWindow?.observed_pm2_5_subindex} digits={0} unit="" />,
                      <TrendRow key={`${label}-pm10`} metric="Observed PM10 sub-index" trend={trendWindow?.observed_pm10_subindex} digits={0} unit="" />,
                    ];
                  })}
                </tbody>
              </table>
            </div>
            <div className="mt-3">
              <h4 className="text-xs font-medium uppercase tracking-wide text-muted">
                Observed CPCB AQI trend summary chart
              </h4>
              <div className="mt-2">
                <ObservedAqiTrendChart trends={air?.trends} />
              </div>
            </div>
          </div>

          <div>
            <h3 className="flex flex-wrap items-center gap-2 text-sm font-semibold text-ink">
              Modelled forecast particle trends <ProvenanceBadge kind="modelled" />
            </h3>
            <p className="mt-1 text-xs text-muted">
              Forecast PM2.5 and PM10 concentrations in µg/m³ from deduplicated historical forecast snapshots.
              These are modelled forecasts, not observed readings and not observed CPCB AQI.
            </p>
            <div className="mt-2 overflow-x-auto">
              <table className="w-full min-w-[680px] text-xs">
                <caption className="sr-only">Modelled forecast PM2.5 and PM10 concentration trends for 24 hours and 7 days</caption>
                <thead className="border-b border-line bg-surface">
                  <tr>
                    <th scope="col" className="px-2 py-2 text-left font-medium text-muted">Metric</th>
                    <th scope="col" className="px-2 py-2 text-left font-medium text-muted">Earlier → recent half</th>
                    <th scope="col" className="px-2 py-2 text-left font-medium text-muted">Direction</th>
                    <th scope="col" className="px-2 py-2 text-left font-medium text-muted">Samples</th>
                    <th scope="col" className="px-2 py-2 text-left font-medium text-muted">Forecast target period</th>
                  </tr>
                </thead>
                <tbody>
                  {(["24h", "7d"] as const).map((label) => {
                    const trendWindow = air?.trends?.[label];
                    return [
                      <tr key={`${label}-model-heading`} className="bg-surface/60">
                        <th colSpan={5} scope="colgroup" className="px-2 py-1.5 text-left font-semibold text-muted">
                          {windowLabel(label)}
                        </th>
                      </tr>,
                      <TrendRow key={`${label}-model-pm25`} metric="Modelled forecast PM2.5" trend={trendWindow?.modelled_forecast_pm2_5} digits={1} unit="µg/m³" />,
                      <TrendRow key={`${label}-model-pm10`} metric="Modelled forecast PM10" trend={trendWindow?.modelled_forecast_pm10} digits={1} unit="µg/m³" />,
                    ];
                  })}
                </tbody>
              </table>
            </div>
          </div>
        </div>

        <details className="mt-3 rounded-md border border-line bg-surface p-3">
          <summary className="cursor-pointer text-sm font-medium text-ink">
            Patterns, sudden changes and air-quality notes
          </summary>
          <div className="mt-3 space-y-2 text-xs text-muted">
            <p>
              Persistent pollution pattern threshold: CPCB AQI ≥{" "}
              {formatMetric(air?.persistent_pollution_patterns?.threshold_cpcb_aqi, 0)}.{" "}
              {air?.persistent_pollution_patterns?.available
                ? `${air.persistent_pollution_patterns.run_count} run(s), longest ${air.persistent_pollution_patterns.longest_run_count} consecutive record(s).`
                : "Insufficient observed historical coverage."}
            </p>
            <p>
              Sudden changes in observed CPCB AQI (7d):{" "}
              {formatMetric(air?.sudden_changes?.observed_cpcb_aqi_7d?.event_count, 0)} event(s).
              Sudden changes in modelled forecast PM2.5 (7d):{" "}
              {formatMetric(air?.sudden_changes?.modelled_forecast_pm2_5_7d?.event_count, 0)} event(s).
              Thresholds and events are experimental heuristics on available points only.
            </p>
            {air?.persistent_pollution_patterns?.runs?.slice(0, 3).map((run) => (
              <p key={`${run.start}-${run.end}`}>
                Persistent run {formatTimestamp(run.start)} → {formatTimestamp(run.end)}: {run.count} record(s), max CPCB AQI{" "}
                {formatMetric(run.max_cpcb_aqi, 0)}.
              </p>
            ))}
            {air?.direction_note && <p>{air.direction_note}</p>}
            {air?.causation_note && <p>{air.causation_note}</p>}
            {air?.notes?.map((note) => (
              <p key={note}>{note}</p>
            ))}
            {air?.current_observations?.warnings?.map((warning) => (
              <p key={`air-warning-${warning}`}>{warning}</p>
            ))}
          </div>
        </details>
      </Card>

      <Card className="min-w-0">
        <CardHeader
          title="Rainfall history"
          description="Rolling precipitation totals from modelled forecast snapshots, not observed rainfall. The 24h, 3d and 7d windows overlap and are not additive."
          action={<ProvenanceBadge kind="modelled" />}
        />
        <div className="grid gap-3 sm:grid-cols-3">
          {rainfallRows.map((row) => (
            <div key={row.key} className="rounded-md border border-line bg-surface p-3">
              <p className="text-xs font-medium uppercase tracking-wide text-muted">{row.label}</p>
              <p className="mt-1 text-xl font-bold tabular text-ink">
                {row.accumulation !== null ? formatMetric(row.accumulation, 1, "mm") : "Unavailable"}
              </p>
              <Badge tone={!row.available ? "neutral" : row.complete ? "success" : "warn"}>
                {!row.available ? "Unavailable" : row.complete ? "Complete coverage" : "Partial coverage"}
              </Badge>
              <p className="mt-2 text-xs text-muted">Coverage: {row.coverage}</p>
              <p className="mt-1 text-xs text-muted">
                Source: {rainfall?.[row.key]?.sources?.join(", ") || "Unavailable"}
                {rainfall?.[row.key]?.is_mock ? " · synthetic mock" : ""}
              </p>
              {row.warnings.length > 0 && (
                <ul className="mt-1 list-disc pl-5 text-xs text-muted">
                  {row.warnings.map((warning) => (
                    <li key={warning}>{warning}</li>
                  ))}
                </ul>
              )}
            </div>
          ))}
        </div>
        <div className="mt-4">
          <h3 className="text-xs font-medium uppercase tracking-wide text-muted">
            Modelled forecast rainfall by rolling window (mm)
          </h3>
          <div className="mt-2">
            <RainfallHistoryChart rainfall={rainfall} windows={history?.windows} />
          </div>
        </div>
      </Card>

      <Card className="min-w-0">
        <CardHeader
          title="Wind and cloud conditions"
          description="Regional wind and cloud history from modelled forecast snapshots, not observed measurements."
          action={<ProvenanceBadge kind="modelled" />}
        />
        <div className="grid gap-3 md:grid-cols-2">
          <WindCloudBlock label="Previous 24 hours" window={windCloud?.["24h"]} />
          <WindCloudBlock label="Previous 7 days" window={windCloud?.["7d"]} />
        </div>
      </Card>

      <Card className="min-w-0">
        <CardHeader
          title="Heat persistence"
          description="Historical heat values are modelled forecast snapshots, not observed weather. Heuristic indicators are experimental and are not an official heat index or WBGT."
          action={
            <div className="flex flex-wrap gap-2">
              <ProvenanceBadge kind="modelled" />
              <ProvenanceBadge kind="experimental" />
            </div>
          }
        />
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone={heatLevelTone}>Heat persistence: {heatLevel}</Badge>
          <ProvenanceBadge kind="calculated" />
          <span className="text-xs text-muted">Experimental screening level, not an official heat category.</span>
        </div>
        {heat?.heat_persistence_basis?.length > 0 && (
          <ul className="mt-2 list-disc pl-5 text-xs text-muted">
            {heat.heat_persistence_basis.map((basis) => (
              <li key={basis}>{basis}</li>
            ))}
          </ul>
        )}
        <div className="mt-3 rounded-md border border-line bg-surface p-3 text-xs text-muted">
          <span className="font-medium text-ink">Official heat index:</span>{" "}
          {heatIndex === null || heatIndex === undefined ? "Not calculated" : formatMetric(heatIndex, 1)}
          <p className="mt-1">{heat?.heat_index_note ?? "No official heat index is calculated."}</p>
        </div>

        <div className="mt-4 grid gap-3 md:grid-cols-2">
          <div className="min-w-0 rounded-md border border-line bg-surface p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-sm font-semibold text-ink">Previous 24 hours</h3>
              <ProvenanceBadge kind="modelled" />
            </div>
            <dl className="mt-2 grid grid-cols-2 gap-2 text-xs">
              <div>
                <dt className="text-muted">Maximum temperature</dt>
                <dd className="text-ink">{formatMetric(prev24?.max_temperature_c, 1, "°C")}</dd>
              </div>
              <div>
                <dt className="text-muted">Minimum temperature</dt>
                <dd className="text-ink">{formatMetric(prev24?.min_temperature_c, 1, "°C")}</dd>
              </div>
              <div>
                <dt className="text-muted">Mean temperature</dt>
                <dd className="text-ink">{formatMetric(prev24?.mean_temperature_c, 1, "°C")}</dd>
              </div>
              <div>
                <dt className="text-muted">Coverage</dt>
                <dd className="text-ink">{formatCoverage(prev24?.covered_hours, prev24?.expected_hours, prev24?.coverage_ratio)}</dd>
              </div>
            </dl>
            <p className="mt-2 text-xs text-muted">
              {prev24?.note ?? "Modelled forecast history, not observed weather."}
            </p>
            {prev24?.is_mock && <p className="mt-1 text-xs text-warn">Synthetic mock data.</p>}
            {prev24?.warnings?.length > 0 && (
              <ul className="mt-1 list-disc pl-5 text-xs text-muted">
                {prev24.warnings.map((warning) => (
                  <li key={warning}>{warning}</li>
                ))}
              </ul>
            )}
          </div>
          <div className="min-w-0 space-y-3">
            {(["3d", "7d"] as const).map((label) => {
              const trend = directions?.[label];
              const available = Boolean(trend?.available);
              return (
                <div key={label} className="rounded-md border border-line bg-surface p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h3 className="text-sm font-semibold text-ink">{windowLabel(label)} temperature trend</h3>
                    <Badge tone={directionTone(trend?.direction)}>
                      {available ? formatDirectionLabel(trend?.direction) : "Insufficient historical coverage"}
                    </Badge>
                  </div>
                  <p className="mt-1 text-xs text-muted">
                    {available
                      ? `Earlier mean ${formatMetric(trend?.earlier_mean_temperature_c, 1, "°C")} → recent mean ${formatMetric(
                          trend?.recent_mean_temperature_c,
                          1,
                          "°C"
                        )} (${formatSignedMetric(trend?.change_c, 1, "°C")})`
                      : "Insufficient historical coverage."}
                  </p>
                  <p className="mt-1 text-xs text-muted">
                    Coverage: {formatCoverage(trend?.sample_count, trend?.expected_hours, trend?.coverage_ratio)} · min{" "}
                    {formatMetric(trend?.min_temperature_c, 1, "°C")} · max {formatMetric(trend?.max_temperature_c, 1, "°C")}
                  </p>
                  <p className="mt-1 text-xs text-muted">{trend?.note ?? "Experimental heuristic."}</p>
                </div>
              );
            })}
          </div>
        </div>

        <div className="mt-4 grid gap-3 md:grid-cols-2">
          {[
            { key: "hot_days", title: "Consecutive hot days", streak: hotDays },
            { key: "hot_nights", title: "Consecutive hot nights", streak: hotNights },
          ].map(({ key, title, streak }) => (
            <div key={key} className="min-w-0 rounded-md border border-line bg-surface p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-sm font-semibold text-ink">{title}</h3>
                <Badge tone={finiteNumber(streak?.current_streak) ? "warn" : "neutral"}>
                  Current streak: {formatMetric(streak?.current_streak, 0, "day(s)")}
                </Badge>
              </div>
              <dl className="mt-2 grid grid-cols-2 gap-2 text-xs">
                <div>
                  <dt className="text-muted">Longest streak in 7-day history</dt>
                  <dd className="text-ink">{formatMetric(streak?.longest_streak, 0)} day(s)</dd>
                </div>
                <div>
                  <dt className="text-muted">Hot days counted</dt>
                  <dd className="text-ink">{formatMetric(streak?.hot_count, 0)}</dd>
                </div>
                <div>
                  <dt className="text-muted">Threshold</dt>
                  <dd className="text-ink">{formatMetric(streak?.threshold_c, 1, "°C")}</dd>
                </div>
                <div>
                  <dt className="text-muted">Complete days evaluated</dt>
                  <dd className="text-ink">{formatMetric(streak?.complete_days_evaluated, 0)}</dd>
                </div>
              </dl>
              <p className="mt-2 text-xs text-muted">
                Rule: {streak?.rule ?? "Daily temperature screening rule"}.
                Incomplete days excluded: {streak?.incomplete_days?.length ? formatHumanList(streak.incomplete_days) : "None"}.
              </p>
              <p className="mt-1 text-xs text-muted">
                Experimental screening on historical forecast snapshots, not official heat categories.
              </p>
            </div>
          ))}
        </div>

        <div className="mt-4 rounded-md border border-line bg-surface p-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-ink">Expected practice-period conditions</h3>
            <ProvenanceBadge kind="modelled" />
          </div>
          <p className="mt-1 text-xs text-muted">
            Horizon {formatMetric(expectedPeriod?.horizon_hours, 0, "h")} · {formatTimestamp(expectedPeriod?.start)} to{" "}
            {formatTimestamp(expectedPeriod?.end)} · Hours with weather:{" "}
            {formatMetric(expectedPeriod?.hours_with_weather, 0)} of {formatMetric(expectedPeriod?.hours_expected, 0)}
          </p>
          <dl className="mt-2 grid gap-2 text-xs sm:grid-cols-3">
            <div>
              <dt className="text-muted">Temperature min / max / mean</dt>
              <dd className="text-ink">
                {formatMetric(expectedPeriod?.temperature_min_c, 1, "°C")} /{" "}
                {formatMetric(expectedPeriod?.temperature_max_c, 1, "°C")} /{" "}
                {formatMetric(expectedPeriod?.temperature_mean_c, 1, "°C")}
              </dd>
            </div>
            <div>
              <dt className="text-muted">Relative humidity mean / max</dt>
              <dd className="text-ink">
                {formatMetric(expectedPeriod?.relative_humidity_mean_percent, 0, "%")} /{" "}
                {formatMetric(expectedPeriod?.relative_humidity_max_percent, 0, "%")}
              </dd>
            </div>
            <div>
              <dt className="text-muted">Wind mean / max</dt>
              <dd className="text-ink">
                {formatMetric(expectedPeriod?.wind_speed_mean_kmh, 1, "km/h")} /{" "}
                {formatMetric(expectedPeriod?.wind_speed_max_kmh, 1, "km/h")}
              </dd>
            </div>
            <div>
              <dt className="text-muted">Cloud cover mean</dt>
              <dd className="text-ink">{formatMetric(expectedPeriod?.cloud_cover_mean_percent, 0, "%")}</dd>
            </div>
            <div>
              <dt className="text-muted">Forecast precipitation</dt>
              <dd className="text-ink">
                {formatMetric(expectedPeriod?.precipitation_total_mm, 1, "mm")}{" "}
                {expectedPeriod?.precipitation_complete ? "(complete)" : "(partial coverage)"}
              </dd>
            </div>
            <div>
              <dt className="text-muted">Hot hours ≥ threshold</dt>
              <dd className="text-ink">{formatMetric(expectedPeriod?.hot_hours_count, 0)}</dd>
            </div>
          </dl>
          {expectedPeriod?.heat_persistence_basis?.length > 0 && (
            <p className="mt-2 text-xs text-muted">{expectedPeriod.heat_persistence_basis.join(" ")}</p>
          )}
        </div>

        <div className="mt-4">
          <h3 className="text-xs font-medium uppercase tracking-wide text-muted">
            Upcoming forecast temperature and dew point
          </h3>
          <div className="mt-2">
            <ForecastWeatherChart
              forecastConditions={forecastConditions}
              expectedPracticePeriod={expectedPeriod}
            />
          </div>
        </div>

        <details className="mt-3 rounded-md border border-line bg-surface p-3">
          <summary className="cursor-pointer text-sm font-medium text-ink">
            Heat thresholds, ground exposure, confidence and notes
          </summary>
          <div className="mt-3 space-y-2 text-xs text-muted">
            {heat?.thresholds && (
              <dl className="grid gap-1 sm:grid-cols-2">
                {Object.entries(heat.thresholds).map(([key, value]) => (
                  <div key={key} className="flex justify-between gap-2">
                    <dt>{humanizeField(key)}</dt>
                    <dd className="text-ink">{String(value)}</dd>
                  </div>
                ))}
              </dl>
            )}
            {groundExposure && (
              <div>
                <p className="font-medium text-ink">Ground exposure and surface metadata (reported, not measured)</p>
                <p className="mt-1">
                  Provided: {formatHumanList(groundExposure.provided_fields)} · Missing:{" "}
                  {formatHumanList(groundExposure.missing_fields)}
                </p>
                {groundExposure.values && Object.keys(groundExposure.values).length > 0 && (
                  <ul className="mt-1 list-disc pl-5">
                    {Object.entries(groundExposure.values).map(([key, value]) => (
                      <li key={key}>
                        {humanizeField(key)}: {value === null || value === undefined ? "Not reported" : String(value)}
                      </li>
                    ))}
                  </ul>
                )}
                <p className="mt-1">{groundExposure.note}</p>
              </div>
            )}
            {heat?.confidence?.basis?.length > 0 && (
              <div>
                <p className="font-medium text-ink">Heat confidence: {confidenceLabel(heat.confidence.level ?? "unknown")}</p>
                <ul className="mt-1 list-disc pl-5">
                  {heat.confidence.basis.map((basis) => (
                    <li key={basis}>{basis}</li>
                  ))}
                </ul>
              </div>
            )}
            {heat?.notes?.map((note) => (
              <p key={note}>{note}</p>
            ))}
          </div>
        </details>
      </Card>

      <Card className="min-w-0">
        <CardHeader
          title="Previous-night conditions and dew intelligence"
          description="Most recent completed 18:00–06:00 IST night from modelled forecast snapshots. Regional atmospheric dew potential, ground-specific susceptibility and actual ground moisture are kept separate."
          action={
            <div className="flex flex-wrap gap-2">
              <ProvenanceBadge kind="modelled" />
              <ProvenanceBadge kind="experimental" />
            </div>
          }
        />
        <div className="grid gap-3 lg:grid-cols-2">
          <div className="min-w-0 rounded-md border border-line bg-surface p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-sm font-semibold text-ink">Regional atmospheric dew potential</h3>
              <ProvenanceBadge kind={regional?.available ? "calculated" : "unavailable"} />
            </div>
            {regional?.available ? (
              <>
                <p className="mt-1 text-sm font-medium text-ink">
                  Screening: {regional.screening_label ?? formatMetric(regional.screening_level)}
                </p>
                <p className="mt-1 text-xs text-muted">{regional.summary}</p>
                <p className="mt-1 text-xs text-muted">
                  Source: {regional.source ?? "Unavailable"}
                  {regional.fetched_at ? ` · fetched ${formatDate(regional.fetched_at)}` : ""}
                  {regional.is_mock ? " · synthetic mock data" : ""}
                </p>
              </>
            ) : (
              <p className="mt-1 text-sm text-muted">
                Regional atmospheric dew potential is unavailable. No value is inferred.
              </p>
            )}
            <div className="mt-3 space-y-3">
              <WeatherSlotDetails
                slot={currentForecast}
                title="Current regional conditions (modelled forecast)"
              />
              <div className="rounded-md border border-line bg-panel p-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h4 className="text-sm font-semibold text-ink">Previous local night</h4>
                  <ProvenanceBadge kind="modelled" />
                </div>
                <p className="mt-1 text-xs text-muted">
                  {previousNight ? `${formatTimestamp(previousNight.start)} to ${formatTimestamp(previousNight.end)}` : "Window unavailable"}
                  {" · "}
                  {previousNight?.definition ?? "Most recent completed local night 18:00–06:00 IST."}
                </p>
                {previousNight?.available ? (
                  <>
                    <dl className="mt-2 grid grid-cols-2 gap-2 text-xs sm:grid-cols-3">
                      <div>
                        <dt className="text-muted">Overnight min temperature</dt>
                        <dd className="text-ink">{formatMetric(previousNight.min_temperature_c, 1, "°C")}</dd>
                      </div>
                      <div>
                        <dt className="text-muted">Overnight max temperature</dt>
                        <dd className="text-ink">{formatMetric(previousNight.max_temperature_c, 1, "°C")}</dd>
                      </div>
                      <div>
                        <dt className="text-muted">Mean temperature</dt>
                        <dd className="text-ink">{formatMetric(previousNight.mean_temperature_c, 1, "°C")}</dd>
                      </div>
                      <div>
                        <dt className="text-muted">Mean relative humidity</dt>
                        <dd className="text-ink">{formatMetric(previousNight.mean_relative_humidity_2m, 0, "%")}</dd>
                      </div>
                      <div>
                        <dt className="text-muted">Max relative humidity</dt>
                        <dd className="text-ink">{formatMetric(previousNight.max_relative_humidity_2m, 0, "%")}</dd>
                      </div>
                      <div>
                        <dt className="text-muted">Min temperature–dew point spread</dt>
                        <dd className="text-ink">{formatMetric(previousNight.min_dew_point_depression_c, 1, "°C")}</dd>
                      </div>
                    </dl>
                    <p className="mt-2 text-xs text-muted">
                      Coverage: {formatCoverage(previousNight.covered_hours, previousNight.expected_hours, previousNight.coverage_ratio)} ·{" "}
                      {previousNight.note}
                    </p>
                    {previousNight.is_mock && <p className="mt-1 text-xs text-warn">Synthetic mock data.</p>}
                    {previousNight.warnings?.length > 0 && (
                      <ul className="mt-1 list-disc pl-5 text-xs text-muted">
                        {previousNight.warnings.map((warning) => (
                          <li key={warning}>{warning}</li>
                        ))}
                      </ul>
                    )}
                  </>
                ) : (
                  <p className="mt-2 text-sm text-muted">
                    Previous-night conditions are unavailable. {previousNight?.warnings?.[0] ?? "No values are invented."}
                  </p>
                )}
              </div>
              <div className="rounded-md border border-line bg-panel p-3">
                <h4 className="text-sm font-semibold text-ink">Previous-24h wind and cloud context</h4>
                <p className="mt-1 text-xs text-muted">
                  From modelled forecast history: wind mean{" "}
                  {formatMetric(currentWind24?.wind_speed_mean_kmh, 1, "km/h")}, max hourly wind{" "}
                  {formatMetric(currentWind24?.wind_speed_max_kmh, 1, "km/h")}, cloud cover mean{" "}
                  {formatMetric(currentWind24?.cloud_cover_mean_percent, 0, "%")}, direction{" "}
                  {formatWindDirection(
                    currentWind24?.wind_direction?.dominant_direction_deg,
                    currentWind24?.wind_direction?.dominant_direction_cardinal
                  )}. Wind and cloud conditions affect dew potential as regional context only.
                </p>
              </div>
            </div>
          </div>

          <div className="min-w-0 space-y-3">
            <div className="rounded-md border border-line bg-surface p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-sm font-semibold text-ink">Ground-specific dew susceptibility</h3>
                <ProvenanceBadge kind="calculated" />
              </div>
              {susceptibility ? (
                <>
                  <p className="mt-1 text-sm font-medium text-ink">
                    {susceptibility.screening_summary || formatMetric(susceptibility.status)}
                  </p>
                  <p className="mt-1 text-xs text-muted">
                    No numerical score is produced ({susceptibility.numerical_score === null ? "no score" : "check response"}).
                    {susceptibility.cautious_indicators_present?.length
                      ? ` Reported cautious indicators: ${susceptibility.cautious_indicators_present.join(", ")}.`
                      : " No cautious indicators are reported."}
                  </p>
                  {groundCharacteristics && (
                    <p className="mt-1 text-xs text-muted">
                      Ground characteristics reported:{" "}
                      {formatMetric(groundCharacteristics.provided_count, 0)} of {formatMetric(groundCharacteristics.total_fields, 0)}
                      {groundCharacteristics.provided_fields?.length
                        ? ` (${groundCharacteristics.provided_fields.map(humanizeField).join(", ")})`
                        : ""}.
                    </p>
                  )}
                  {susceptibility.assessment_limited && (
                    <p className="mt-1 text-xs text-warn">
                      Assessment is limited: {susceptibility.missing_data_explanation || "ground information is incomplete."}
                    </p>
                  )}
                </>
              ) : (
                <p className="mt-1 text-sm text-muted">Ground-specific dew susceptibility is unavailable.</p>
              )}
              <div className="mt-3 rounded-md border border-line bg-panel p-3">
                <h4 className="text-sm font-semibold text-ink">Reported irrigation metadata (not a measurement)</h4>
                {irrigation?.available ? (
                  <p className="mt-1 text-xs text-muted">
                    Status: {irrigation.irrigation_status ?? "Not reported"} · Last irrigated:{" "}
                    {formatTimestamp(irrigation.last_irrigated_at)} · Hours since:{" "}
                    {formatMetric(irrigation.hours_since_last_irrigated, 1, "hours")}. This is reported ground metadata,
                    not a measurement; it is not used to infer actual grass wetness.
                  </p>
                ) : (
                  <p className="mt-1 text-xs text-muted">
                    No reported irrigation metadata is available. This is not a ground moisture measurement.
                  </p>
                )}
              </div>
              {susceptibility?.confidence?.basis?.length > 0 && (
                <details className="mt-3 text-xs text-muted">
                  <summary className="cursor-pointer font-medium text-ink">Susceptibility confidence and limitations</summary>
                  <p className="mt-2">Level: {confidenceLabel(susceptibility.confidence.level ?? "unknown")} (heuristic, not a probability)</p>
                  <ul className="mt-1 list-disc pl-5">
                    {susceptibility.confidence.basis.map((basis) => (
                      <li key={basis}>{basis}</li>
                    ))}
                  </ul>
                  {susceptibility.note && <p className="mt-1">{susceptibility.note}</p>}
                </details>
              )}
            </div>

            <div className="rounded-md border border-line bg-surface p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-sm font-semibold text-ink">Actual ground moisture</h3>
                <ProvenanceBadge kind={moisture?.measured ? "observed" : "unavailable"} />
              </div>
              {moisture?.measured ? (
                <p className="mt-1 text-sm text-ink">
                  Measured value: {formatMetric(moisture.value, 1, moisture.unit ?? "")} · Source:{" "}
                  {moisture.source ?? "Unavailable"} · Last measured: {formatTimestamp(moisture.last_measured_at)}
                </p>
              ) : (
                <>
                  <p className="mt-1 text-sm font-medium text-ink">
                    Not measured — actual ground moisture is unavailable.
                  </p>
                  <p className="mt-1 text-xs text-muted">
                    Status: {moisture?.status ?? "not_measured"}. No ground moisture measurement is stored for this ground.
                    Regional humidity and reported irrigation do not prove that the ground is wet.
                  </p>
                </>
              )}
              {moisture?.note && <p className="mt-1 text-xs text-muted">{moisture.note}</p>}
              {moisture?.warnings?.map((warning) => (
                <p key={warning} className="mt-1 text-xs text-warn">{warning}</p>
              ))}
              {moisture?.reported_irrigation_is_not_a_measurement && (
                <p className="mt-1 text-xs text-muted">Reported irrigation is not a moisture measurement.</p>
              )}
            </div>

            {dew?.confidence?.historical_context?.basis?.length > 0 && (
              <details className="rounded-md border border-line bg-surface p-3 text-xs text-muted">
                <summary className="cursor-pointer font-medium text-ink">Historical dew-context confidence</summary>
                <p className="mt-2">
                  Level: {confidenceLabel(dew.confidence.historical_context.level ?? "unknown")} (heuristic, not a probability)
                </p>
                <ul className="mt-1 list-disc pl-5">
                  {dew.confidence.historical_context.basis.map((basis) => (
                    <li key={basis}>{basis}</li>
                  ))}
                </ul>
              </details>
            )}
          </div>
        </div>
        {dew?.notes?.map((note) => (
          <p key={note} className="mt-3 text-xs text-muted">
            {note}
          </p>
        ))}
      </Card>

      {practice && (
        <details className="rounded-lg border border-line bg-panel p-4">
          <summary className="cursor-pointer text-sm font-semibold text-ink">
            Experimental practice-impact outlook (does not affect scores or rankings)
          </summary>
          <p className="mt-2 text-xs text-muted">
            Separate activity assessments are experimental heuristics and not medical or safety guarantees.
            They do not change the Ground Intelligence Score, practice-window ranking, weights or confidence.
          </p>
          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            {activityKeys.map((key) => {
              const item = practice[key];
              if (!item) return null;
              return (
                <div key={key} className="rounded-md border border-line bg-surface p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h3 className="text-sm font-semibold text-ink">{humanizeField(key)}</h3>
                    <Badge tone={item.impact_level === "low" ? "success" : item.impact_level === "indeterminate" ? "neutral" : "warn"}>
                      {humanizeField(item.impact_level ?? "indeterminate")}
                    </Badge>
                  </div>
                  <p className="mt-1 text-xs text-muted">{item.explanation}</p>
                  <p className="mt-1 text-xs text-muted">
                    Confidence: {confidenceLabel(item.confidence?.level ?? "unknown")} (heuristic, not a probability) · Experimental
                  </p>
                </div>
              );
            })}
          </div>
        </details>
      )}
    </div>
  );
}

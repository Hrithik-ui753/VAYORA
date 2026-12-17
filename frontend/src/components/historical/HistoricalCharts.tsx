import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { BarChart3, Cloud, Droplets } from "lucide-react";
import { EmptyState } from "../ui/EmptyState";
import {
  buildForecastTimeline,
  buildObservedAqiTrendRows,
  buildRainfallChartRows,
  formatMetric,
  formatTimestamp,
} from "./historicalUtils";
import type {
  HistoricalAirQualityTrend,
  HistoricalData,
  HistoricalExpectedPracticePeriod,
  HistoricalForecastConditions,
  HistoricalRainfall,
} from "../../types";

const TOOLTIP_STYLE = {
  backgroundColor: "#ffffff",
  border: "1px solid #d9dde3",
  borderRadius: "8px",
  fontSize: "12px",
  color: "#0b1220",
};

export function RainfallHistoryChart({
  rainfall,
  windows,
}: {
  rainfall: HistoricalRainfall | null | undefined;
  windows?: HistoricalData["windows"] | null;
}) {
  const rows = buildRainfallChartRows(rainfall, windows);
  const hasValues = rows.some((row) => row.accumulation !== null);
  if (!hasValues) {
    return (
      <EmptyState
        title="No rainfall history"
        description="No modelled forecast-history rainfall values are available for the 24h, 3d or 7d windows. Missing values are not shown as zero."
        icon={<Droplets className="h-8 w-8" aria-hidden="true" />}
        className="py-8"
      />
    );
  }
  return (
    <div className="min-w-0">
      <div className="overflow-x-auto">
        <div
          className="h-56 min-w-[300px]"
          role="img"
          aria-label={`Rainfall history chart from modelled forecast snapshots for ${rows
            .filter((row) => row.accumulation !== null)
            .map((row) => `${row.label}: ${row.accumulation?.toFixed(1)} mm`)
            .join(", ")}. Windows overlap and are not additive.`}
        >
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={rows} margin={{ top: 12, right: 8, left: 0, bottom: 8 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#d9dde3" />
              <XAxis dataKey="label" tick={{ fontSize: 11 }} />
              <YAxis
                tick={{ fontSize: 11 }}
                label={{ value: "mm", angle: -90, position: "insideLeft", fontSize: 11 }}
              />
              <Tooltip
                contentStyle={TOOLTIP_STYLE}
                formatter={(value, name, item) => {
                  const row = item?.payload as { available?: boolean } | undefined;
                  if (!row?.available || value === null || value === undefined) {
                    return ["Unavailable", name];
                  }
                  return [`${formatMetric(value, 1, "mm")}`, name];
                }}
                labelFormatter={(label, payload) => {
                  const row = payload?.[0]?.payload as
                    | {
                        label?: string;
                        coverage?: string;
                        complete?: boolean;
                        start?: string | null;
                        end?: string | null;
                      }
                    | undefined;
                  const period = row?.start && row?.end
                    ? ` · ${formatTimestamp(row.start)} → ${formatTimestamp(row.end)}`
                    : "";
                  return row
                    ? `${row.label ?? String(label)}${period} · ${row.complete ? "complete coverage" : "partial coverage"} · ${row.coverage}`
                    : String(label);
                }}
              />
              <Bar dataKey="accumulation" name="Modelled forecast rainfall" radius={[4, 4, 0, 0]}>
                {rows.map((row) => (
                  <Cell
                    key={row.key}
                    fill={row.available ? (row.complete ? "#1f7a4d" : "#b45309") : "#d9dde3"}
                  />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>
      <ul className="sr-only" aria-label="Rainfall history values">
        {rows.map((row) => (
          <li key={row.key}>
            {row.label}:{" "}
            {row.accumulation !== null
              ? `${row.accumulation.toFixed(1)} mm, ${row.complete ? "complete" : "partial"} coverage, ${row.coverage}`
              : "Unavailable, no value is invented"}
          </li>
        ))}
      </ul>
      <p className="mt-2 text-xs text-muted">
        Modelled forecast history, not observed rainfall. Windows overlap and must not be added together.
        Bars are marked partial when coverage is incomplete.
      </p>
    </div>
  );
}

export function ObservedAqiTrendChart({
  trends,
}: {
  trends: HistoricalAirQualityTrend["trends"] | null | undefined;
}) {
  const rows = buildObservedAqiTrendRows(trends);
  const hasValues = rows.some((row) => row.earlier !== null || row.recent !== null);
  if (!hasValues) {
    return (
      <EmptyState
        title="Insufficient historical coverage"
        description="At least two observed CPCB AQI values are needed in a window to compare the earlier and recent halves."
        icon={<BarChart3 className="h-8 w-8" aria-hidden="true" />}
        className="py-8"
      />
    );
  }
  return (
    <div className="min-w-0">
      <div className="overflow-x-auto">
        <div
          className="h-56 min-w-[300px]"
          role="img"
          aria-label="Observed CPCB AQI trend summary chart comparing earlier and recent halves for the previous 24 hours and 7 days. This is a calculated summary of observed readings, not a forecast."
        >
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={rows} margin={{ top: 12, right: 8, left: 0, bottom: 8 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#d9dde3" />
              <XAxis dataKey="label" tick={{ fontSize: 11 }} />
              <YAxis
                tick={{ fontSize: 11 }}
                label={{ value: "CPCB AQI", angle: -90, position: "insideLeft", fontSize: 11 }}
              />
              <Tooltip
                contentStyle={TOOLTIP_STYLE}
                labelFormatter={(label, payload) => {
                  const row = payload?.[0]?.payload as
                    | { label?: string; start?: string | null; end?: string | null }
                    | undefined;
                  const period = row?.start && row?.end
                    ? ` · ${formatTimestamp(row.start)} → ${formatTimestamp(row.end)}`
                    : "";
                  return row ? `${row.label ?? String(label)}${period}` : String(label);
                }}
                formatter={(value, name) =>
                  value === null || value === undefined
                    ? ["Unavailable", name]
                    : [formatMetric(value, 0), name]
                }
              />
              <Bar dataKey="earlier" name="Earlier half mean (CPCB AQI)" fill="#94a3b8" radius={[4, 4, 0, 0]} />
              <Bar dataKey="recent" name="Recent half mean (CPCB AQI)" fill="#1f7a4d" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>
      <ul className="sr-only" aria-label="Observed CPCB AQI trend summary values">
        {rows.map((row) => (
          <li key={row.key}>
            {row.label}
            {row.start && row.end ? ` (${formatTimestamp(row.start)} → ${formatTimestamp(row.end)})` : ""}:{" "}
            {row.available
              ? `earlier half ${row.earlier !== null ? row.earlier.toFixed(0) : "unavailable"}, recent half ${
                  row.recent !== null ? row.recent.toFixed(0) : "unavailable"
                } CPCB AQI`
              : "insufficient historical coverage"}
          </li>
        ))}
      </ul>
      <p className="mt-2 text-xs text-muted">
        Calculated from observed CPCB AQI records on the Indian CPCB scale. Not modelled forecast data and not US AQI.
      </p>
    </div>
  );
}

export function ForecastWeatherChart({
  forecastConditions,
  expectedPracticePeriod,
}: {
  forecastConditions: HistoricalForecastConditions | null | undefined;
  expectedPracticePeriod: HistoricalExpectedPracticePeriod | null | undefined;
}) {
  const points = buildForecastTimeline(
    forecastConditions?.hourly,
    expectedPracticePeriod?.start,
    expectedPracticePeriod?.end,
    expectedPracticePeriod?.hours_expected
  );
  const hasTemperature = points.some((point) => point.temperature !== null);
  const hasDewPoint = points.some((point) => point.dew_point !== null);
  if (!hasTemperature && !hasDewPoint) {
    return (
      <EmptyState
        title="No forecast hourly data"
        description="No modelled forecast temperature or dew-point values are available for the practice horizon. Missing hours are not filled."
        icon={<Cloud className="h-8 w-8" aria-hidden="true" />}
        className="py-8"
      />
    );
  }
  return (
    <div className="min-w-0">
      <div className="overflow-x-auto">
        <div
          className="h-64 min-w-[320px]"
          role="img"
          aria-label={`Modelled forecast chart for upcoming practice-period temperature and dew point across ${points.length} hourly positions (times in IST). Missing hours are shown as gaps, not connected.`}
        >
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={points} margin={{ top: 12, right: 12, left: 0, bottom: 8 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#d9dde3" />
              <XAxis
                dataKey="label"
                tick={{ fontSize: 10 }}
                label={{ value: "IST", position: "insideBottomRight", offset: -2, fontSize: 10 }}
              />
              <YAxis
                tick={{ fontSize: 11 }}
                label={{ value: "°C", angle: -90, position: "insideLeft", fontSize: 11 }}
              />
              <Tooltip
                contentStyle={TOOLTIP_STYLE}
                labelFormatter={(_label, payload) => {
                  const point = payload?.[0]?.payload as { fullLabel?: string } | undefined;
                  return point?.fullLabel ?? "Unknown time";
                }}
                formatter={(value, name) =>
                  value === null || value === undefined
                    ? ["Unavailable (no data for this hour)", name]
                    : [formatMetric(value, 1, "°C"), name]
                }
              />
              <Line
                type="monotone"
                dataKey="temperature"
                name="Temperature (°C)"
                stroke="#1f7a4d"
                strokeWidth={2}
                dot={false}
                connectNulls={false}
              />
              <Line
                type="monotone"
                dataKey="dew_point"
                name="Dew point (°C)"
                stroke="#1e40af"
                strokeWidth={2}
                strokeDasharray="4 4"
                dot={false}
                connectNulls={false}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </div>
      <ul className="sr-only" aria-label="Upcoming forecast hourly values">
        {points.map((point) => (
          <li key={point.iso}>
            {point.fullLabel}: temperature{" "}
            {point.temperature !== null ? `${point.temperature.toFixed(1)} °C` : "unavailable"}, dew point{" "}
            {point.dew_point !== null ? `${point.dew_point.toFixed(1)} °C` : "unavailable"}
          </li>
        ))}
      </ul>
      <p className="mt-2 text-xs text-muted">
        Modelled forecast, not observed weather. Missing hours stay unavailable and are not connected across gaps.
      </p>
    </div>
  );
}

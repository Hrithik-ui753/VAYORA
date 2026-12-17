import { formatDate, toIstParts } from "../../utils/format";
import type {
  HistoricalAirQualityTrend,
  HistoricalConditionsResponse,
  HistoricalData,
  HistoricalRainfall,
  HistoricalWeatherSlot,
  HistoricalWindDirection,
} from "../../types";

export function finiteNumber(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

export function formatMetric(value: unknown, digits = 1, unit = ""): string {
  const number = finiteNumber(value);
  if (number === null) return "Unavailable";
  const formatted = number.toFixed(digits);
  if (!unit) return formatted;
  return unit === "%" ? `${formatted}%` : `${formatted} ${unit}`;
}

export function formatSignedMetric(value: unknown, digits = 1, unit = ""): string {
  const number = finiteNumber(value);
  if (number === null) return "Unavailable";
  const sign = number > 0 ? "+" : "";
  const formatted = `${sign}${number.toFixed(digits)}`;
  if (!unit) return formatted;
  return unit === "%" ? `${formatted}%` : `${formatted} ${unit}`;
}

export function formatCoverage(
  covered: unknown,
  expected: unknown,
  ratio?: unknown
): string {
  const coveredNumber = finiteNumber(covered);
  const expectedNumber = finiteNumber(expected);
  if (coveredNumber === null || expectedNumber === null || expectedNumber <= 0) {
    return "Coverage unavailable";
  }
  const ratioNumber = finiteNumber(ratio);
  const percent =
    ratioNumber !== null
      ? Math.round(ratioNumber * 100)
      : Math.round((coveredNumber / expectedNumber) * 100);
  return `${Math.round(coveredNumber)} of ${Math.round(expectedNumber)} hours (${percent}%)`;
}

export function formatTimestamp(value: unknown): string {
  return typeof value === "string" && value ? formatDate(value) : "Unavailable";
}

function cardinalFromDegrees(degrees: number): string {
  const cardinals = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"];
  return cardinals[Math.round((((degrees % 360) + 360) % 360) / 45) % 8];
}

export function formatWindDirection(degrees: unknown, cardinal?: unknown): string {
  const degreeValue = finiteNumber(degrees);
  if (degreeValue === null || degreeValue < 0 || degreeValue > 360) {
    return "Unavailable";
  }
  const label =
    typeof cardinal === "string" && cardinal.trim()
      ? cardinal.trim()
      : cardinalFromDegrees(degreeValue);
  return `${label} (${Math.round(degreeValue)}°)`;
}

export function formatTransportDirection(
  windDirection: HistoricalWindDirection | null | undefined
): string {
  const degreeValue = finiteNumber(windDirection?.transport_toward_deg);
  if (degreeValue === null || degreeValue < 0 || degreeValue > 360) {
    return "Unavailable";
  }
  const label =
    typeof windDirection?.transport_toward_cardinal === "string" &&
    windDirection.transport_toward_cardinal.trim()
      ? windDirection.transport_toward_cardinal.trim()
      : cardinalFromDegrees(degreeValue);
  return `Toward ${label} (${Math.round(degreeValue)}°)`;
}

export function formatDirectionLabel(direction: unknown): string {
  switch (direction) {
    case "improving":
      return "Improving";
    case "deteriorating":
      return "Deteriorating";
    case "stable":
      return "Relatively stable";
    case "mixed":
      return "Mixed signals";
    case "insufficient_data":
      return "Insufficient historical coverage";
    case "warming":
      return "Warming";
    case "cooling":
      return "Cooling";
    default:
      if (typeof direction !== "string" || !direction.trim()) return "Unavailable";
      return direction.replace(/_/g, " ");
  }
}

export function directionTone(
  direction: unknown
): "neutral" | "success" | "warn" | "danger" | "info" {
  switch (direction) {
    case "improving":
      return "success";
    case "deteriorating":
      return "warn";
    case "stable":
      return "info";
    case "mixed":
      return "warn";
    case "warming":
      return "warn";
    case "cooling":
      return "info";
    case "insufficient_data":
      return "neutral";
    default:
      return "neutral";
  }
}

export function formatTrendChange(
  trend:
    | {
        available?: boolean;
        earlier_mean?: number | null;
        recent_mean?: number | null;
        change?: number | null;
      }
    | null
    | undefined,
  digits = 1,
  unit = ""
): string {
  if (!trend?.available) return "Insufficient historical coverage";
  const earlier = finiteNumber(trend.earlier_mean);
  const recent = finiteNumber(trend.recent_mean);
  const change = finiteNumber(trend.change);
  const parts: string[] = [];
  if (earlier !== null && recent !== null) {
    parts.push(
      `${formatMetric(earlier, digits, unit)} → ${formatMetric(recent, digits, unit)}`
    );
  }
  if (change !== null) {
    parts.push(formatSignedMetric(change, digits, unit));
  }
  return parts.length > 0 ? parts.join(" · ") : "Unavailable";
}

export function formatHumanList(value: unknown): string {
  if (!Array.isArray(value) || value.length === 0) return "None";
  return value
    .filter((item): item is string => typeof item === "string" && item.trim().length > 0)
    .join(", ");
}

export interface RainfallChartRow {
  key: "24h" | "3d" | "7d";
  label: string;
  start: string | null;
  end: string | null;
  accumulation: number | null;
  available: boolean;
  complete: boolean;
  coverage: string;
  availableHours: number | null;
  expectedHours: number | null;
  warnings: string[];
}

export function buildRainfallChartRows(
  rainfall: HistoricalRainfall | null | undefined,
  windows?: HistoricalData["windows"] | null
): RainfallChartRow[] {
  const specs: Array<{ key: "24h" | "3d" | "7d"; label: string }> = [
    { key: "24h", label: "Previous 24h" },
    { key: "3d", label: "Previous 3d" },
    { key: "7d", label: "Previous 7d" },
  ];
  return specs.map(({ key, label }) => {
    const window = rainfall?.[key];
    const windowMeta = windows?.[key];
    const available = Boolean(window?.available);
    const accumulation = available ? finiteNumber(window?.accumulation_mm) : null;
    return {
      key,
      label,
      start: typeof windowMeta?.start === "string" ? windowMeta.start : null,
      end: typeof windowMeta?.end === "string" ? windowMeta.end : null,
      accumulation,
      available,
      complete: Boolean(window?.complete),
      coverage: formatCoverage(
        window?.available_hours,
        window?.expected_hours,
        window?.coverage_ratio
      ),
      availableHours: finiteNumber(window?.available_hours),
      expectedHours: finiteNumber(window?.expected_hours),
      warnings: Array.isArray(window?.warnings) ? window.warnings : [],
    };
  });
}

export interface ObservedAqiTrendRow {
  key: "24h" | "7d";
  label: string;
  start: string | null;
  end: string | null;
  earlier: number | null;
  recent: number | null;
  direction: string;
  available: boolean;
}

export function buildObservedAqiTrendRows(
  trends: HistoricalAirQualityTrend["trends"] | null | undefined
): ObservedAqiTrendRow[] {
  const specs: Array<{ key: "24h" | "7d"; label: string }> = [
    { key: "24h", label: "Previous 24h" },
    { key: "7d", label: "Previous 7d" },
  ];
  return specs.map(({ key, label }) => {
    const window = trends?.[key];
    const trend = window?.observed_cpcb_aqi;
    const available = Boolean(trend?.available);
    return {
      key,
      label,
      start: typeof window?.start === "string" ? window.start : null,
      end: typeof window?.end === "string" ? window.end : null,
      earlier: available ? finiteNumber(trend?.earlier_mean) : null,
      recent: available ? finiteNumber(trend?.recent_mean) : null,
      direction: typeof trend?.direction === "string" ? trend.direction : "insufficient_data",
      available,
    };
  });
}

export interface ForecastTimelinePoint {
  iso: string;
  label: string;
  fullLabel: string;
  temperature: number | null;
  dew_point: number | null;
  relative_humidity: number | null;
  precipitation: number | null;
  cloud_cover: number | null;
  wind_speed: number | null;
  hasSlot: boolean;
}

function makeTimelinePoint(
  iso: string,
  slot?: HistoricalWeatherSlot
): ForecastTimelinePoint {
  const parts = toIstParts(iso);
  return {
    iso,
    label: parts.time || iso,
    fullLabel: formatDate(iso),
    temperature: slot ? finiteNumber(slot.temperature_2m) : null,
    dew_point: slot ? finiteNumber(slot.dew_point_2m) : null,
    relative_humidity: slot ? finiteNumber(slot.relative_humidity_2m) : null,
    precipitation: slot ? finiteNumber(slot.precipitation) : null,
    cloud_cover: slot ? finiteNumber(slot.cloud_cover) : null,
    wind_speed: slot ? finiteNumber(slot.wind_speed_10m) : null,
    hasSlot: Boolean(slot),
  };
}

export function buildForecastTimeline(
  hourly: HistoricalWeatherSlot[] | null | undefined,
  start: unknown,
  end: unknown,
  hoursExpected: unknown
): ForecastTimelinePoint[] {
  const slots = Array.isArray(hourly)
    ? hourly.filter(
        (slot): slot is HistoricalWeatherSlot =>
          Boolean(slot) &&
          typeof slot?.forecast_at === "string" &&
          !Number.isNaN(new Date(slot.forecast_at).getTime())
      )
    : [];
  const startMs = typeof start === "string" ? new Date(start).getTime() : NaN;
  const endMs = typeof end === "string" ? new Date(end).getTime() : NaN;
  const expected = finiteNumber(hoursExpected);

  if (
    Number.isFinite(startMs) &&
    Number.isFinite(endMs) &&
    endMs > startMs &&
    expected !== null &&
    expected >= 1 &&
    expected <= 48
  ) {
    const byMs = new Map<number, HistoricalWeatherSlot>();
    for (const slot of slots) {
      byMs.set(new Date(slot.forecast_at as string).getTime(), slot);
    }
    const points: ForecastTimelinePoint[] = [];
    const totalHours = Math.floor(expected);
    for (let index = 0; index < totalHours; index += 1) {
      const ms = startMs + index * 3600000;
      if (ms >= endMs + 1) break;
      points.push(makeTimelinePoint(new Date(ms).toISOString(), byMs.get(ms)));
    }
    const matchedSlots = points.filter((point) => point.hasSlot).length;
    if (
      points.length > 0 &&
      (slots.length === 0 || matchedSlots === byMs.size)
    ) {
      return points;
    }
  }

  return slots
    .slice()
    .sort(
      (a, b) =>
        new Date(a.forecast_at as string).getTime() -
        new Date(b.forecast_at as string).getTime()
    )
    .map((slot) => makeTimelinePoint(slot.forecast_at as string, slot));
}

export interface PracticeContextItem {
  id: string;
  label: string;
  text: string;
  tone: "info" | "warn" | "neutral";
}

export function buildPracticeContextItems(
  data: HistoricalConditionsResponse | null | undefined
): PracticeContextItem[] {
  if (!data) return [];
  const dew = data.dew_and_ground_moisture;
  const regional = dew?.regional_atmospheric_dew_potential;
  const context = regional?.historical_context;
  const rain24 = context?.recent_rainfall?.["24h"];
  const wind24 = context?.recent_wind_and_cloud?.["24h"];
  const night = context?.previous_night;
  const heat = data.heat_persistence;
  const items: PracticeContextItem[] = [];

  const rainMm = rain24?.available ? finiteNumber(rain24.accumulation_mm) : null;
  if (rainMm !== null) {
    items.push({
      id: "rainfall",
      label: "Rainfall and surface recovery",
      tone: rain24?.complete ? "info" : "warn",
      text: `Modelled forecast-history rainfall was ${rainMm.toFixed(1)} mm in the previous 24 hours${
        rain24?.complete ? "" : " with partial coverage"
      }. Recent rainfall may affect surface recovery.`,
    });
  } else {
    items.push({
      id: "rainfall",
      label: "Rainfall and surface recovery",
      tone: "neutral",
      text: "Recent rainfall is unavailable, so surface recovery cannot be inferred.",
    });
  }

  const rawHeatLevel =
    typeof heat?.heat_persistence_level === "string"
      ? heat.heat_persistence_level
      : "";
  const heatLevel = ["low", "moderate", "high"].includes(rawHeatLevel)
    ? rawHeatLevel
    : "";
  const hotStreak = finiteNumber(
    heat?.consecutive_hot_days_and_nights?.hot_days?.current_streak
  );
  const forecastMax = finiteNumber(heat?.expected_practice_period?.temperature_max_c);
  const streakEvaluated =
    finiteNumber(heat?.consecutive_hot_days_and_nights?.hot_days?.complete_days_evaluated) ??
    0;
  const heatEvidenceAvailable = Boolean(
    heat?.expected_practice_period?.available ||
      heat?.previous_24h?.available ||
      heat?.forecast_conditions?.available ||
      streakEvaluated > 0
  );
  if (
    heat &&
    heatEvidenceAvailable &&
    (heatLevel || hotStreak !== null || forecastMax !== null)
  ) {
    const details: string[] = [];
    if (heatLevel) details.push(`heat persistence level is ${heatLevel}`);
    if (hotStreak !== null) {
      details.push(
        `${Math.round(hotStreak)} consecutive complete hot day(s) in the 7-day forecast history`
      );
    }
    if (forecastMax !== null) {
      details.push(`forecast maximum is ${forecastMax.toFixed(1)} °C`);
    }
    items.push({
      id: "heat",
      label: "Heat persistence",
      tone: heatLevel === "high" ? "warn" : "info",
      text: `Modelled forecast context shows ${details.join(
        ", "
      )}. Persistent hot conditions may influence practice planning. This is an experimental estimate, not an official heat index.`,
    });
  } else {
    items.push({
      id: "heat",
      label: "Heat persistence",
      tone: "neutral",
      text: "Heat persistence context is unavailable.",
    });
  }

  const windMean = wind24?.available ? finiteNumber(wind24.wind_speed_mean_kmh) : null;
  const windMax = wind24?.available ? finiteNumber(wind24.wind_speed_max_kmh) : null;
  const windDirection = formatWindDirection(
    wind24?.wind_direction?.dominant_direction_deg,
    wind24?.wind_direction?.dominant_direction_cardinal
  );
  if (windMean !== null || windMax !== null || windDirection !== "Unavailable") {
    const parts: string[] = [];
    if (windMean !== null) parts.push(`mean wind ${windMean.toFixed(1)} km/h`);
    if (windMax !== null) {
      parts.push(`maximum hourly wind ${windMax.toFixed(1)} km/h`);
    }
    if (windDirection !== "Unavailable") parts.push(`from ${windDirection}`);
    items.push({
      id: "wind",
      label: "Wind and bowling/fielding",
      tone: windMax !== null && windMax >= 15 ? "warn" : "info",
      text: `Previous-24h modelled forecast history: ${parts.join(
        ", "
      )}. Wind conditions may affect bowling and fielding.`,
    });
  } else {
    items.push({
      id: "wind",
      label: "Wind and bowling/fielding",
      tone: "neutral",
      text: "Wind history is unavailable.",
    });
  }

  const screeningLabel =
    typeof regional?.screening_label === "string" && regional.screening_label.trim()
      ? regional.screening_label.trim()
      : "unavailable";
  if (night?.available) {
    const low = finiteNumber(night.min_temperature_c);
    const rh = finiteNumber(night.mean_relative_humidity_2m);
    const parts: string[] = [];
    if (low !== null) parts.push(`overnight low ${low.toFixed(1)} °C`);
    if (rh !== null) parts.push(`mean relative humidity ${rh.toFixed(0)}%`);
    items.push({
      id: "dew",
      label: "Previous-night humidity and dew potential",
      tone: regional?.screening_level === "near_saturation" ? "warn" : "info",
      text: `Modelled forecast history for the previous night shows ${
        parts.length > 0 ? parts.join(" and ") : "limited values"
      }. Regional atmospheric dew screening is ${screeningLabel}. Previous-night humidity may contribute to atmospheric dew potential; ground wetness is not inferred without measurements.`,
    });
  } else {
    items.push({
      id: "dew",
      label: "Previous-night humidity and dew potential",
      tone: "neutral",
      text: `Previous-night history is unavailable. Regional atmospheric dew screening is ${screeningLabel}; ground wetness is not inferred without measurements.`,
    });
  }

  return items;
}

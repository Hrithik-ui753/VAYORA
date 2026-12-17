import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "../api";
import { ApiClientError } from "../api/client";
import { HistoricalConditionsSection } from "../components/historical/HistoricalConditionsSection";
import { PracticeContextCard } from "../components/historical/PracticeContextCard";
import {
  buildForecastTimeline,
  buildPracticeContextItems,
  buildRainfallChartRows,
  formatDirectionLabel,
  formatMetric,
  formatSignedMetric,
  formatTransportDirection,
  formatTrendChange,
  formatWindDirection,
} from "../components/historical/historicalUtils";
import { historicalErrorInfo } from "../hooks/useHistoricalConditions";
import {
  makeHistoricalConditions,
  makeHistoricalRainfallWindow,
  makeHistoricalValueTrend,
  makeHistoricalWeatherSlot,
  makeHistoricalWindCloudWindow,
  makeHistoricalWindDirection,
  meta,
} from "./fixtures";

vi.mock("../api", () => ({
  fetchHistoricalConditions: vi.fn(),
}));

function withRain24(accumulationMm: number) {
  const base = makeHistoricalConditions();
  const regional = base.dew_and_ground_moisture.regional_atmospheric_dew_potential;
  const context = regional.historical_context;
  return makeHistoricalConditions({
    dew_and_ground_moisture: {
      ...base.dew_and_ground_moisture,
      regional_atmospheric_dew_potential: {
        ...regional,
        historical_context: {
          ...context,
          recent_rainfall: {
            ...context.recent_rainfall,
            "24h": makeHistoricalRainfallWindow({ accumulation_mm: accumulationMm }),
          },
        },
      },
    },
  });
}

function makeUnavailableHistorical() {
  const base = makeHistoricalConditions();
  const unavailableSlot = makeHistoricalWeatherSlot({
    available: false,
    forecast_at: null,
    temperature_2m: null,
    relative_humidity_2m: null,
    dew_point_2m: null,
    dew_point_depression_c: null,
    wind_speed_10m: null,
    wind_direction_10m: null,
    cloud_cover: null,
    precipitation: null,
    warnings: ["No historical forecast weather values are available."],
  });
  const emptyTrend = makeHistoricalValueTrend({
    available: false,
    direction: "insufficient_data",
    sample_count: 0,
    earlier_mean: null,
    recent_mean: null,
    change: null,
    percent_change: null,
    first_value: null,
    last_value: null,
    first_at: null,
    last_at: null,
  });
  const emptyRainfall = makeHistoricalRainfallWindow({
    available: false,
    accumulation_mm: null,
    available_hours: 0,
    missing_hours: 24,
    complete: false,
    coverage_ratio: 0,
    warnings: ["No precipitation values are available."],
  });
  const emptyWindDirection = makeHistoricalWindDirection({
    available: false,
    sample_count: 0,
    dominant_direction_deg: null,
    dominant_direction_cardinal: null,
    transport_toward_deg: null,
    transport_toward_cardinal: null,
    direction_consistency: null,
  });
  const emptyWind = makeHistoricalWindCloudWindow({
    available: false,
    wind_speed_available_hours: 0,
    wind_speed_mean_kmh: null,
    wind_speed_max_kmh: null,
    cloud_cover_available_hours: 0,
    cloud_cover_mean_percent: null,
    cloud_cover_max_percent: null,
    wind_direction: emptyWindDirection,
  });
  const emptyStreak = {
    kind: "day",
    threshold_c: 35,
    rule: "daily maximum temperature >= threshold",
    complete_days_evaluated: 0,
    incomplete_days: [],
    hot_count: 0,
    current_streak: 0,
    longest_streak: 0,
    days: [],
  };
  const baseWindow = base.air_quality_trend.trends["24h"];
  const emptyTrendWindow = {
    ...baseWindow,
    observed_cpcb_aqi: emptyTrend,
    observed_pm2_5_subindex: emptyTrend,
    observed_pm10_subindex: emptyTrend,
    modelled_forecast_pm2_5: { ...emptyTrend, scale: "µg/m³" },
    modelled_forecast_pm10: { ...emptyTrend, scale: "µg/m³" },
    recent_rainfall: emptyRainfall,
    recent_wind_and_cloud: { ...emptyWind, wind_direction: emptyWindDirection },
  };

  return makeHistoricalConditions({
    air_quality_trend: {
      ...base.air_quality_trend,
      current_observations: {
        ...base.air_quality_trend.current_observations,
        available: false,
        observed_at: null,
        fetched_at: null,
        station_name: null,
        cpcb_aqi: null,
        pm2_5_subindex: null,
        pm10_subindex: null,
        no2_subindex: null,
        pollutant_subindices: {},
        source: null,
        source_type: null,
        effective_status: "unavailable",
        is_stale: false,
        data_age_minutes: null,
        warnings: [],
        note: "No observed CPCB reading is available.",
      },
      trends: {
        "24h": { ...emptyTrendWindow, window: "24h" },
        "7d": { ...emptyTrendWindow, window: "7d" },
      },
      direction: "insufficient_data",
      direction_basis: "no_sufficient_data",
      wind_transport: emptyWindDirection,
      persistent_pollution_patterns: {
        ...base.air_quality_trend.persistent_pollution_patterns,
        available: false,
        run_count: 0,
        longest_run_count: 0,
        runs: [],
      },
      sudden_changes: {
        observed_cpcb_aqi_7d: {
          ...base.air_quality_trend.sudden_changes.observed_cpcb_aqi_7d,
          available: false,
          event_count: 0,
          events: [],
        },
        modelled_forecast_pm2_5_7d: {
          ...base.air_quality_trend.sudden_changes.modelled_forecast_pm2_5_7d,
          available: false,
          event_count: 0,
          events: [],
        },
      },
    },
    dew_and_ground_moisture: {
      ...base.dew_and_ground_moisture,
      regional_atmospheric_dew_potential: {
        ...base.dew_and_ground_moisture.regional_atmospheric_dew_potential,
        available: false,
        screening_level: "indeterminate",
        screening_label: "Indeterminate",
        summary: "Regional atmospheric dew potential is unavailable.",
        hours_evaluated: 0,
        near_saturation_hours: 0,
        elevated_hours: 0,
        low_hours: 0,
        indeterminate_hours: 0,
        historical_context: {
          ...base.dew_and_ground_moisture.regional_atmospheric_dew_potential.historical_context,
          current_conditions: unavailableSlot,
          previous_night: {
            ...base.dew_and_ground_moisture.regional_atmospheric_dew_potential.historical_context
              .previous_night,
            available: false,
            covered_hours: 0,
            missing_hours: 12,
            coverage_ratio: 0,
            min_temperature_c: null,
            max_temperature_c: null,
            mean_temperature_c: null,
            mean_relative_humidity_2m: null,
            max_relative_humidity_2m: null,
            min_dew_point_depression_c: null,
            warnings: ["No previous-night weather values are available."],
          },
          recent_rainfall: {
            "24h": emptyRainfall,
            "3d": { ...emptyRainfall, expected_hours: 72, missing_hours: 72 },
            "7d": { ...emptyRainfall, expected_hours: 168, missing_hours: 168 },
          },
          recent_wind_and_cloud: {
            "24h": emptyWind,
            "7d": { ...emptyWind, expected_hours: 168 },
          },
        },
      },
    },
    heat_persistence: {
      ...base.heat_persistence,
      current_conditions: unavailableSlot,
      previous_24h: {
        ...base.heat_persistence.previous_24h,
        available: false,
        covered_hours: 0,
        missing_hours: 24,
        coverage_ratio: 0,
        max_temperature_c: null,
        min_temperature_c: null,
        mean_temperature_c: null,
        warnings: ["No historical temperature values are available."],
      },
      temperature_trends: {
        "3d": {
          ...base.heat_persistence.temperature_trends["3d"],
          available: false,
          direction: "insufficient_data",
          sample_count: 0,
          coverage_ratio: 0,
          mean_temperature_c: null,
          min_temperature_c: null,
          max_temperature_c: null,
          earlier_mean_temperature_c: null,
          recent_mean_temperature_c: null,
          change_c: null,
          percent_change: null,
        },
        "7d": {
          ...base.heat_persistence.temperature_trends["7d"],
          available: false,
          direction: "insufficient_data",
          sample_count: 0,
          coverage_ratio: 0,
          mean_temperature_c: null,
          min_temperature_c: null,
          max_temperature_c: null,
          earlier_mean_temperature_c: null,
          recent_mean_temperature_c: null,
          change_c: null,
          percent_change: null,
        },
      },
      consecutive_hot_days_and_nights: {
        ...base.heat_persistence.consecutive_hot_days_and_nights,
        hot_days: emptyStreak,
        hot_nights: { ...emptyStreak, kind: "night" },
      },
      forecast_conditions: {
        ...base.heat_persistence.forecast_conditions,
        available: false,
        hours_with_weather: 0,
        hourly: [],
        daily_temperature_extremes: [],
        hot_days: emptyStreak,
        hot_nights: { ...emptyStreak, kind: "night" },
      },
      expected_practice_period: {
        ...base.heat_persistence.expected_practice_period,
        available: false,
        hours_with_weather: 0,
        hours_with_temperature: 0,
        temperature_min_c: null,
        temperature_max_c: null,
        temperature_mean_c: null,
        relative_humidity_mean_percent: null,
        relative_humidity_max_percent: null,
        wind_speed_mean_kmh: null,
        wind_speed_max_kmh: null,
        cloud_cover_mean_percent: null,
        precipitation_total_mm: null,
        precipitation_available_hours: 0,
        precipitation_complete: false,
        hot_hours_count: 0,
        warm_night_hours_count: 0,
        heat_persistence_level: "indeterminate",
        heat_persistence_basis: ["No forecast temperature values are available."],
      },
      heat_persistence_level: "indeterminate",
      heat_persistence_basis: ["No forecast temperature values are available."],
    },
  });
}

function renderSection(groundId = "g1", horizon = 24) {
  return render(
    <HistoricalConditionsSection groundId={groundId} practiceHorizonHours={horizon} />
  );
}

describe("historical condition utilities", () => {
  it("formats wind directions and treats missing or invalid values as unavailable", () => {
    expect(formatWindDirection(null)).toBe("Unavailable");
    expect(formatWindDirection(Number.NaN)).toBe("Unavailable");
    expect(formatWindDirection("90")).toBe("Unavailable");
    expect(formatWindDirection(0, "N")).toBe("N (0°)");
    expect(formatWindDirection(225)).toBe("SW (225°)");
    expect(formatWindDirection(400)).toBe("Unavailable");
    expect(formatTransportDirection(null)).toBe("Unavailable");
    expect(formatTransportDirection(makeHistoricalWindDirection())).toBe("Toward E (90°)");
    expect(
      formatTransportDirection(
        makeHistoricalWindDirection({
          transport_toward_deg: null,
          transport_toward_cardinal: null,
        })
      )
    ).toBe("Unavailable");
    expect(formatMetric(Number.NaN)).toBe("Unavailable");
    expect(formatMetric(null, 1, "mm")).toBe("Unavailable");
    expect(formatMetric(0, 1, "mm")).toBe("0.0 mm");
    expect(formatSignedMetric(1.6, 1, "°C")).toBe("+1.6 °C");
    expect(formatDirectionLabel("improving")).toBe("Improving");
    expect(formatDirectionLabel("insufficient_data")).toBe("Insufficient historical coverage");
    expect(formatTrendChange(makeHistoricalValueTrend(), 0)).toContain("132 → 118");
    expect(formatTrendChange(makeHistoricalValueTrend(), 0)).toContain("-14");
    expect(formatTrendChange({ available: false })).toBe("Insufficient historical coverage");
    const base = makeHistoricalConditions();
    const rainRows = buildRainfallChartRows(
      base.dew_and_ground_moisture.regional_atmospheric_dew_potential.historical_context
        .recent_rainfall,
      base.historical_data.windows
    );
    expect(rainRows[0].start).toBe("2026-12-15T06:00:00.000Z");
    expect(rainRows[0].end).toBe("2026-12-16T06:00:00.000Z");
  });

  it("builds a forecast timeline with explicit gaps and does not invent missing hours", () => {
    const points = buildForecastTimeline(
      [
        makeHistoricalWeatherSlot({
          forecast_at: "2026-12-16T06:00:00Z",
          temperature_2m: 24,
          dew_point_2m: 20,
        }),
        makeHistoricalWeatherSlot({
          forecast_at: "2026-12-16T08:00:00Z",
          temperature_2m: 26,
          dew_point_2m: 21,
        }),
      ],
      "2026-12-16T06:00:00Z",
      "2026-12-16T09:00:00Z",
      3
    );
    expect(points).toHaveLength(3);
    expect(points.map((point) => point.hasSlot)).toEqual([true, false, true]);
    expect(points.map((point) => point.temperature)).toEqual([24, null, 26]);
    expect(points[1].dew_point).toBeNull();
    expect(points[0].iso).toBe("2026-12-16T06:00:00.000Z");
    expect(points[1].iso).toBe("2026-12-16T07:00:00.000Z");
  });

  it("builds honest practice context items including unavailable explanations", () => {
    const items = buildPracticeContextItems(makeHistoricalConditions());
    expect(items.map((item) => item.id)).toEqual(["rainfall", "heat", "wind", "dew"]);
    expect(items[0].text).toContain("Recent rainfall may affect surface recovery.");
    expect(items[1].text).toContain("Persistent hot conditions may influence practice planning.");
    expect(items[2].text).toContain("Wind conditions may affect bowling and fielding.");
    expect(items[3].text).toContain("Previous-night humidity may contribute to atmospheric dew potential");
    expect(items[3].text).toContain("ground wetness is not inferred");
    expect(items.map((item) => item.text).join(" ")).not.toMatch(/ground is wet/i);

    const unavailable = buildPracticeContextItems(makeUnavailableHistorical());
    expect(unavailable.find((item) => item.id === "rainfall")?.text).toContain(
      "Recent rainfall is unavailable"
    );
    expect(unavailable.find((item) => item.id === "heat")?.text).toBe(
      "Heat persistence context is unavailable."
    );
    expect(unavailable.find((item) => item.id === "wind")?.text).toBe("Wind history is unavailable.");
    expect(unavailable.find((item) => item.id === "dew")?.text).toContain(
      "Previous-night history is unavailable"
    );
  });

  it("maps API error statuses to clear messages", () => {
    expect(historicalErrorInfo(new ApiClientError({ code: "HTTP_401", message: "x", status: 401 })).title).toBe(
      "Sign in required"
    );
    expect(historicalErrorInfo(new ApiClientError({ code: "HTTP_403", message: "x", status: 403 })).title).toBe(
      "Access unavailable"
    );
    expect(historicalErrorInfo(new ApiClientError({ code: "HTTP_404", message: "x", status: 404 })).title).toBe(
      "Historical conditions unavailable"
    );
    expect(historicalErrorInfo(new ApiClientError({ code: "HTTP_429", message: "x", status: 429 })).title).toBe(
      "Too many requests"
    );
    expect(historicalErrorInfo(new ApiClientError({ code: "HTTP_500", message: "x", status: 500 })).title).toBe(
      "Historical conditions service error"
    );
  });
});

describe("HistoricalConditionsSection", () => {
  beforeEach(() => {
    vi.mocked(api.fetchHistoricalConditions).mockReset();
    vi.mocked(api.fetchHistoricalConditions).mockResolvedValue({
      data: makeHistoricalConditions(),
      meta,
    });
  });

  it("shows loading state while the historical request is pending", () => {
    vi.mocked(api.fetchHistoricalConditions).mockImplementation(
      () => new Promise<never>(() => {})
    );
    renderSection();
    expect(screen.getByText("Loading historical environmental intelligence...")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Air quality history" })).not.toBeInTheDocument();
  });

  it("renders all five historical groups with provenance, units and accessible charts", async () => {
    renderSection();
    const section = screen.getByRole("region", { name: "Historical environmental intelligence" });
    await waitFor(() => expect(within(section).getByRole("heading", { name: "Air quality history" })).toBeInTheDocument());

    expect(within(section).getByRole("heading", { name: "Rainfall history" })).toBeInTheDocument();
    expect(within(section).getByRole("heading", { name: "Wind and cloud conditions" })).toBeInTheDocument();
    expect(within(section).getByRole("heading", { name: "Heat persistence" })).toBeInTheDocument();
    expect(
      within(section).getByRole("heading", { name: "Previous-night conditions and dew intelligence" })
    ).toBeInTheDocument();

    expect(within(section).getAllByText("Observed data").length).toBeGreaterThan(0);
    expect(within(section).getAllByText("Modelled forecast").length).toBeGreaterThan(0);
    expect(within(section).getAllByText("Calculated indicator").length).toBeGreaterThan(0);
    expect(within(section).getAllByText("Experimental estimate").length).toBeGreaterThan(0);

    // A. Air quality: observed CPCB stays separate from modelled forecast concentrations.
    expect(within(section).getByText("Latest observed CPCB AQI")).toBeInTheDocument();
    expect(within(section).getAllByText("118").length).toBeGreaterThan(0);
    expect(within(section).getByText(/Indian CPCB scale \(0–500\) · Alpha Station/)).toBeInTheDocument();
    expect(within(section).getAllByText("Observed CPCB AQI").length).toBeGreaterThan(0);
    expect(within(section).getAllByText("Modelled forecast PM2.5").length).toBeGreaterThan(0);
    expect(within(section).getAllByText("Improving").length).toBeGreaterThan(0);
    expect(within(section).getByText(/Observed source: CPCB/)).toBeInTheDocument();
    expect(within(section).getAllByText(/not observed readings/).length).toBeGreaterThan(0);

    // B. Rainfall: overlapping windows and partial coverage are explicit.
    expect(within(section).getByText("8.4 mm")).toBeInTheDocument();
    expect(within(section).getByText("12.6 mm")).toBeInTheDocument();
    expect(within(section).getByText("18.2 mm")).toBeInTheDocument();
    expect(within(section).getAllByText("Partial coverage").length).toBe(2);
    expect(within(section).getByText(/windows overlap and are not additive/)).toBeInTheDocument();
    expect(within(section).getByText("Modelled forecast rainfall by rolling window (mm)")).toBeInTheDocument();

    // C. Wind and cloud: direction, transport, units and gust limitation.
    expect(within(section).getAllByText("Average wind speed").length).toBe(2);
    expect(within(section).getAllByText(/12\.4 km\/h/).length).toBeGreaterThan(0);
    expect(within(section).getAllByText("21.0 km/h").length).toBeGreaterThan(0);
    expect(within(section).getAllByText("W (270°)").length).toBeGreaterThan(0);
    expect(within(section).getByText("Toward E (90°)")).toBeInTheDocument();
    expect(within(section).getAllByText(/Maximum hourly wind speed is not a gust measurement/).length).toBeGreaterThan(0);

    // D. Heat persistence: modelled history, heuristic level and no official index.
    expect(within(section).getByText("Heat persistence: moderate")).toBeInTheDocument();
    expect(within(section).getByText("Official heat index:")).toBeInTheDocument();
    expect(within(section).getByText(/Not calculated/)).toBeInTheDocument();
    expect(within(section).getByText("34.5 °C")).toBeInTheDocument();
    expect(within(section).getByText("23.1 °C")).toBeInTheDocument();
    expect(within(section).getAllByText("Current streak: 2 day(s)").length).toBe(2);
    expect(within(section).getByText("Expected practice-period conditions")).toBeInTheDocument();
    expect(within(section).getByText("Upcoming forecast temperature and dew point")).toBeInTheDocument();

    // E. Previous night, dew separation and actual ground moisture honesty.
    expect(within(section).getByText("Previous local night")).toBeInTheDocument();
    expect(within(section).getByText("21.5 °C")).toBeInTheDocument();
    expect(within(section).getAllByText("78%").length).toBeGreaterThan(0);
    expect(within(section).getByText("Regional atmospheric dew potential")).toBeInTheDocument();
    expect(within(section).getByText("Ground-specific dew susceptibility")).toBeInTheDocument();
    expect(within(section).getByText("Actual ground moisture")).toBeInTheDocument();
    expect(within(section).getByText("Not measured — actual ground moisture is unavailable.")).toBeInTheDocument();
    expect(within(section).getByText(/Regional humidity and reported irrigation do not prove that the ground is wet/)).toBeInTheDocument();
    expect(within(section).getByText("Reported irrigation metadata (not a measurement)")).toBeInTheDocument();

    // Charts are accessible, responsive and backed by screen-reader value lists.
    const rainfallChart = within(section).getByRole("img", {
      name: /Rainfall history chart from modelled forecast snapshots/,
    });
    const aqiChart = within(section).getByRole("img", {
      name: /Observed CPCB AQI trend summary chart/,
    });
    const forecastChart = within(section).getByRole("img", {
      name: /Modelled forecast chart for upcoming practice-period temperature and dew point/,
    });
    for (const chart of [rainfallChart, aqiChart, forecastChart]) {
      expect(chart.parentElement).toHaveClass("overflow-x-auto");
      expect(chart.getAttribute("aria-label")).toBeTruthy();
    }
    expect(within(section).getByRole("list", { name: "Rainfall history values" })).toBeInTheDocument();
    expect(
      within(section).getByRole("list", { name: "Observed CPCB AQI trend summary values" })
    ).toBeInTheDocument();
    expect(
      within(section).getByRole("list", { name: "Upcoming forecast hourly values" })
    ).toBeInTheDocument();
    expect(forecastChart.getAttribute("aria-label")).toContain("Missing hours are shown as gaps");
    expect(
      within(section).getByRole("table", { name: /Historical data coverage for each window/ })
    ).toBeInTheDocument();
    expect(within(section).getByText("Historical coverage and provenance")).toBeInTheDocument();
  });

  it("handles missing historical data honestly and shows chart empty states", async () => {
    vi.mocked(api.fetchHistoricalConditions).mockResolvedValue({
      data: makeUnavailableHistorical(),
      meta,
    });
    renderSection();
    await waitFor(() => expect(screen.getByText("No observed CPCB AQI is available.")).toBeInTheDocument());
    expect(screen.queryByText(/NaN|Infinity/)).not.toBeInTheDocument();
    expect(screen.getByText("No rainfall history")).toBeInTheDocument();
    expect(screen.getByText("No forecast hourly data")).toBeInTheDocument();
    expect(screen.getAllByText("Insufficient historical coverage").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Unavailable").length).toBeGreaterThan(0);
    expect(screen.getByText("Previous-night conditions are unavailable. No previous-night weather values are available.")).toBeInTheDocument();
    expect(screen.getByText("Not measured — actual ground moisture is unavailable.")).toBeInTheDocument();
    expect(screen.queryByText("0.0 mm")).not.toBeInTheDocument();
    expect(screen.queryByText(/^0°$/)).not.toBeInTheDocument();
    expect(screen.queryByText("N (0°)")).not.toBeInTheDocument();
  });

  it("handles invalid numeric values without rendering NaN, Infinity or zero substitutes", async () => {
    const base = makeHistoricalConditions();
    const regional = base.dew_and_ground_moisture.regional_atmospheric_dew_potential;
    const context = regional.historical_context;
    const invalid = makeHistoricalConditions({
      dew_and_ground_moisture: {
        ...base.dew_and_ground_moisture,
        regional_atmospheric_dew_potential: {
          ...regional,
          historical_context: {
            ...context,
            previous_night: {
              ...context.previous_night,
              min_temperature_c: Number.NaN,
              mean_relative_humidity_2m: Number.POSITIVE_INFINITY,
              min_dew_point_depression_c: "bad" as unknown as number,
            },
            recent_rainfall: {
              "24h": makeHistoricalRainfallWindow({ accumulation_mm: Number.NaN }),
              "3d": makeHistoricalRainfallWindow({
                accumulation_mm: "bad" as unknown as number,
              }),
              "7d": makeHistoricalRainfallWindow({ accumulation_mm: Number.POSITIVE_INFINITY }),
            },
            recent_wind_and_cloud: {
              "24h": makeHistoricalWindCloudWindow({
                wind_speed_mean_kmh: Number.NaN,
                wind_speed_max_kmh: Number.POSITIVE_INFINITY,
                cloud_cover_mean_percent: "bad" as unknown as number,
                wind_direction: makeHistoricalWindDirection({
                  dominant_direction_deg: Number.NaN,
                  dominant_direction_cardinal: null,
                  transport_toward_deg: -5,
                }),
              }),
              "7d": makeHistoricalWindCloudWindow({
                wind_direction: makeHistoricalWindDirection({
                  dominant_direction_deg: 400,
                  transport_toward_deg: Number.NaN,
                }),
              }),
            },
          },
        },
      },
      heat_persistence: {
        ...base.heat_persistence,
        previous_24h: {
          ...base.heat_persistence.previous_24h,
          max_temperature_c: Number.NaN,
          min_temperature_c: Number.POSITIVE_INFINITY,
        },
        expected_practice_period: {
          ...base.heat_persistence.expected_practice_period,
          temperature_max_c: Number.NaN,
        },
        forecast_conditions: {
          ...base.heat_persistence.forecast_conditions,
          hourly: [
            makeHistoricalWeatherSlot({
              forecast_at: "2026-12-16T06:00:00Z",
              temperature_2m: Number.NaN,
              dew_point_2m: Number.POSITIVE_INFINITY,
            }),
          ],
        },
      },
    });
    vi.mocked(api.fetchHistoricalConditions).mockResolvedValue({ data: invalid, meta });
    renderSection();
    await waitFor(() => expect(screen.getByText("No rainfall history")).toBeInTheDocument());
    expect(screen.queryByText(/NaN|Infinity|undefined/)).not.toBeInTheDocument();
    expect(screen.getAllByText("Unavailable").length).toBeGreaterThan(0);
    expect(screen.queryByText("N (0°)")).not.toBeInTheDocument();
    expect(screen.queryByText(/Toward .*0°/)).not.toBeInTheDocument();
    expect(screen.getByText("No forecast hourly data")).toBeInTheDocument();
  });

  it("handles a partial API response without crashing or inventing sections", async () => {
    const partial = {
      ...makeHistoricalConditions(),
      windows: [],
      air_quality_trend: undefined,
      dew_and_ground_moisture: undefined,
      heat_persistence: undefined,
    };
    vi.mocked(api.fetchHistoricalConditions).mockResolvedValue({
      data: partial as unknown as ReturnType<typeof makeHistoricalConditions>,
      meta,
    });
    renderSection();
    await waitFor(() => expect(screen.getByText("Historical coverage is unavailable.")).toBeInTheDocument());
    expect(screen.getByText("No observed CPCB AQI is available.")).toBeInTheDocument();
    expect(screen.getByText("No rainfall history")).toBeInTheDocument();
    expect(screen.getByText("No forecast hourly data")).toBeInTheDocument();
    expect(screen.getByText("Previous-night conditions are unavailable. No values are invented.")).toBeInTheDocument();
    expect(screen.getByText("Not measured — actual ground moisture is unavailable.")).toBeInTheDocument();
    expect(screen.queryByText(/NaN|Infinity/)).not.toBeInTheDocument();
  });

  it("shows API errors and retries successfully", async () => {
    vi.mocked(api.fetchHistoricalConditions).mockRejectedValueOnce(
      new ApiClientError({ code: "HTTP_500", message: "raw server failure", status: 500 })
    );
    renderSection();
    await waitFor(() =>
      expect(screen.getByText("Historical conditions service error")).toBeInTheDocument()
    );
    expect(
      screen.getByText("The historical conditions service is temporarily unavailable. Retry shortly.")
    ).toBeInTheDocument();
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Retry historical conditions" }));
    await waitFor(() =>
      expect(screen.getByRole("heading", { name: "Air quality history" })).toBeInTheDocument()
    );
    expect(api.fetchHistoricalConditions).toHaveBeenCalledTimes(2);
  });

  it("prevents stale responses from replacing the newly selected ground", async () => {
    type FetchResult = Awaited<ReturnType<typeof api.fetchHistoricalConditions>>;
    let resolveFirst!: (value: FetchResult) => void;
    let resolveSecond!: (value: FetchResult) => void;
    vi.mocked(api.fetchHistoricalConditions)
      .mockImplementationOnce(
        () => new Promise<FetchResult>((resolve) => { resolveFirst = resolve; })
      )
      .mockImplementationOnce(
        () => new Promise<FetchResult>((resolve) => { resolveSecond = resolve; })
      );

    const { rerender } = render(
      <HistoricalConditionsSection groundId="g1" practiceHorizonHours={24} />
    );
    await waitFor(() => expect(api.fetchHistoricalConditions).toHaveBeenCalledWith("g1", 24));
    rerender(<HistoricalConditionsSection groundId="g2" practiceHorizonHours={24} />);
    await waitFor(() => expect(api.fetchHistoricalConditions).toHaveBeenCalledWith("g2", 24));
    expect(screen.getByText("Loading historical environmental intelligence...")).toBeInTheDocument();

    await act(async () => {
      resolveSecond({ data: withRain24(3.3), meta });
    });
    await waitFor(() => expect(screen.getByText("3.3 mm")).toBeInTheDocument());

    await act(async () => {
      resolveFirst({ data: withRain24(9.9), meta });
    });
    expect(screen.getByText("3.3 mm")).toBeInTheDocument();
    expect(screen.queryByText("9.9 mm")).not.toBeInTheDocument();
  });

  it("supports keyboard details toggling and manual refresh", async () => {
    const user = userEvent.setup();
    renderSection();
    await waitFor(() =>
      expect(screen.getByRole("heading", { name: "Air quality history" })).toBeInTheDocument()
    );
    const summary = screen.getByText("Patterns, sudden changes and air-quality notes");
    const details = summary.closest("details");
    expect(details).not.toBeNull();
    expect(details?.open).toBe(false);
    await user.click(summary);
    expect(details?.open).toBe(true);
    await user.click(screen.getByRole("button", { name: "Refresh historical conditions" }));
    await waitFor(() => expect(api.fetchHistoricalConditions).toHaveBeenCalledTimes(2));
  });
});

describe("PracticeContextCard", () => {
  beforeEach(() => {
    vi.mocked(api.fetchHistoricalConditions).mockReset();
    vi.mocked(api.fetchHistoricalConditions).mockResolvedValue({
      data: makeHistoricalConditions(),
      meta,
    });
  });

  it("shows contextual explanations and a link to full historical conditions", async () => {
    render(
      <MemoryRouter>
        <PracticeContextCard groundId="g1" horizonHours={48} />
      </MemoryRouter>
    );
    expect(screen.getByText("Loading historical context...")).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.getByText(/Recent rainfall may affect surface recovery/)).toBeInTheDocument()
    );
    expect(api.fetchHistoricalConditions).toHaveBeenCalledWith("g1", 48);
    expect(screen.getByText(/Persistent hot conditions may influence practice planning/)).toBeInTheDocument();
    expect(screen.getByText(/Wind conditions may affect bowling and fielding/)).toBeInTheDocument();
    expect(screen.getByText(/Previous-night humidity may contribute to atmospheric dew potential/)).toBeInTheDocument();
    expect(
      screen.getByText(/These do not change practice-window score, ranking, weights or confidence/i)
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "View full historical conditions" })).toHaveAttribute(
      "href",
      "/grounds/g1#historical-conditions"
    );
  });

  it("shows an error with retry without affecting practice windows", async () => {
    vi.mocked(api.fetchHistoricalConditions)
      .mockRejectedValueOnce(new ApiClientError({ code: "HTTP_429", message: "busy", status: 429 }))
      .mockResolvedValueOnce({ data: makeHistoricalConditions(), meta });
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <PracticeContextCard groundId="g1" horizonHours={24} />
      </MemoryRouter>
    );
    await waitFor(() => expect(screen.getByText("Too many requests")).toBeInTheDocument());
    expect(screen.getByText(/Practice windows and scores are unaffected/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Retry historical context" }));
    await waitFor(() =>
      expect(screen.getByText(/Recent rainfall may affect surface recovery/)).toBeInTheDocument()
    );
  });
});

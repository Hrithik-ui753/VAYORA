import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AirQualityPage } from "../pages/AirQualityPage";
import * as api from "../api";
import { makeAirQuality, makeForecastSlot, makeGround, makeObservedRecord, meta } from "./fixtures";

vi.mock("../api", () => ({
  fetchGrounds: vi.fn(),
  fetchAirQuality: vi.fn(),
}));

function renderPage(initialEntry = "/air-quality?ground=g1") {
  return render(
    <MemoryRouter initialEntries={[initialEntry]}>
      <AirQualityPage />
    </MemoryRouter>
  );
}

function airQualityWithObservedAndForecast() {
  const base = makeAirQuality();
  return makeAirQuality({
    observed: {
      available: true,
      usable_for_scoring: true,
      effective_status: "fresh",
      record: makeObservedRecord(),
      data_age_minutes: 15,
      warnings: [],
      note: "",
    },
    forecast: {
      ...base.forecast,
      is_mock: false,
      is_stale: false,
      effective_status: "fresh",
      data_age_minutes: 12,
      slots: [makeForecastSlot()],
      slot_count: 1,
    },
  });
}

describe("AirQualityPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.fetchGrounds).mockResolvedValue({
      data: { count: 1, city: null, grounds: [makeGround()] },
      meta,
    });
    vi.mocked(api.fetchAirQuality).mockResolvedValue({ data: airQualityWithObservedAndForecast(), meta });
  });

  it("shows observed CPCB data separately from modelled forecast data with IST chart labeling", async () => {
    renderPage();
    await waitFor(() => expect(screen.getByText("Observed CPCB AQI")).toBeInTheDocument());
    expect(screen.getByText("Alpha Station")).toBeInTheDocument();
    expect(screen.getByText(/AQI: 142/)).toBeInTheDocument();
    expect(screen.getByText(/Source: CPCB \(observed\)/)).toBeInTheDocument();
    expect(screen.getByText(/Observed 01 Jan 2026, 10:30 IST/)).toBeInTheDocument();
    expect(screen.getByText("Fresh forecast")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Modelled forecast" })).toBeInTheDocument();
    expect(
      screen.getByRole("img", {
        name: /Modelled hourly forecast chart for PM2.5 and PM10 at Alpha Ground, 1 hourly slots, times in IST/i,
      })
    ).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Source and timestamp" })).toBeInTheDocument();
    expect(screen.getByText(/Observed CPCB AQI comes from a monitoring station/)).toBeInTheDocument();
  });

  it("warns explicitly when the modelled forecast is stale", async () => {
    const base = makeAirQuality();
    vi.mocked(api.fetchAirQuality).mockResolvedValue({
      data: makeAirQuality({
        forecast: {
          ...base.forecast,
          is_stale: true,
          effective_status: "stale",
          data_age_minutes: 600,
          slots: [makeForecastSlot()],
          slot_count: 1,
        },
      }),
      meta,
    });
    renderPage();
    await waitFor(() => expect(screen.getByText("Modelled forecast is stale")).toBeInTheDocument());
    expect(screen.getByRole("alert")).toHaveTextContent(/marked stale/);
    expect(screen.getByText("Stale forecast")).toBeInTheDocument();
  });

  it("shows an explicit empty state when no forecast data is available", async () => {
    const base = makeAirQuality();
    vi.mocked(api.fetchAirQuality).mockResolvedValue({
      data: makeAirQuality({
        forecast: {
          ...base.forecast,
          available: false,
          slots: [],
          slot_count: 0,
          returned_hours: 0,
          effective_status: "unavailable",
          warnings: ["Forecast provider unavailable."],
        },
      }),
      meta,
    });
    renderPage();
    await waitFor(() => expect(screen.getByText("No forecast data")).toBeInTheDocument());
    expect(screen.getAllByText("Forecast provider unavailable.").length).toBeGreaterThan(0);
    expect(screen.getByText("Forecast unavailable.")).toBeInTheDocument();
  });

  it("shows a no-grounds state without requesting air quality", async () => {
    vi.mocked(api.fetchGrounds).mockResolvedValue({
      data: { count: 0, city: null, grounds: [] },
      meta,
    });
    renderPage("/air-quality");
    await waitFor(() => expect(screen.getByText("No grounds registered yet")).toBeInTheDocument());
    expect(api.fetchAirQuality).not.toHaveBeenCalled();
  });

  it("shows an error state and retries air quality", async () => {
    vi.mocked(api.fetchAirQuality)
      .mockRejectedValueOnce(new Error("Air quality service unavailable"))
      .mockResolvedValue({ data: airQualityWithObservedAndForecast(), meta });
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByText("Unable to load air quality")).toBeInTheDocument());
    expect(screen.getByText("Air quality service unavailable")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Retry air quality" }));
    await waitFor(() => expect(screen.getByText("Alpha Station")).toBeInTheDocument());
    expect(api.fetchAirQuality).toHaveBeenCalledTimes(2);
  });

  it("labels forecast units and exposes sr-only pollutant values", async () => {
    renderPage();
    await waitFor(() => expect(screen.getByText(/Forecast concentration unit: µg\/m³/)).toBeInTheDocument());
    expect(screen.getByRole("list", { name: "Modelled forecast pollutant values" })).toHaveTextContent(
      "PM2.5 48.5 µg/m³"
    );
    expect(
      screen.getByRole("img", {
        name: /Modelled hourly forecast chart for PM2.5 and PM10 at Alpha Ground, 1 hourly slots, times in IST/i,
      })
    ).toBeInTheDocument();
  });

  it("hides the previous ground's data while a newly selected ground is loading or fails", async () => {
    vi.mocked(api.fetchGrounds).mockResolvedValue({
      data: {
        count: 2,
        city: null,
        grounds: [makeGround(), makeGround({ ground_id: "g2", ground_name: "Beta Ground" })],
      },
      meta,
    });
    let rejectSecond: (err: Error) => void = () => undefined;
    vi.mocked(api.fetchAirQuality)
      .mockResolvedValueOnce({ data: airQualityWithObservedAndForecast(), meta })
      .mockImplementationOnce(
        () =>
          new Promise((_resolve, reject) => {
            rejectSecond = reject;
          })
      );
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByText("Alpha Station")).toBeInTheDocument());

    await user.selectOptions(screen.getByRole("combobox", { name: "Select ground" }), "g2");
    await waitFor(() => expect(screen.getByText("Loading air quality...")).toBeInTheDocument());
    expect(screen.queryByText("Alpha Station")).not.toBeInTheDocument();

    await act(async () => {
      rejectSecond(new Error("Beta air quality unavailable"));
    });
    await waitFor(() =>
      expect(screen.getByText("Unable to load air quality")).toBeInTheDocument()
    );
    expect(screen.getByText("Beta air quality unavailable")).toBeInTheDocument();
    expect(screen.queryByText("Alpha Station")).not.toBeInTheDocument();
  });
});

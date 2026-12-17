import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../auth";
import { PracticeSessionsPage } from "../pages/PracticeSessionsPage";
import * as api from "../api";
import { ApiClientError } from "../api/client";
import { makeConfidence, makeGround, makeWindow, meta } from "./fixtures";
import type {
  CreatePracticeSessionResult,
  ForecastFreshness,
  PracticeSession,
  PracticeWindowRecommendations,
  ReplanEvaluation,
  ReplanRecord,
  WindowEvaluation,
} from "../types";

vi.mock("../api", () => ({
  fetchGrounds: vi.fn(),
  fetchPracticeSessions: vi.fn(),
  fetchPracticeSessionRecommendations: vi.fn(),
  createPracticeSession: vi.fn(),
  evaluatePracticeSessionReplan: vi.fn(),
  confirmPracticeSessionReplan: vi.fn(),
}));

vi.mock("../auth/config", () => ({ getCognitoConfig: () => null, isAuthConfigured: () => false, isAuthRequired: () => false }));
vi.mock("../auth/cognito", () => ({ clearTokens: vi.fn(), getAccessToken: () => null, signIn: vi.fn() }));

function makeFreshness(overrides: Partial<ForecastFreshness> = {}): ForecastFreshness {
  return {
    available: true,
    source: "Open-Meteo Air Quality API",
    source_type: "modelled_forecast",
    is_mock: false,
    fetched_at: "2026-01-01T23:30:00Z",
    data_age_minutes: 60,
    stale_after_minutes: 360,
    is_stale: false,
    validation_status: "valid",
    horizon_start: "2026-01-01T00:00:00Z",
    horizon_end: "2026-01-03T00:00:00Z",
    usable_slot_count: 48,
    ...overrides,
  };
}

function makeEvaluation(overrides: Partial<WindowEvaluation> = {}): WindowEvaluation {
  return {
    ground_id: "g1",
    ground_name: "Alpha Ground",
    duration_hours: 2,
    start: "2026-01-02T00:30:00Z",
    end: "2026-01-02T02:30:00Z",
    available: true,
    status: "available",
    score: 78,
    confidence: makeConfidence(),
    data_freshness: makeFreshness(),
    missing_data: [],
    stale_data: [],
    warnings: [],
    pollutants_considered: ["pm2_5", "pm10", "ozone", "nitrogen_dioxide"],
    explanation:
      "This window uses modelled regional forecast data, not measured ground-level readings. It is a comparative planning indicator, not a medical safety claim.",
    ...overrides,
  };
}

function makeSession(overrides: Partial<PracticeSession> = {}): PracticeSession {
  return {
    session_id: "ps_1111111111111111",
    ground_id: "g1",
    ground_name: "Alpha Ground",
    planned_start: "2026-01-02T00:30:00Z",
    planned_end: "2026-01-02T02:30:00Z",
    original_planned_start: "2026-01-02T00:30:00Z",
    original_planned_end: "2026-01-02T02:30:00Z",
    duration_hours: 2,
    practice_type: "batting",
    status: "planned",
    version: 1,
    created_at: "2026-01-01T12:00:00Z",
    updated_at: "2026-01-01T12:00:00Z",
    last_replanned_at: null,
    replan_count: 0,
    replan_history: [],
    planned_date: "2026-01-02",
    preferred_start_time: "06:00",
    ...overrides,
  };
}

function makeRecommendations(
  overrides: Partial<PracticeWindowRecommendations> = {}
): PracticeWindowRecommendations {
  return {
    ground_id: "g1",
    ground_name: "Alpha Ground",
    generated_at: "2026-01-01T23:30:00Z",
    duration_hours: 2,
    horizon_hours: 48,
    available: true,
    windows: [
      makeWindow({
        window_id: "rec-w1",
        rank: 1,
        start: "2026-01-02T00:30:00Z",
        end: "2026-01-02T02:30:00Z",
        score: 82,
        hourly_slot_count: 2,
        explanation: "Better modelled conditions across both requested hours.",
      }),
    ],
    confidence: makeConfidence(),
    data_freshness: makeFreshness(),
    missing_data: [],
    stale_data: [],
    warnings: [],
    limitations: ["Uses hourly modelled forecast data only."],
    explanation: "Ranked 1 duration-aware window from modelled forecast data.",
    notes: ["Observed CPCB readings are kept separate and are not used as hourly forecasts."],
    ...overrides,
  };
}

function makeReplanRecord(overrides: Partial<ReplanRecord> = {}): ReplanRecord {
  return {
    replan_id: "rp_1111111111111111",
    sequence: 1,
    decided_at: "2026-01-01T13:00:00Z",
    selected_alternative_id: "alt-1",
    original_window: makeEvaluation({ score: 35, start: "2026-01-02T00:30:00Z", end: "2026-01-02T02:30:00Z" }),
    replacement_window: makeEvaluation({ score: 80, start: "2026-01-02T04:30:00Z", end: "2026-01-02T06:30:00Z" }),
    reason: "Forecast shifted to a cleaner later window.",
    comparison_summary:
      "Replacement window scores 80.0 versus the original 35.0 (+45.0) for the same 2-hour duration.",
    session_version_before: 1,
    ...overrides,
  };
}

function makeReplanEvaluation(overrides: Partial<ReplanEvaluation> = {}): ReplanEvaluation {
  return {
    session_id: "ps_1111111111111111",
    ground_id: "g1",
    ground_name: "Alpha Ground",
    evaluated_at: "2026-01-01T13:00:00Z",
    session_version: 1,
    requires_confirmation: true,
    available: true,
    original_evaluation: makeEvaluation({ score: 35 }),
    alternatives: [
      {
        alternative_id: "alt-1",
        rank: 1,
        start: "2026-01-02T04:30:00Z",
        end: "2026-01-02T06:30:00Z",
        score: 80,
        confidence: makeConfidence(),
        data_freshness: makeFreshness(),
        pollutants_considered: ["pm2_5", "pm10"],
        warnings: [],
        missing_data: [],
        stale_data: [],
        explanation: "Better modelled conditions in the alternative window.",
        comparison_summary:
          "Replacement window scores 80.0 versus the original 35.0 (+45.0) for the same 2-hour duration.",
        score_delta_vs_original: 45,
      },
    ],
    no_alternative_reason: null,
    confidence: makeConfidence(),
    data_freshness: makeFreshness(),
    missing_data: [],
    stale_data: [],
    warnings: [],
    limitations: ["Forecast-only evaluation."],
    explanation:
      "The original session has not been changed. Review the alternatives and explicitly confirm a replacement.",
    notes: ["You must explicitly confirm before any change is applied."],
    ...overrides,
  };
}

function makeCreateResult(overrides: Partial<CreatePracticeSessionResult> = {}): CreatePracticeSessionResult {
  return {
    session: makeSession(),
    evaluation: makeEvaluation(),
    recommendations: makeRecommendations(),
    ...overrides,
  };
}

function renderPage() {
  return render(
    <MemoryRouter initialEntries={["/practice-sessions"]}>
      <AuthProvider>
        <PracticeSessionsPage />
      </AuthProvider>
    </MemoryRouter>
  );
}

describe("PracticeSessionsPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.fetchGrounds).mockResolvedValue({
      data: { count: 1, city: null, grounds: [makeGround()] },
      meta,
    });
    vi.mocked(api.fetchPracticeSessions).mockResolvedValue({
      data: { count: 0, sessions: [] },
      meta,
    });
    vi.mocked(api.fetchPracticeSessionRecommendations).mockResolvedValue({
      data: makeRecommendations(),
      meta,
    });
    vi.mocked(api.createPracticeSession).mockResolvedValue({
      data: makeCreateResult(),
      meta,
    });
    vi.mocked(api.evaluatePracticeSessionReplan).mockResolvedValue({
      data: makeReplanEvaluation(),
      meta,
    });
    vi.mocked(api.confirmPracticeSessionReplan).mockResolvedValue({
      data: {
        session: makeSession({
          status: "replanned",
          version: 2,
          planned_start: "2026-01-02T04:30:00Z",
          planned_end: "2026-01-02T06:30:00Z",
          last_replanned_at: "2026-01-01T13:00:00Z",
          replan_count: 1,
          replan_history: [makeReplanRecord()],
        }),
        decision: makeReplanRecord(),
      },
      meta,
    });
  });

  it("renders recommended windows with explanation, confidence and freshness", async () => {
    renderPage();
    await waitFor(() => expect(screen.getByText(/Rank #1:/)).toBeInTheDocument());
    expect(screen.getByText("Suitability score: 82.0 / 100")).toBeInTheDocument();
    expect(screen.queryByText("Duplicate score")).not.toBeInTheDocument();
    expect(screen.getByText("Better modelled conditions across both requested hours.")).toBeInTheDocument();
    expect(screen.getByText(/Ranked 1 duration-aware window/)).toBeInTheDocument();
    expect(screen.getByText("Forecast data is fresh")).toBeInTheDocument();
    expect(screen.getByText("02 Jan 2026, 05:00 IST")).toBeInTheDocument();
    expect(screen.getAllByText(/Confidence:/).length).toBeGreaterThan(0);
    expect(screen.getByText(/Observed CPCB readings are kept separate/)).toBeInTheDocument();
    expect(screen.getByText(/not medical safety claims/)).toBeInTheDocument();
  });

  it("uses a recommended window to fill the form and creates a session with IST offset", async () => {
    vi.mocked(api.fetchPracticeSessions)
      .mockResolvedValueOnce({ data: { count: 0, sessions: [] }, meta })
      .mockResolvedValue({ data: { count: 1, sessions: [makeSession()] }, meta });
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByText(/Rank #1:/)).toBeInTheDocument());

    await user.click(
      screen.getByRole("button", { name: /Use window 1 starting 02 Jan 2026, 06:00 IST/i })
    );
    expect(screen.getByLabelText(/planned date/i)).toHaveValue("2026-01-02");
    expect(screen.getByLabelText(/preferred start time/i)).toHaveValue("06:00");

    await user.selectOptions(screen.getByLabelText(/duration/i), "3");
    await user.selectOptions(screen.getByLabelText(/practice type/i), "batting");
    await waitFor(() =>
      expect(api.fetchPracticeSessionRecommendations).toHaveBeenLastCalledWith("g1", 3)
    );

    await user.click(screen.getByRole("button", { name: /plan practice session/i }));
    await waitFor(() =>
      expect(api.createPracticeSession).toHaveBeenCalledWith({
        ground_id: "g1",
        planned_start: "2026-01-02T06:00:00+05:30",
        duration_hours: 3,
        practice_type: "batting",
      })
    );
    expect(screen.getByRole("status")).toHaveTextContent(/Practice session planned/);
    expect(screen.getByText("Planned session evaluation")).toBeInTheDocument();
    await waitFor(() => expect(screen.getAllByText(/ps_1111111111111111/).length).toBeGreaterThan(0));
  });

  it("shows loading state while sessions are loading", async () => {
    vi.mocked(api.fetchPracticeSessions).mockImplementation(
      () => new Promise(() => undefined)
    );
    renderPage();
    await waitFor(() =>
      expect(screen.getByText("Loading your practice sessions...")).toBeInTheDocument()
    );
  });

  it("shows error and empty states for sessions and recommendations", async () => {
    vi.mocked(api.fetchPracticeSessions).mockRejectedValue(new Error("Sessions unavailable"));
    vi.mocked(api.fetchPracticeSessionRecommendations).mockResolvedValue({
      data: makeRecommendations({
        available: false,
        windows: [],
        explanation: "No usable forecast data is available for this ground.",
        missing_data: ["No stored forecast data is available for this ground."],
        confidence: makeConfidence({ confidence_level: "unknown", confidence_score: 0 }),
        data_freshness: makeFreshness({
          available: false,
          source: null,
          source_type: null,
          fetched_at: null,
          data_age_minutes: null,
          validation_status: "unavailable",
          usable_slot_count: 0,
        }),
      }),
      meta,
    });
    renderPage();
    await waitFor(() =>
      expect(screen.getByText("Unable to load your practice sessions")).toBeInTheDocument()
    );
    expect(screen.getByText("Sessions unavailable")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText("No suitable window available")).toBeInTheDocument());
    expect(screen.getByText("No usable forecast data")).toBeInTheDocument();
    expect(
      await screen.findAllByText("No stored forecast data is available for this ground.")
    ).not.toHaveLength(0);
  });

  it("shows empty sessions state", async () => {
    renderPage();
    await waitFor(() => expect(screen.getByText("No practice sessions yet")).toBeInTheDocument());
  });

  it("renders stale and missing data warnings explicitly", async () => {
    vi.mocked(api.fetchPracticeSessionRecommendations).mockResolvedValue({
      data: makeRecommendations({
        stale_data: ["Forecast fetch is 7.0 hours old and considered stale."],
        missing_data: ["Missing forecast pollutant values in some hours: PM2.5."],
        data_freshness: makeFreshness({ is_stale: true, validation_status: "stale", data_age_minutes: 420 }),
        warnings: ["Forecast data is stale; treat recommendations with caution."],
      }),
      meta,
    });
    renderPage();
    await waitFor(() => expect(screen.getByText("Forecast data is stale")).toBeInTheDocument());
    expect(screen.getByText("Stale data notice")).toBeInTheDocument();
    expect(screen.getByText(/considered stale/)).toBeInTheDocument();
    expect(screen.getByText("Missing or incomplete data")).toBeInTheDocument();
    expect(screen.getByText(/Missing forecast pollutant values/)).toBeInTheDocument();
    expect(screen.getByText(/treat recommendations with caution/)).toBeInTheDocument();
  });

  it("displays backend validation errors when session creation is rejected", async () => {
    vi.mocked(api.createPracticeSession).mockRejectedValue(
      new ApiClientError({
        code: "PLANNED_START_IN_PAST",
        message: "Planned start must be in the future.",
        status: 400,
      })
    );
    const user = userEvent.setup();
    renderPage();
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /plan practice session/i })).toBeEnabled()
    );
    await user.click(screen.getByRole("button", { name: /plan practice session/i }));
    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent("Planned start must be in the future.")
    );
    expect(api.createPracticeSession).toHaveBeenCalledTimes(1);
  });

  it("evaluates replan alternatives, shows comparison, and confirms only after explicit selection", async () => {
    let resolveConfirm: (value: Awaited<ReturnType<typeof api.confirmPracticeSessionReplan>>) => void =
      () => undefined;
    vi.mocked(api.confirmPracticeSessionReplan).mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveConfirm = resolve;
        })
    );
    vi.mocked(api.fetchPracticeSessions)
      .mockResolvedValueOnce({ data: { count: 1, sessions: [makeSession()] }, meta })
      .mockResolvedValue({
        data: {
          count: 1,
          sessions: [makeSession({ status: "replanned", version: 2, replan_count: 1, replan_history: [makeReplanRecord()] })],
        },
        meta,
      });
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByRole("button", { name: /replan session/i })).toBeInTheDocument());

    await user.click(screen.getByRole("button", { name: /replan session/i }));
    await waitFor(() =>
      expect(screen.getByText("Replan session — Alpha Ground")).toBeInTheDocument()
    );
    expect(
      screen.getByRole("region", { name: "Replan session — Alpha Ground" })
    ).toBeInTheDocument();
    expect(api.evaluatePracticeSessionReplan).toHaveBeenCalledWith("ps_1111111111111111");
    expect(
      screen.getByText(/Your stored session has not been changed/)
    ).toBeInTheDocument();
    expect(screen.getByText("Original plan evaluation with current forecast data")).toBeInTheDocument();
    expect(screen.getByText("Confirm replan")).toBeDisabled();
    expect(screen.queryByText("Original plan vs proposed replacement")).not.toBeInTheDocument();

    await user.click(
      screen.getByRole("radio", { name: /Select alternative 1 starting 02 Jan 2026, 10:00 IST/i })
    );
    expect(screen.getByText("Original plan vs proposed replacement")).toBeInTheDocument();
    expect(screen.getAllByText(/Replacement window scores 80.0 versus the original 35.0/).length).toBeGreaterThan(0);
    expect(screen.getByText("Confirm replan")).toBeEnabled();

    await user.type(
      screen.getByLabelText(/Reason for replanning/i),
      "Forecast shifted to a cleaner window."
    );
    await user.click(screen.getByRole("button", { name: "Confirm replan" }));
    expect(screen.getByText("Confirming replan...")).toBeInTheDocument();
    expect(api.confirmPracticeSessionReplan).toHaveBeenCalledWith("ps_1111111111111111", {
      expected_version: 1,
      replacement_start: "2026-01-02T04:30:00Z",
      alternative_window_id: "alt-1",
      reason: "Forecast shifted to a cleaner window.",
    });

    resolveConfirm({
      data: {
        session: makeSession({
          status: "replanned",
          version: 2,
          planned_start: "2026-01-02T04:30:00Z",
          planned_end: "2026-01-02T06:30:00Z",
          replan_count: 1,
          replan_history: [makeReplanRecord()],
        }),
        decision: makeReplanRecord(),
      },
      meta,
    });
    await waitFor(() =>
      expect(screen.getByRole("status")).toHaveTextContent(/Practice session replanned/)
    );
    expect(screen.queryByText("Replan session — Alpha Ground")).not.toBeInTheDocument();
    await waitFor(() => expect(screen.getByText("Replanning history")).toBeInTheDocument());
  });

  it("cancelling a replan leaves the session unchanged and does not confirm", async () => {
    vi.mocked(api.fetchPracticeSessions).mockResolvedValue({
      data: { count: 1, sessions: [makeSession()] },
      meta,
    });
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByRole("button", { name: /replan session/i })).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: /replan session/i }));
    await waitFor(() => expect(screen.getByText("Replan session — Alpha Ground")).toBeInTheDocument());
    await user.click(
      screen.getByRole("radio", { name: /Select alternative 1 starting 02 Jan 2026, 10:00 IST/i })
    );
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByText("Replan session — Alpha Ground")).not.toBeInTheDocument();
    expect(api.confirmPracticeSessionReplan).not.toHaveBeenCalled();
    expect(screen.getByText("planned")).toBeInTheDocument();
  });

  it("recovers from stale confirmation conflicts by clearing the panel, refreshing sessions, and re-evaluating fresh data", async () => {
    const updatedSession = makeSession({
      status: "replanned",
      version: 2,
      planned_start: "2026-01-02T04:30:00Z",
      planned_end: "2026-01-02T06:30:00Z",
      replan_count: 1,
      replan_history: [makeReplanRecord()],
    });
    vi.mocked(api.fetchPracticeSessions)
      .mockResolvedValueOnce({ data: { count: 1, sessions: [makeSession()] }, meta })
      .mockResolvedValue({ data: { count: 1, sessions: [updatedSession] }, meta });
    vi.mocked(api.confirmPracticeSessionReplan)
      .mockRejectedValueOnce(
        new ApiClientError({
          code: "SESSION_VERSION_CONFLICT",
          message: "Session was updated by another request.",
          status: 409,
        })
      )
      .mockResolvedValue({
        data: {
          session: makeSession({
            status: "replanned",
            version: 3,
            planned_start: "2026-01-02T04:30:00Z",
            planned_end: "2026-01-02T06:30:00Z",
            replan_count: 2,
            replan_history: [makeReplanRecord()],
          }),
          decision: makeReplanRecord({ sequence: 2, session_version_before: 2 }),
        },
        meta,
      });
    vi.mocked(api.evaluatePracticeSessionReplan)
      .mockResolvedValueOnce({ data: makeReplanEvaluation(), meta })
      .mockResolvedValueOnce({
        data: makeReplanEvaluation({
          session_version: 2,
          original_evaluation: makeEvaluation({
            score: 35,
            start: "2026-01-02T04:30:00Z",
            end: "2026-01-02T06:30:00Z",
          }),
        }),
        meta,
      });

    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByRole("button", { name: /replan session/i })).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: /replan session/i }));
    await waitFor(() =>
      expect(screen.getByRole("radio", { name: /Select alternative 1/i })).toBeInTheDocument()
    );
    await user.click(screen.getByRole("radio", { name: /Select alternative 1/i }));
    await user.click(screen.getByRole("button", { name: "Confirm replan" }));

    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent(/session list has been refreshed/i)
    );
    expect(screen.getByRole("alert")).toHaveTextContent(/evaluate fresh alternatives/i);
    expect(screen.queryByText("Replan session — Alpha Ground")).not.toBeInTheDocument();
    expect(api.fetchPracticeSessions).toHaveBeenCalledTimes(2);
    expect(await screen.findByText(/version 2/)).toBeInTheDocument();

    // Re-evaluating after the refresh uses the fresh session version, not the stale one.
    await user.click(screen.getByRole("button", { name: /replan session/i }));
    await waitFor(() => expect(api.evaluatePracticeSessionReplan).toHaveBeenCalledTimes(2));
    await waitFor(() =>
      expect(screen.getByRole("radio", { name: /Select alternative 1/i })).toBeInTheDocument()
    );
    await user.click(screen.getByRole("radio", { name: /Select alternative 1/i }));
    await user.click(screen.getByRole("button", { name: "Confirm replan" }));
    await waitFor(() =>
      expect(api.confirmPracticeSessionReplan).toHaveBeenLastCalledWith(
        "ps_1111111111111111",
        expect.objectContaining({ expected_version: 2, alternative_window_id: "alt-1" })
      )
    );
    await waitFor(() =>
      expect(screen.getByRole("status")).toHaveTextContent(/Practice session replanned/)
    );
  });

  it("ignores out-of-order replan evaluation responses from superseded clicks", async () => {
    const sessionOne = makeSession({
      session_id: "ps_1111111111111111",
      ground_name: "First Ground",
    });
    const sessionTwo = makeSession({
      session_id: "ps_2222222222222222",
      ground_name: "Second Ground",
    });
    vi.mocked(api.fetchPracticeSessions).mockResolvedValue({
      data: { count: 2, sessions: [sessionOne, sessionTwo] },
      meta,
    });
    let resolveFirst: (
      value: Awaited<ReturnType<typeof api.evaluatePracticeSessionReplan>>
    ) => void = () => undefined;
    let resolveSecond: (
      value: Awaited<ReturnType<typeof api.evaluatePracticeSessionReplan>>
    ) => void = () => undefined;
    vi.mocked(api.evaluatePracticeSessionReplan).mockImplementation(
      (sessionId) =>
        new Promise((resolve) => {
          if (sessionId === sessionOne.session_id) resolveFirst = resolve;
          else resolveSecond = resolve;
        })
    );

    const user = userEvent.setup();
    renderPage();
    await waitFor(() =>
      expect(screen.getAllByRole("button", { name: /replan session/i })).toHaveLength(2)
    );
    await user.click(screen.getAllByRole("button", { name: /replan session/i })[0]);
    await waitFor(() =>
      expect(api.evaluatePracticeSessionReplan).toHaveBeenCalledWith(sessionOne.session_id)
    );
    const remainingReplanButtons = screen.getAllByRole("button", { name: /^replan session$/i });
    expect(remainingReplanButtons).toHaveLength(1);
    await user.click(remainingReplanButtons[0]);
    await waitFor(() =>
      expect(api.evaluatePracticeSessionReplan).toHaveBeenCalledWith(sessionTwo.session_id)
    );

    // The second evaluation resolves first and becomes the active panel.
    await act(async () => {
      resolveSecond({
        data: makeReplanEvaluation({
          session_id: sessionTwo.session_id,
          ground_name: "Second Ground",
        }),
        meta,
      });
      await Promise.resolve();
    });
    await waitFor(() =>
      expect(screen.getByText("Replan session — Second Ground")).toBeInTheDocument()
    );

    // The earlier request for the first session resolves later and must be ignored.
    await act(async () => {
      resolveFirst({
        data: makeReplanEvaluation({
          session_id: sessionOne.session_id,
          ground_name: "First Ground",
        }),
        meta,
      });
      await Promise.resolve();
    });
    expect(screen.getByText("Replan session — Second Ground")).toBeInTheDocument();
    expect(screen.queryByText("Replan session — First Ground")).not.toBeInTheDocument();
  });

  it("shows why no alternative is available and hides confirmation", async () => {
    vi.mocked(api.fetchPracticeSessions).mockResolvedValue({
      data: { count: 1, sessions: [makeSession()] },
      meta,
    });
    vi.mocked(api.evaluatePracticeSessionReplan).mockResolvedValue({
      data: makeReplanEvaluation({
        available: false,
        alternatives: [],
        no_alternative_reason:
          "No usable forecast data is available for this ground, so no alternative can be evaluated.",
      }),
      meta,
    });
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByRole("button", { name: /replan session/i })).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: /replan session/i }));
    await waitFor(() => expect(screen.getByText("No alternative window available")).toBeInTheDocument());
    expect(screen.getByText(/No usable forecast data is available/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Confirm replan" })).not.toBeInTheDocument();
  });

  it("shows session details and replanning history with original versus replacement windows", async () => {
    const historyRecord = makeReplanRecord();
    const replannedSession = makeSession({
      session_id: "ps_2222222222222222",
      status: "replanned",
      version: 2,
      planned_start: "2026-01-02T04:30:00Z",
      planned_end: "2026-01-02T06:30:00Z",
      last_replanned_at: "2026-01-01T13:00:00Z",
      replan_count: 1,
      replan_history: [historyRecord],
    });
    vi.mocked(api.fetchPracticeSessions).mockResolvedValue({
      data: { count: 2, sessions: [replannedSession, makeSession({ session_id: "ps_3333333333333333" })] },
      meta,
    });
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getAllByRole("button", { name: "View details" })).toHaveLength(2));
    await user.click(screen.getAllByRole("button", { name: "View details" })[0]);
    expect(screen.getByText("Replanning history")).toBeInTheDocument();
    expect(screen.getByText("Replan decision #1")).toBeInTheDocument();
    expect(screen.getByText(/Forecast shifted to a cleaner later window/)).toBeInTheDocument();
    expect(screen.getAllByText(/Original:/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/Replacement:/).length).toBeGreaterThan(0);

    await user.click(screen.getByRole("button", { name: "View details" }));
    expect(
      screen.getByText("No replanning decisions have been recorded for this session.")
    ).toBeInTheDocument();
  });

  it("blocks unaligned start times with a clear validation message and no API call", async () => {
    renderPage();
    await waitFor(() => expect(screen.getByLabelText(/planned date/i)).toBeInTheDocument());
    const timeInput = screen.getByLabelText(/preferred start time/i);
    expect(timeInput).toHaveAttribute("step", "1800");
    expect(
      screen.getByText(/Forecast slots align to hourly boundaries; enter :00 or :30 IST/)
    ).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/planned date/i), { target: { value: "2026-01-05" } });
    fireEvent.change(timeInput, { target: { value: "07:15" } });
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /plan practice session/i }));
    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent(
        /Start time must align with hourly forecast slots/
      )
    );
    expect(api.createPracticeSession).not.toHaveBeenCalled();
  });

  it("supports changing the planned date and aligned start time manually", async () => {
    renderPage();
    await waitFor(() => expect(screen.getByLabelText(/planned date/i)).toBeInTheDocument());
    fireEvent.change(screen.getByLabelText(/planned date/i), { target: { value: "2026-01-05" } });
    fireEvent.change(screen.getByLabelText(/preferred start time/i), { target: { value: "07:30" } });
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /plan practice session/i }));
    await waitFor(() =>
      expect(api.createPracticeSession).toHaveBeenCalledWith(
        expect.objectContaining({
          planned_start: "2026-01-05T07:30:00+05:30",
          ground_id: "g1",
        })
      )
    );
  });
});

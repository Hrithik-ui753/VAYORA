import { type FormEvent, useRef, useState } from "react";
import { CalendarClock, Info, RefreshCw, ShieldCheck } from "lucide-react";
import { Card, CardHeader } from "../components/ui/Card";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { EmptyState } from "../components/ui/EmptyState";
import { Input, Textarea } from "../components/ui/Input";
import { Select } from "../components/ui/Select";
import { LoadingState } from "../components/ui/LoadingState";
import {
  confirmPracticeSessionReplan,
  createPracticeSession,
  evaluatePracticeSessionReplan,
  fetchGrounds,
  fetchPracticeSessionRecommendations,
  fetchPracticeSessions,
} from "../api";
import { ApiClientError } from "../api/client";
import { useAuth } from "../auth";
import { useAsync } from "../hooks/useAsync";
import {
  confidenceLabel,
  confidenceTone,
  defaultPlanDate,
  formatDate,
  formatIst,
  formatNumber,
  formatWindow,
  planningStatus,
  toIstParts,
} from "../utils/format";
import type {
  Confidence,
  CreatePracticeSessionResult,
  ForecastFreshness,
  PracticeSession,
  PracticeType,
  ReplanAlternative,
  ReplanEvaluation,
  WindowEvaluation,
} from "../types";

const PRACTICE_TYPES: Array<{ value: PracticeType; label: string }> = [
  { value: "general_practice", label: "General practice" },
  { value: "batting", label: "Batting" },
  { value: "bowling", label: "Bowling" },
  { value: "fielding", label: "Fielding" },
];

function formatScore(score: number | null | undefined): string {
  if (score === null || score === undefined) return "Not scored (no usable data)";
  return `${formatNumber(score, 1)} / 100`;
}

// Forecast slots are hourly boundaries (:00 or :30 in IST depending on the
// stored grid); arbitrary minutes such as :15 can never align with a slot.
function isAlignedStartTime(value: string): boolean {
  return /^(?:[01]\d|2[0-3]):(?:00|30)$/.test(value);
}

function apiErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof ApiClientError) {
    if (err.status === 401) {
      return "Authentication required. Sign in to manage practice sessions.";
    }
    if (err.status === 403) {
      return "Permission denied. You can only manage your own practice sessions.";
    }
    if (err.status === 404) {
      return "Practice session not found. It may belong to another account or no longer exist.";
    }
    if (err.status === 409 && err.code === "SESSION_VERSION_CONFLICT") {
      return "This session was already updated or this confirmation is stale. Refresh the session list and try again.";
    }
    return err.message;
  }
  if (err instanceof Error) return err.message;
  return fallback;
}

function ConfidenceSummary({ confidence }: { confidence: Confidence }) {
  return (
    <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
      <Badge tone={confidenceTone(confidence.confidence_level)}>
        Confidence: {confidenceLabel(confidence.confidence_level)}
      </Badge>
      <span>Score: {formatNumber(confidence.confidence_score, 0)} / 100</span>
      {confidence.data_source && <span>Source: {confidence.data_source}</span>}
      {confidence.last_updated && <span>Updated: {formatDate(confidence.last_updated)}</span>}
    </div>
  );
}

function FreshnessNotice({
  freshness,
  missing = [],
  stale = [],
  warnings = [],
}: {
  freshness: ForecastFreshness;
  missing?: string[];
  stale?: string[];
  warnings?: string[];
}) {
  return (
    <div className="space-y-2 rounded-md border border-line bg-surface p-3 text-xs">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={freshness.available ? (freshness.is_stale ? "warn" : "success") : "danger"}>
          {freshness.available
            ? freshness.is_stale
              ? "Forecast data is stale"
              : "Forecast data is fresh"
            : "No usable forecast data"}
        </Badge>
        {freshness.is_mock && <Badge tone="info">Synthetic mock forecast</Badge>}
        <span className="text-muted">
          Source: {freshness.source ?? "Unavailable"}
          {freshness.source_type ? ` (${freshness.source_type})` : ""}
        </span>
      </div>
      <dl className="grid gap-1 sm:grid-cols-3">
        <div>
          <dt className="text-muted">Forecast fetched</dt>
          <dd className="text-ink">{formatDate(freshness.fetched_at)}</dd>
        </div>
        <div>
          <dt className="text-muted">Data age</dt>
          <dd className="text-ink">
            {freshness.data_age_minutes === null
              ? "Unknown"
              : `${formatNumber(freshness.data_age_minutes, 0)} min (stale after ${freshness.stale_after_minutes} min)`}
          </dd>
        </div>
        <div>
          <dt className="text-muted">Validation status</dt>
          <dd className="text-ink">{freshness.validation_status}</dd>
        </div>
      </dl>
      {freshness.horizon_start && freshness.horizon_end && (
        <p className="text-muted">
          Forecast horizon evaluated: {formatIst(freshness.horizon_start)} to {formatIst(freshness.horizon_end)}.
        </p>
      )}
      {missing.length > 0 && (
        <div>
          <p className="font-medium text-warn">Missing or incomplete data</p>
          <ul className="mt-1 list-disc space-y-1 pl-4 text-muted">
            {missing.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </div>
      )}
      {stale.length > 0 && (
        <div>
          <p className="font-medium text-warn">Stale data notice</p>
          <ul className="mt-1 list-disc space-y-1 pl-4 text-muted">
            {stale.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </div>
      )}
      {warnings.length > 0 && (
        <div>
          <p className="font-medium text-muted">Warnings</p>
          <ul className="mt-1 list-disc space-y-1 pl-4 text-muted">
            {warnings.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

function WindowEvaluationCard({
  title,
  evaluation,
}: {
  title: string;
  evaluation: WindowEvaluation;
}) {
  return (
    <div className="space-y-3 rounded-md border border-line bg-panel p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold text-ink">{title}</h3>
          <p className="text-xs text-muted">
            {formatIst(evaluation.start)} to {formatIst(evaluation.end)} ({evaluation.duration_hours}h)
          </p>
        </div>
        <Badge tone={evaluation.status === "available" ? "success" : evaluation.status === "stale" ? "warn" : "danger"}>
          {planningStatus(evaluation.status)}
        </Badge>
      </div>
      <div className="grid gap-2 text-sm sm:grid-cols-2">
        <div>
          <p className="text-xs uppercase tracking-wide text-muted">Suitability score</p>
          <p className="text-ink">{formatScore(evaluation.score)}</p>
        </div>
        <div>
          <p className="text-xs uppercase tracking-wide text-muted">Data confidence</p>
          <p className="text-ink">
            {confidenceLabel(evaluation.confidence.confidence_level)} (
            {formatNumber(evaluation.confidence.confidence_score, 0)} / 100)
          </p>
        </div>
      </div>
      <p className="text-sm text-ink">{evaluation.explanation}</p>
      <ConfidenceSummary confidence={evaluation.confidence} />
      <FreshnessNotice
        freshness={evaluation.data_freshness}
        missing={evaluation.missing_data}
        stale={evaluation.stale_data}
        warnings={evaluation.warnings}
      />
    </div>
  );
}

function SessionHistory({ session }: { session: PracticeSession }) {
  const wasReplanned =
    session.original_planned_start !== session.planned_start ||
    session.original_planned_end !== session.planned_end ||
    session.replan_count > 0;
  return (
    <div className="mt-4 space-y-3 border-t border-line pt-4 text-sm">
      <dl className="grid gap-2 sm:grid-cols-2">
        <div>
          <dt className="text-xs uppercase tracking-wide text-muted">Session ID</dt>
          <dd className="text-ink">{session.session_id}</dd>
        </div>
        <div>
          <dt className="text-xs uppercase tracking-wide text-muted">Practice type</dt>
          <dd className="text-ink">{planningStatus(session.practice_type)}</dd>
        </div>
        <div>
          <dt className="text-xs uppercase tracking-wide text-muted">Current planned window</dt>
          <dd className="text-ink">{formatWindow(session.planned_start, session.planned_end)}</dd>
        </div>
        <div>
          <dt className="text-xs uppercase tracking-wide text-muted">Original planned window</dt>
          <dd className="text-ink">
            {formatWindow(session.original_planned_start, session.original_planned_end)}
          </dd>
        </div>
        <div>
          <dt className="text-xs uppercase tracking-wide text-muted">Version</dt>
          <dd className="text-ink">{session.version}</dd>
        </div>
        <div>
          <dt className="text-xs uppercase tracking-wide text-muted">Last replanned</dt>
          <dd className="text-ink">
            {session.last_replanned_at ? formatIst(session.last_replanned_at) : "Not replanned"}
          </dd>
        </div>
      </dl>
      {wasReplanned && (
        <p className="text-xs text-muted">
          The original plan is preserved separately from the current plan so every confirmed change remains
          traceable.
        </p>
      )}
      <div>
        <h4 className="text-sm font-semibold text-ink">Replanning history</h4>
        {session.replan_history.length === 0 ? (
          <p className="mt-1 text-xs text-muted">No replanning decisions have been recorded for this session.</p>
        ) : (
          <ol className="mt-2 space-y-3">
            {session.replan_history.map((record) => (
              <li key={record.replan_id} className="rounded-md border border-line bg-surface p-3 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-medium text-ink">Replan decision #{record.sequence}</span>
                  <span className="text-muted">Decided {formatIst(record.decided_at)}</span>
                </div>
                <p className="mt-2 text-ink">
                  <span className="font-medium">Original:</span>{" "}
                  {formatIst(record.original_window.start)} to {formatIst(record.original_window.end)} — score{" "}
                  {formatScore(record.original_window.score)} ({planningStatus(record.original_window.status)})
                </p>
                <p className="mt-1 text-ink">
                  <span className="font-medium">Replacement:</span>{" "}
                  {formatIst(record.replacement_window.start)} to {formatIst(record.replacement_window.end)} — score{" "}
                  {formatScore(record.replacement_window.score)} ({planningStatus(record.replacement_window.status)})
                </p>
                <p className="mt-1 text-muted">Reason: {record.reason}</p>
                <p className="mt-1 text-muted">{record.comparison_summary}</p>
              </li>
            ))}
          </ol>
        )}
      </div>
    </div>
  );
}

function AlternativeCard({
  alternative,
  selected,
  onSelect,
}: {
  alternative: ReplanAlternative;
  selected: boolean;
  onSelect: () => void;
}) {
  return (
    <li>
      <label
        className={`block cursor-pointer rounded-md border p-3 text-sm transition ${
          selected ? "border-accent bg-accent-soft/40" : "border-line bg-panel hover:bg-surface"
        }`}
      >
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="flex items-start gap-2">
            <input
              type="radio"
              name="replan-alternative"
              className="mt-1"
              checked={selected}
              onChange={onSelect}
              aria-label={`Select alternative ${alternative.rank} starting ${formatIst(alternative.start)}`}
            />
            <div>
              <p className="font-medium text-ink">
                Alternative #{alternative.rank}: {formatIst(alternative.start)} to {formatIst(alternative.end)}
              </p>
              <p className="text-xs text-muted">
                Suitability score: {formatScore(alternative.score)}
                {alternative.score_delta_vs_original !== null
                  ? ` (${alternative.score_delta_vs_original >= 0 ? "+" : ""}${formatNumber(alternative.score_delta_vs_original, 1)} vs original)`
                  : ""}
              </p>
            </div>
          </div>
          <Badge tone={confidenceTone(alternative.confidence.confidence_level)}>
            Confidence: {confidenceLabel(alternative.confidence.confidence_level)}
          </Badge>
        </div>
        <p className="mt-2 text-ink">{alternative.comparison_summary}</p>
        <p className="mt-1 text-xs text-muted">{alternative.explanation}</p>
        <div className="mt-2">
          <FreshnessNotice
            freshness={alternative.data_freshness}
            missing={alternative.missing_data}
            stale={alternative.stale_data}
            warnings={alternative.warnings}
          />
        </div>
      </label>
    </li>
  );
}

export function PracticeSessionsPage() {
  const auth = useAuth();
  const groundsState = useAsync(() => fetchGrounds(), []);
  const grounds = groundsState.data?.data.grounds ?? [];
  const sessionsState = useAsync(() => fetchPracticeSessions(), []);

  const [groundId, setGroundId] = useState("");
  const effectiveGroundId = groundId || grounds[0]?.ground_id || "";
  const [planDate, setPlanDate] = useState(defaultPlanDate);
  const [startTime, setStartTime] = useState("06:00");
  const [durationHours, setDurationHours] = useState(2);
  const [practiceType, setPracticeType] = useState<PracticeType>("general_practice");
  const [creating, setCreating] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [creationResult, setCreationResult] = useState<CreatePracticeSessionResult | null>(null);
  const [actionMessage, setActionMessage] = useState<string | null>(null);

  const [selectedSessionId, setSelectedSessionId] = useState<string | null>(null);
  const [evaluatingId, setEvaluatingId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [replan, setReplan] = useState<{ sessionId: string; evaluation: ReplanEvaluation } | null>(null);
  const [selectedAlternativeId, setSelectedAlternativeId] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const [confirming, setConfirming] = useState(false);
  const [replanError, setReplanError] = useState<string | null>(null);
  const replanRequestId = useRef(0);

  const selectedGround =
    grounds.find((ground) => ground.ground_id === effectiveGroundId) ?? null;

  const recommendationsState = useAsync(
    () =>
      effectiveGroundId
        ? fetchPracticeSessionRecommendations(effectiveGroundId, durationHours)
        : Promise.resolve(null),
    [effectiveGroundId, durationHours]
  );
  const recommendations = recommendationsState.data?.data ?? null;

  const sessions = sessionsState.data?.data.sessions ?? [];
  const selectedAlternative =
    replan?.evaluation.alternatives.find(
      (alternative) => alternative.alternative_id === selectedAlternativeId
    ) ?? null;

  const authState =
    !auth.isConfigured ? "Auth disabled (local mode)" : auth.isAuthenticated ? "Signed in" : "Sign in required";

  async function onSubmitPlan(event: FormEvent) {
    event.preventDefault();
    setFormError(null);
    setActionMessage(null);

    if (!effectiveGroundId) {
      setFormError("Select a ground before planning a session.");
      return;
    }
    if (!planDate) {
      setFormError("Choose a planned date.");
      return;
    }
    if (!startTime) {
      setFormError("Choose a preferred start time.");
      return;
    }
    if (!isAlignedStartTime(startTime)) {
      setFormError(
        "Start time must align with hourly forecast slots. Choose a time ending in :00 or :30 IST (for example 06:00 or 06:30)."
      );
      return;
    }
    if (!Number.isInteger(durationHours) || durationHours < 1 || durationHours > 6) {
      setFormError("Duration must be between 1 and 6 whole hours.");
      return;
    }

    // Inputs are interpreted as India Standard Time (UTC+05:30).
    const plannedStart = `${planDate}T${startTime}:00+05:30`;
    setCreating(true);
    try {
      const res = await createPracticeSession({
        ground_id: effectiveGroundId,
        planned_start: plannedStart,
        duration_hours: durationHours,
        practice_type: practiceType,
      });
      setCreationResult(res.data);
      setSelectedSessionId(res.data.session.session_id);
      setActionMessage("Practice session planned. Review the evaluation and recommendations below.");
      sessionsState.reload();
    } catch (err) {
      setFormError(apiErrorMessage(err, "Unable to plan the practice session."));
    } finally {
      setCreating(false);
    }
  }

  async function onEvaluateReplan(session: PracticeSession) {
    const requestId = replanRequestId.current + 1;
    replanRequestId.current = requestId;
    setActionError(null);
    setActionMessage(null);
    setReplanError(null);
    setSelectedSessionId(session.session_id);
    setEvaluatingId(session.session_id);
    try {
      const res = await evaluatePracticeSessionReplan(session.session_id);
      // Ignore responses from superseded evaluations so out-of-order results
      // for different sessions cannot overwrite the active replan panel.
      if (requestId !== replanRequestId.current) return;
      setReplan({ sessionId: session.session_id, evaluation: res.data });
      setSelectedAlternativeId(null);
      setReason("");
    } catch (err) {
      if (requestId !== replanRequestId.current) return;
      setActionError(apiErrorMessage(err, "Unable to evaluate replanning alternatives."));
    } finally {
      if (requestId === replanRequestId.current) {
        setEvaluatingId(null);
      }
    }
  }

  function onCancelReplan() {
    replanRequestId.current += 1;
    setEvaluatingId(null);
    setReplan(null);
    setSelectedAlternativeId(null);
    setReason("");
    setReplanError(null);
  }

  async function onConfirmReplan() {
    if (!replan || !selectedAlternative) return;
    setConfirming(true);
    setReplanError(null);
    try {
      const payload = {
        expected_version: replan.evaluation.session_version,
        replacement_start: selectedAlternative.start,
        alternative_window_id: selectedAlternative.alternative_id,
        ...(reason.trim() ? { reason: reason.trim() } : {}),
      };
      const res = await confirmPracticeSessionReplan(replan.sessionId, payload);
      setReplan(null);
      setSelectedAlternativeId(null);
      setReason("");
      setSelectedSessionId(res.data.session.session_id);
      setActionMessage(
        "Practice session replanned. The previous plan was preserved in the replanning history."
      );
      sessionsState.reload();
    } catch (err) {
      if (
        err instanceof ApiClientError &&
        err.status === 409 &&
        err.code === "SESSION_VERSION_CONFLICT"
      ) {
        // Never keep a stale evaluation/version in the open panel: clear it,
        // refresh owned sessions, and let the user evaluate fresh data again.
        replanRequestId.current += 1;
        setReplan(null);
        setSelectedAlternativeId(null);
        setReason("");
        setReplanError(null);
        setActionError(
          "This practice session was updated elsewhere, so this confirmation was stale. The session list has been refreshed — select Replan session again to evaluate fresh alternatives with the current version."
        );
        sessionsState.reload();
        return;
      }
      setReplanError(apiErrorMessage(err, "Unable to confirm the replan."));
    } finally {
      setConfirming(false);
    }
  }

  if (groundsState.loading && sessionsState.loading) {
    return (
      <div className="space-y-6" role="status" aria-live="polite">
        <span className="sr-only">Loading practice sessions...</span>
        <h1 className="font-display text-3xl text-ink">Practice sessions</h1>
        <div className="grid gap-4 md:grid-cols-2" aria-hidden="true">
          {Array.from({ length: 2 }).map((_, index) => (
            <div key={index} className="h-32 animate-pulse rounded-lg border border-line bg-panel" />
          ))}
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-3xl text-ink">Practice sessions</h1>
          <p className="mt-1 max-w-3xl text-sm text-muted">
            Plan a cricket practice session, review duration-aware forecast windows, and move a session only
            after you explicitly confirm an alternative.
          </p>
          <p className="mt-1 text-xs text-muted">
            Evaluations use hourly modelled regional forecast data, not measured ground-level readings. Observed
            CPCB readings use the Indian CPCB AQI scale and are kept separate from modelled forecast scores.
            Scores are comparative planning indicators, not medical safety claims.
          </p>
        </div>
        <Badge tone={auth.isConfigured ? (auth.isAuthenticated ? "success" : "warn") : "neutral"}>
          {authState}
        </Badge>
      </div>

      {actionMessage && (
        <p role="status" className="rounded-md border border-accent/30 bg-accent-soft px-3 py-2 text-sm text-accent">
          {actionMessage}
        </p>
      )}

      {groundsState.error && (
        <Card>
          <EmptyState
            headingLevel={2}
            title="Unable to load grounds"
            description={groundsState.error.message}
            icon={<RefreshCw className="h-8 w-8" />}
            action={
              <Button type="button" variant="secondary" onClick={groundsState.reload}>
                Retry grounds
              </Button>
            }
          />
        </Card>
      )}

      <Card className="min-w-0">
        <CardHeader
          title="Plan a practice session"
          description="Choose a ground, planned date, preferred start time (IST), duration, and optional practice type."
        />
        <form className="space-y-4" onSubmit={onSubmitPlan}>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <div>
              <label htmlFor="session-ground" className="mb-1 block text-xs font-medium text-muted">
                Ground
              </label>
              <Select
                id="session-ground"
                value={effectiveGroundId}
                onChange={(event) => setGroundId(event.target.value)}
                className="w-full"
                disabled={grounds.length === 0}
              >
                {grounds.length === 0 && <option value="">No grounds available</option>}
                {grounds.map((ground) => (
                  <option key={ground.ground_id} value={ground.ground_id}>
                    {ground.ground_name} — {ground.city}
                  </option>
                ))}
              </Select>
            </div>
            <div>
              <label htmlFor="session-date" className="mb-1 block text-xs font-medium text-muted">
                Planned date (IST)
              </label>
              <Input
                id="session-date"
                type="date"
                value={planDate}
                onChange={(event) => setPlanDate(event.target.value)}
              />
            </div>
            <div>
              <label htmlFor="session-time" className="mb-1 block text-xs font-medium text-muted">
                Preferred start time (IST)
              </label>
              <Input
                id="session-time"
                type="time"
                step={1800}
                value={startTime}
                onChange={(event) => setStartTime(event.target.value)}
                aria-describedby="session-time-help"
              />
              <p id="session-time-help" className="mt-1 text-xs text-muted">
                Forecast slots align to hourly boundaries; enter :00 or :30 IST.
              </p>
            </div>
            <div>
              <label htmlFor="session-duration" className="mb-1 block text-xs font-medium text-muted">
                Duration
              </label>
              <Select
                id="session-duration"
                value={durationHours}
                onChange={(event) => setDurationHours(Number(event.target.value))}
                className="w-full"
              >
                {[1, 2, 3, 4, 5, 6].map((hours) => (
                  <option key={hours} value={hours}>
                    {hours} {hours === 1 ? "hour" : "hours"}
                  </option>
                ))}
              </Select>
            </div>
            <div>
              <label htmlFor="session-type" className="mb-1 block text-xs font-medium text-muted">
                Practice type (optional)
              </label>
              <Select
                id="session-type"
                value={practiceType}
                onChange={(event) => setPracticeType(event.target.value as PracticeType)}
                className="w-full"
              >
                {PRACTICE_TYPES.map((type) => (
                  <option key={type.value} value={type.value}>
                    {type.label}
                  </option>
                ))}
              </Select>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <Button type="submit" loading={creating} disabled={grounds.length === 0}>
              {creating ? "Planning session..." : "Plan practice session"}
            </Button>
            {selectedGround && (
              <span className="text-xs text-muted">
                Selected: {selectedGround.ground_name} ({selectedGround.ground_id})
              </span>
            )}
          </div>
          {grounds.length === 0 && !groundsState.error && (
            <p className="text-sm text-muted">No grounds are registered yet. Add a ground before planning.</p>
          )}
          {formError && (
            <p role="alert" className="text-sm text-danger">
              {formError}
            </p>
          )}
          <p className="flex items-start gap-2 text-xs text-muted">
            <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            Planned start time must be in the future, align to an hourly forecast slot (:00 or :30 IST), and
            fall within the planning window supported by the backend. The backend is the source of truth for
            date, alignment, duration, and ground validation.
          </p>
        </form>
      </Card>

      <Card className="min-w-0">
        <CardHeader
          title="Recommended windows"
          description={`Duration-aware recommendations for ${durationHours} ${durationHours === 1 ? "hour" : "hours"}${selectedGround ? ` at ${selectedGround.ground_name}` : ""}.`}
          action={
            <Button type="button" variant="secondary" size="sm" onClick={recommendationsState.reload}>
              Refresh
            </Button>
          }
        />
        {recommendationsState.loading && (
          <LoadingState message="Loading recommended windows and forecast freshness..." />
        )}
        {recommendationsState.error && (
          <EmptyState
            title="Unable to load recommended windows"
            description={recommendationsState.error.message}
            icon={<RefreshCw className="h-8 w-8" />}
            action={
              <Button type="button" variant="secondary" onClick={recommendationsState.reload}>
                Retry recommendations
              </Button>
            }
          />
        )}
        {!recommendationsState.loading && !recommendationsState.error && recommendations && (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone={recommendations.available ? "success" : "neutral"}>
                {recommendations.available ? "Usable windows found" : "No suitable window found"}
              </Badge>
              <ConfidenceSummary confidence={recommendations.confidence} />
            </div>
            <p className="text-sm text-ink">{recommendations.explanation}</p>
            <FreshnessNotice
              freshness={recommendations.data_freshness}
              missing={recommendations.missing_data}
              stale={recommendations.stale_data}
              warnings={recommendations.warnings}
            />
            {recommendations.windows.length > 0 ? (
              <ol className="grid gap-3 lg:grid-cols-2">
                {recommendations.windows.map((window) => (
                  <li key={window.window_id} className="rounded-md border border-line bg-panel p-4">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div>
                        <p className="font-medium text-ink">
                          Rank #{window.rank}: {formatIst(window.start)} to {formatIst(window.end)}
                        </p>
                        <p className="text-xs text-muted">
                          {window.hourly_slot_count} hourly forecast slots evaluated
                        </p>
                      </div>
                      <Badge tone={confidenceTone(window.confidence.confidence_level)}>
                        Confidence: {confidenceLabel(window.confidence.confidence_level)}
                      </Badge>
                    </div>
                    <p className="mt-2 text-sm text-ink">Suitability score: {formatScore(window.score)}</p>
                    <p className="mt-1 text-sm text-muted">{window.explanation}</p>
                    {window.warnings.length > 0 && (
                      <ul className="mt-2 list-disc space-y-1 pl-4 text-xs text-warn">
                        {window.warnings.map((warning) => (
                          <li key={warning}>{warning}</li>
                        ))}
                      </ul>
                    )}
                    <div className="mt-3">
                      <Button
                        type="button"
                        variant="secondary"
                        size="sm"
                        aria-label={`Use window ${window.rank} starting ${formatIst(window.start)}`}
                        onClick={() => {
                          const parts = toIstParts(window.start);
                          setPlanDate(parts.date);
                          setStartTime(parts.time);
                          setActionMessage(
                            `Planned start updated to ${parts.date} ${parts.time} IST. Review and submit to create the session.`
                          );
                        }}
                      >
                        Use this window for start time
                      </Button>
                    </div>
                  </li>
                ))}
              </ol>
            ) : (
              <EmptyState
                title="No suitable window available"
                description={
                  recommendations.explanation ||
                  "No usable forecast window matches this duration and ground right now."
                }
                icon={<CalendarClock className="h-8 w-8" />}
              />
            )}
            {recommendations.limitations.length > 0 && (
              <ul className="list-disc space-y-1 pl-4 text-xs text-muted">
                {recommendations.limitations.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
            )}
            {recommendations.notes.length > 0 && (
              <ul className="list-disc space-y-1 pl-4 text-xs text-muted">
                {recommendations.notes.map((note) => (
                  <li key={note}>{note}</li>
                ))}
              </ul>
            )}
          </div>
        )}
      </Card>

      {creationResult && (
        <Card className="min-w-0">
          <CardHeader
            title="Planned session evaluation"
            description={`${creationResult.session.ground_name} — ${planningStatus(creationResult.session.practice_type)}, ${creationResult.session.duration_hours}h. Status: ${creationResult.session.status}.`}
          />
          <WindowEvaluationCard title="Selected practice window" evaluation={creationResult.evaluation} />
          <p className="mt-3 text-xs text-muted">
            Stored session ID: {creationResult.session.session_id}. Recommendations below use the same requested
            duration.
          </p>
        </Card>
      )}

      <Card className="min-w-0">
        <CardHeader
          title="Your practice sessions"
          description="Planned sessions, status, original versus replacement windows, and confirmed replanning history."
          action={
            <Button type="button" variant="secondary" size="sm" onClick={sessionsState.reload}>
              Refresh sessions
            </Button>
          }
        />
        {actionError && (
          <p role="alert" className="mb-3 text-sm text-danger">
            {actionError}
          </p>
        )}
        {sessionsState.loading && <LoadingState message="Loading your practice sessions..." />}
        {sessionsState.error && (
          <EmptyState
            title="Unable to load your practice sessions"
            description={sessionsState.error.message}
            icon={<ShieldCheck className="h-8 w-8" />}
            action={
              <Button type="button" variant="secondary" onClick={sessionsState.reload}>
                Retry sessions
              </Button>
            }
          />
        )}
        {!sessionsState.loading && !sessionsState.error && sessions.length === 0 && (
          <EmptyState
            title="No practice sessions yet"
            description="Plan a session above to store it and see its evaluation and replanning history here."
            icon={<CalendarClock className="h-8 w-8" />}
          />
        )}
        {!sessionsState.loading && !sessionsState.error && sessions.length > 0 && (
          <ul className="space-y-3">
            {sessions.map((session) => {
              const expanded = session.session_id === selectedSessionId;
              return (
                <li key={session.session_id} className="rounded-md border border-line bg-panel p-4">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <p className="font-medium text-ink">
                        {session.ground_name} — {formatIst(session.planned_start)} to {formatIst(session.planned_end)}
                      </p>
                      <p className="text-xs text-muted">
                        Planned date: {session.planned_date} at {session.preferred_start_time} IST ·{" "}
                        {session.duration_hours}h · {planningStatus(session.practice_type)} · version{" "}
                        {session.version} · {session.replan_count} replan
                        {session.replan_count === 1 ? "" : "s"}
                      </p>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge tone={session.status === "replanned" ? "info" : "success"}>
                        {planningStatus(session.status)}
                      </Badge>
                      <Button
                        type="button"
                        variant="secondary"
                        size="sm"
                        onClick={() =>
                          setSelectedSessionId(expanded ? null : session.session_id)
                        }
                      >
                        {expanded ? "Hide details" : "View details"}
                      </Button>
                      <Button
                        type="button"
                        variant="secondary"
                        size="sm"
                        loading={evaluatingId === session.session_id}
                        onClick={() => void onEvaluateReplan(session)}
                      >
                        {evaluatingId === session.session_id ? "Evaluating..." : "Replan session"}
                      </Button>
                    </div>
                  </div>
                  {expanded && <SessionHistory session={session} />}
                </li>
              );
            })}
          </ul>
        )}
      </Card>

      {replan && (
        <div role="region" aria-labelledby="replan-heading">
        <Card className="min-w-0">
          <CardHeader
            titleId="replan-heading"
            title={`Replan session — ${replan.evaluation.ground_name}`}
            description="Your stored session has not been changed. Review the new evaluation, select an alternative, and explicitly confirm to apply it."
            action={
              <Button type="button" variant="ghost" size="sm" onClick={onCancelReplan}>
                Close replan panel
              </Button>
            }
          />
          <div className="space-y-4">
            <p className="flex items-start gap-2 rounded-md border border-info/30 bg-info-soft p-3 text-sm text-info">
              <Info className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              <span>
                {replan.evaluation.explanation} Nothing changes until you press Confirm replan. Cancelling leaves
                the original session untouched.
              </span>
            </p>
            <div className="flex flex-wrap items-center gap-2">
              <ConfidenceSummary confidence={replan.evaluation.confidence} />
            </div>
            <FreshnessNotice
              freshness={replan.evaluation.data_freshness}
              missing={replan.evaluation.missing_data}
              stale={replan.evaluation.stale_data}
              warnings={replan.evaluation.warnings}
            />

            <WindowEvaluationCard
              title="Original plan evaluation with current forecast data"
              evaluation={replan.evaluation.original_evaluation}
            />

            {replan.evaluation.alternatives.length === 0 ? (
              <EmptyState
                title="No alternative window available"
                description={
                  replan.evaluation.no_alternative_reason ??
                  "No suitable alternative window matches this session's ground and duration right now."
                }
                icon={<CalendarClock className="h-8 w-8" />}
              />
            ) : (
              <>
                <div>
                  <h3 className="text-sm font-semibold text-ink">Alternative windows at the same ground</h3>
                  <p className="text-xs text-muted">
                    Alternatives use the same ground and {replan.evaluation.original_evaluation.duration_hours}
                    -hour duration and exclude the original start time. Each is evaluated on the current forecast.
                  </p>
                  <ul className="mt-3 space-y-3">
                    {replan.evaluation.alternatives.map((alternative) => (
                      <AlternativeCard
                        key={alternative.alternative_id}
                        alternative={alternative}
                        selected={selectedAlternativeId === alternative.alternative_id}
                        onSelect={() => setSelectedAlternativeId(alternative.alternative_id)}
                      />
                    ))}
                  </ul>
                </div>

                {selectedAlternative && (
                  <div className="rounded-md border border-accent/40 bg-surface p-4" aria-label="Original versus alternative comparison">
                    <h3 className="text-sm font-semibold text-ink">Original plan vs proposed replacement</h3>
                    <div className="mt-3 grid gap-3 md:grid-cols-2">
                      <div className="rounded-md border border-line bg-panel p-3 text-sm">
                        <p className="text-xs uppercase tracking-wide text-muted">Original plan</p>
                        <p className="mt-1 text-ink">
                          {formatIst(replan.evaluation.original_evaluation.start)} to{" "}
                          {formatIst(replan.evaluation.original_evaluation.end)}
                        </p>
                        <p className="mt-1 text-ink">
                          Score: {formatScore(replan.evaluation.original_evaluation.score)} ·{" "}
                          {planningStatus(replan.evaluation.original_evaluation.status)} · Confidence:{" "}
                          {confidenceLabel(replan.evaluation.original_evaluation.confidence.confidence_level)}
                        </p>
                        <p className="mt-1 text-xs text-muted">
                          {replan.evaluation.original_evaluation.explanation}
                        </p>
                      </div>
                      <div className="rounded-md border border-accent/50 bg-panel p-3 text-sm">
                        <p className="text-xs uppercase tracking-wide text-muted">Proposed replacement</p>
                        <p className="mt-1 text-ink">
                          {formatIst(selectedAlternative.start)} to {formatIst(selectedAlternative.end)}
                        </p>
                        <p className="mt-1 text-ink">
                          Score: {formatScore(selectedAlternative.score)} · Confidence:{" "}
                          {confidenceLabel(selectedAlternative.confidence.confidence_level)}
                        </p>
                        <p className="mt-1 text-xs text-muted">{selectedAlternative.explanation}</p>
                      </div>
                    </div>
                    <p className="mt-3 text-sm text-ink">{selectedAlternative.comparison_summary}</p>
                  </div>
                )}

                <div>
                  <label htmlFor="replan-reason" className="mb-1 block text-xs font-medium text-muted">
                    Reason for replanning (optional)
                  </label>
                  <Textarea
                    id="replan-reason"
                    value={reason}
                    onChange={(event) => setReason(event.target.value)}
                    maxLength={500}
                    rows={2}
                    placeholder="For example: the forecast shifted and the alternative window looks cleaner."
                  />
                </div>

                {replanError && (
                  <p role="alert" className="text-sm text-danger">
                    {replanError}
                  </p>
                )}

                <div className="flex flex-wrap items-center gap-3">
                  <Button
                    type="button"
                    loading={confirming}
                    disabled={!selectedAlternative}
                    onClick={() => void onConfirmReplan()}
                  >
                    {confirming ? "Confirming replan..." : "Confirm replan"}
                  </Button>
                  <Button type="button" variant="secondary" onClick={onCancelReplan} disabled={confirming}>
                    Cancel
                  </Button>
                  {!selectedAlternative && (
                    <span className="text-xs text-muted">Select an alternative to enable confirmation.</span>
                  )}
                </div>
              </>
            )}
          </div>
        </Card>
        </div>
      )}
    </div>
  );
}

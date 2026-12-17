/* oxlint-disable */
import { useState } from "react";
import { Link } from "react-router-dom";
import { RefreshCw, ChevronDown, ChevronUp, Check, Search } from "lucide-react";
import { Card, CardHeader } from "../components/ui/Card";
import { Badge } from "../components/ui/Badge";
import { EmptyState } from "../components/ui/EmptyState";
import { Input } from "../components/ui/Input";
import { Button } from "../components/ui/Button";
import { LoadingState } from "../components/ui/LoadingState";
import { fetchRecommendations, fetchPracticeWindows } from "../api";
import { useAsync } from "../hooks/useAsync";
import { formatNumber, formatDate, confidenceLabel } from "../utils/format";
import type { CityRecommendationItem, PracticeWindowsResult } from "../types";

interface PracticeState {
  loading: boolean;
  error: string | null;
  data: PracticeWindowsResult | null;
}

export function RecommendationsPage() {
  const [city, setCity] = useState("");
  const [submittedCity, setSubmittedCity] = useState("");
  const [validationError, setValidationError] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  const [selectedCompare, setSelectedCompare] = useState<Set<string>>(new Set());
  const [practiceByGround, setPracticeByGround] = useState<Record<string, PracticeState>>({});

  const hasQuery = submittedCity.trim().length > 0;
  const { data, loading, error, reload } = useAsync(async () => {
    const cityToLoad = submittedCity.trim();
    if (!cityToLoad) return null;
    return fetchRecommendations(cityToLoad);
  }, [submittedCity]);
  const result = data?.data ?? null;
  const dataMode = data?.meta.data_mode;

  const availableCount = result?.grounds.filter((g) => g.available).length ?? 0;

  const loadPractice = async (groundId: string, force = false) => {
    if (!force && practiceByGround[groundId]) return;
    setPracticeByGround((prev) => ({ ...prev, [groundId]: { loading: true, error: null, data: null } }));
    try {
      const response = await fetchPracticeWindows(groundId, { hours: 24, windowHours: 3, limit: 5 });
      setPracticeByGround((prev) => ({ ...prev, [groundId]: { loading: false, error: null, data: response.data } }));
    } catch (err) {
      setPracticeByGround((prev) => ({
        ...prev,
        [groundId]: { loading: false, error: err instanceof Error ? err.message : String(err), data: null },
      }));
    }
  };

  const toggleExpanded = (groundId: string) => {
    setExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(groundId)) {
        next.delete(groundId);
      } else {
        next.add(groundId);
        void loadPractice(groundId);
      }
      return next;
    });
  };

  const toggleCompare = (groundId: string) => {
    setSelectedCompare((prev) => {
      const next = new Set(prev);
      if (next.has(groundId)) next.delete(groundId);
      else next.add(groundId);
      return next;
    });
  };

  const handleSubmit = (event: React.FormEvent) => {
    event.preventDefault();
    const trimmed = city.trim();
    if (!trimmed) {
      setValidationError("Enter a city to load recommendations. No default city is assumed.");
      return;
    }
    setValidationError(null);
    if (trimmed !== submittedCity) {
      setExpanded(new Set());
      setSelectedCompare(new Set());
      setPracticeByGround({});
      setSubmittedCity(trimmed);
    } else {
      reload();
    }
  };

  const compareHref =
    selectedCompare.size >= 2
      ? `/compare?grounds=${Array.from(selectedCompare).join(",")}`
      : "/compare";

  if (hasQuery && loading) {
    return (
      <div className="space-y-6" role="status" aria-live="polite">
        <span className="sr-only">Loading recommendations...</span>
        <h1 className="font-display text-3xl text-ink">City recommendations</h1>
        <div className="grid gap-4 md:grid-cols-2" aria-hidden="true">
          {Array.from({ length: 4 }).map((_, i) => (
            <div key={i} className="h-32 animate-pulse rounded-lg border border-line bg-panel" />
          ))}
        </div>
      </div>
    );
  }

  if (hasQuery && error) {
    return (
      <div className="space-y-6">
        <h1 className="font-display text-3xl text-ink">City recommendations</h1>
        <EmptyState
          headingLevel={2}
          title="Unable to load recommendations"
          description={error.message}
          icon={<RefreshCw className="h-8 w-8" aria-hidden="true" />}
          action={
            <Button type="button" variant="secondary" onClick={reload}>
              Retry recommendations
            </Button>
          }
        />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-3xl text-ink">City recommendations</h1>
          <p className="mt-1 text-sm text-muted">
            Ranked grounds and best available practice windows for a city. Rankings are comparative, not medical safety ratings.
          </p>
          {dataMode && <p className="mt-1 text-xs text-muted">Data mode: {dataMode}</p>}
        </div>
        {result && <Badge tone="info">{result.grounds.length} recommendations</Badge>}
      </div>

      <Card className="min-w-0">
        <CardHeader title="City" description="Enter a city to rank registered grounds. No default city is assumed." />
        <form className="flex flex-col gap-3 sm:flex-row sm:items-end" onSubmit={handleSubmit} noValidate>
          <div className="flex-1">
            <label htmlFor="recommendations-city" className="mb-1 block text-xs font-medium uppercase tracking-wide text-muted">
              City
            </label>
            <Input
              id="recommendations-city"
              value={city}
              onChange={(e) => {
                setCity(e.target.value);
                if (validationError) setValidationError(null);
              }}
              placeholder="Enter a city"
              aria-label="City"
              aria-invalid={validationError ? true : undefined}
              aria-describedby={validationError ? "recommendations-city-error" : undefined}
            />
            {validationError && (
              <p id="recommendations-city-error" role="alert" className="mt-1 text-xs text-danger">
                {validationError}
              </p>
            )}
          </div>
          <Button type="submit">Load</Button>
        </form>
      </Card>

      {!hasQuery ? (
        <EmptyState
          headingLevel={2}
          title="Enter a city to see recommendations"
          description="Recommendations are requested only for a city you enter. No default city or environmental value is assumed."
          icon={<Search className="h-8 w-8" aria-hidden="true" />}
        />
      ) : result ? (
        <>
          <Card>
            <CardHeader title="Recommendation overview" description="Summary of the returned recommendations." />
            <dl className="grid gap-3 sm:grid-cols-3 text-sm">
              <div>
                <dt className="text-xs font-medium uppercase tracking-wide text-muted">City</dt>
                <dd className="mt-1 text-ink">{result.city}</dd>
              </div>
              <div>
                <dt className="text-xs font-medium uppercase tracking-wide text-muted">Recommendations</dt>
                <dd className="mt-1 text-ink">{result.grounds.length}</dd>
              </div>
              <div>
                <dt className="text-xs font-medium uppercase tracking-wide text-muted">Ranked grounds</dt>
                <dd className="mt-1 text-ink">{availableCount}</dd>
              </div>
            </dl>
          </Card>

          {result.grounds.length === 0 ? (
            <EmptyState title="No recommendations" description={`No grounds found for ${result.city}.`} />
          ) : (
            <div className="space-y-4">
              {result.grounds.map((rec: CityRecommendationItem, index: number) => {
                const isExpanded = expanded.has(rec.ground_id);
                const isSelected = selectedCompare.has(rec.ground_id);
                const practice = practiceByGround[rec.ground_id];
                return (
                  <Card key={rec.ground_id} className="min-w-0">
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div>
                        <div className="flex items-center gap-2">
                          <Badge tone={index === 0 ? "success" : "neutral"}>Rank {rec.rank ?? index + 1}</Badge>
                          <h2 className="text-lg font-semibold text-ink">{rec.ground_name}</h2>
                        </div>
                        <p className="mt-1 text-sm text-muted">
                          {rec.planning_status.replace(/_/g, " ")} · Score {formatNumber(rec.score)} · Confidence{" "}
                          {confidenceLabel(rec.confidence.confidence_level)} ({formatNumber(rec.confidence.confidence_score)})
                        </p>
                        <div className="mt-2 flex flex-wrap gap-2 text-xs">
                          <Badge tone={rec.available ? "success" : "neutral"}>
                            Forecast: {rec.available ? "available" : "unavailable"}
                          </Badge>
                          <Badge tone={rec.forecast_only ? "warn" : "success"}>
                            Observed CPCB: {rec.forecast_only ? "not used" : "used"}
                          </Badge>
                        </div>
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        <button
                          type="button"
                          onClick={() => toggleCompare(rec.ground_id)}
                          className={`inline-flex h-10 items-center gap-1 rounded-md border px-3 text-sm focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent ${isSelected ? "border-accent bg-accent-soft text-accent" : "border-line bg-panel text-ink"}`}
                          aria-pressed={isSelected}
                          aria-label={`Compare ${rec.ground_name}`}
                        >
                          {isSelected ? <Check className="inline h-4 w-4" aria-hidden="true" /> : null} Compare
                        </button>
                        <button
                          type="button"
                          onClick={() => toggleExpanded(rec.ground_id)}
                          className="inline-flex h-10 items-center gap-1 rounded-md border border-line bg-panel px-3 text-sm text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
                          aria-expanded={isExpanded}
                          aria-controls={`why-${rec.ground_id}`}
                        >
                          {isExpanded ? <ChevronUp className="inline h-4 w-4" aria-hidden="true" /> : <ChevronDown className="inline h-4 w-4" aria-hidden="true" />} Why this ground?
                        </button>
                      </div>
                    </div>

                    {rec.best_window && (
                      <div className="mt-3 rounded-md border border-line bg-surface p-3 text-sm">
                        <p className="font-medium text-ink">Best available practice window</p>
                        <p className="text-muted">
                          {formatDate(rec.best_window.start)} to {formatDate(rec.best_window.end)} · Score{" "}
                          {formatNumber(rec.best_window.score)} · Confidence{" "}
                          {confidenceLabel(rec.best_window.confidence.confidence_level)}
                        </p>
                        <Link to={`/practice-windows?ground=${rec.ground_id}`} className="mt-2 inline-block text-sm font-medium text-accent hover:underline">
                          Open full practice windows
                        </Link>
                      </div>
                    )}

                    {isExpanded && (
                      <div id={`why-${rec.ground_id}`} className="mt-4 space-y-4 border-t border-line pt-4">
                        <div>
                          <h3 className="text-sm font-semibold text-ink">Why this ground?</h3>
                          <p className="mt-1 text-xs text-muted">
                            Summary of verifiable returned fields. Component-level scoring details are not provided by the recommendations endpoint.
                          </p>
                          <ul className="mt-2 list-disc pl-5 text-sm text-muted">
                            <li>
                              {rec.rank != null
                                ? `Ranked ${rec.rank} of ${availableCount} available ground(s) in this city.`
                                : "Ranking was not provided."}
                            </li>
                            <li>
                              {rec.score != null
                                ? `Ground Intelligence Score: ${formatNumber(rec.score)}/100.`
                                : "Ground Intelligence Score is unavailable; no score was invented."}
                            </li>
                            <li>
                              {rec.forecast_only
                                ? "No current observed CPCB AQI was used, so this is a forecast-only result."
                                : "Observed CPCB information was used in the comparative score."}
                            </li>
                            <li>
                              {rec.available
                                ? "Usable forecast information was available for this ground."
                                : "No usable forecast was available, so this ground is not ranked."}
                            </li>
                            <li>
                              Confidence: {confidenceLabel(rec.confidence.confidence_level)} ({formatNumber(rec.confidence.confidence_score)}/100).
                            </li>
                            {rec.best_window && (
                              <li>
                                Best practice window starts {formatDate(rec.best_window.start)} and scores {formatNumber(rec.best_window.score)}/100.
                              </li>
                            )}
                            {rec.limitations.map((limitation) => (
                              <li key={limitation}>{limitation}</li>
                            ))}
                            <li>This is a comparative planning indicator, not a medical safety rating.</li>
                          </ul>
                        </div>

                        <div>
                          <h3 className="text-sm font-semibold text-ink">Practice opportunity</h3>
                          {practice?.loading && <LoadingState message="Loading practice windows..." className="mt-1" />}
                          {practice?.error && (
                            <div className="mt-1 space-y-2" role="alert">
                              <p className="text-sm text-danger">{practice.error}</p>
                              <Button type="button" variant="secondary" size="sm" onClick={() => void loadPractice(rec.ground_id, true)}>
                                Retry practice windows
                              </Button>
                            </div>
                          )}
                          {practice?.data && (
                            <>
                              {practice.data.available && practice.data.best_windows.length > 0 ? (
                                <div className="mt-2 space-y-2">
                                  <p className="text-sm text-muted">
                                    Best window: {formatDate(practice.data.best_windows[0].start)} to {formatDate(practice.data.best_windows[0].end)} · Score{" "}
                                    {formatNumber(practice.data.best_windows[0].score)} · Confidence{" "}
                                    {confidenceLabel(practice.data.best_windows[0].confidence.confidence_level)}
                                  </p>
                                  {practice.data.best_windows.length > 1 && (
                                    <ul className="list-disc pl-5 text-xs text-muted">
                                      {practice.data.best_windows.slice(1).map((window) => (
                                        <li key={window.window_id}>
                                          {formatDate(window.start)} to {formatDate(window.end)} · Score {formatNumber(window.score)} · Confidence{" "}
                                          {confidenceLabel(window.confidence.confidence_level)}
                                          {window.warnings.length > 0 ? ` · ${window.warnings.join("; ")}` : ""}
                                        </li>
                                      ))}
                                    </ul>
                                  )}
                                  {practice.data.confidence.limitations.length > 0 && (
                                    <ul className="list-disc pl-5 text-xs text-muted">
                                      {practice.data.confidence.limitations.map((limitation) => (
                                        <li key={limitation}>{limitation}</li>
                                      ))}
                                    </ul>
                                  )}
                                </div>
                              ) : (
                                <p className="mt-1 text-sm text-muted">No practice windows are available for this ground.</p>
                              )}
                              <Link to={`/practice-windows?ground=${rec.ground_id}`} className="mt-2 inline-block text-sm font-medium text-accent hover:underline">
                                Open full practice windows
                              </Link>
                            </>
                          )}
                        </div>
                      </div>
                    )}
                  </Card>
                );
              })}
            </div>
          )}

          <div className="flex flex-wrap items-center gap-3">
            <Link
              to={compareHref}
              className="inline-flex h-10 items-center rounded-md bg-accent px-4 text-sm font-medium text-white hover:bg-accent/90 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
            >
              {selectedCompare.size >= 2 ? `Compare selected (${selectedCompare.size})` : "Open Compare page"}
            </Link>
            {selectedCompare.size > 0 && (
              <button type="button" onClick={() => setSelectedCompare(new Set())} className="text-sm font-medium text-muted hover:text-ink">
                Clear selection
              </button>
            )}
          </div>

          <Card>
            <CardHeader title="Recommendation transparency" description="How to interpret these results." />
            <ul className="space-y-2 text-sm text-muted">
              <li>The Ground Intelligence Score is a comparative planning-suitability indicator from 0 to 100. It is not a medical safety score.</li>
              <li>Rankings compare only the grounds returned for the selected city. They are not absolute safety certifications.</li>
              <li>Observed CPCB AQI uses the Indian CPCB scale and comes from monitoring stations. Forecast values are modelled Open-Meteo estimates.</li>
              <li>Observed and forecast values are never mixed on one scale. Missing values stay null and are never replaced with zero.</li>
              <li>Confidence comes from backend metadata such as data sources, freshness, coverage, completeness, and source reliability.</li>
              <li>When data is unavailable, no score is invented and the ground is marked unavailable.</li>
              <li>Regional forecast values may not represent conditions at the exact ground.</li>
            </ul>
          </Card>

          {result.notes.length > 0 && (
            <Card>
              <CardHeader title="Backend notes" description="How recommendations are produced." />
              <ul className="space-y-2 text-sm text-muted">
                {result.notes.map((n) => (
                  <li key={n}>{n}</li>
                ))}
              </ul>
            </Card>
          )}
        </>
      ) : null}
    </div>
  );
}

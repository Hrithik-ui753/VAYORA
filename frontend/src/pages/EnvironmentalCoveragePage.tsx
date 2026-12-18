import { useState } from "react";
import { useAsync } from "../hooks/useAsync";
import { LoadingState } from "../components/ui/LoadingState";
import { EmptyState } from "../components/ui/EmptyState";
import { fetchEnvironmentalCoverage, fetchGrounds } from "../api";

export function EnvironmentalCoveragePage() {
  const groundsState = useAsync(() => fetchGrounds(), []);
  const [groundId, setGroundId] = useState("");
  const grounds = groundsState.data?.data?.grounds ?? [];
  const selectedGroundId = groundId || grounds[0]?.ground_id || "";

  const coverageState = useAsync(
    () => (selectedGroundId ? fetchEnvironmentalCoverage(selectedGroundId) : Promise.resolve(null)),
    [selectedGroundId]
  );

  const data = coverageState.data?.data ?? null;

  const retry = () => {
    groundsState.reload();
    coverageState.reload();
  };

  if (groundsState.loading && grounds.length === 0) {
    return <LoadingState message="Loading grounds..." />;
  }
  if (groundsState.error) {
    return (
      <EmptyState
        title="Grounds unavailable"
        description={groundsState.error.message}
        action={
          <button
            type="button"
            onClick={retry}
            className="inline-flex h-10 items-center rounded-md border border-line bg-panel px-4 text-sm font-medium text-ink hover:bg-surface"
          >
            Retry
          </button>
        }
      />
    );
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-display text-3xl text-ink">Environmental coverage</h1>
        <p className="mt-2 text-sm text-muted">
          Forecast, observed and historical coverage are reported separately. Missing data is never shown as zero.
        </p>
      </div>

      <label className="block text-sm font-medium text-ink">
        Ground
        <select
          className="mt-1 w-full rounded-md border border-line bg-panel px-3 py-2 text-sm"
          value={selectedGroundId}
          onChange={(e) => setGroundId(e.target.value)}
          aria-label="Select ground"
        >
          {grounds.map((ground: any) => (
            <option key={ground.ground_id} value={ground.ground_id}>
              {ground.ground_name} ({ground.city})
            </option>
          ))}
        </select>
      </label>

      {coverageState.loading && <LoadingState message="Loading environmental coverage..." />}
      {coverageState.error && (
        <EmptyState
          title="Coverage unavailable"
          description={coverageState.error.message}
          action={
            <button
              type="button"
              onClick={coverageState.reload}
              className="inline-flex h-10 items-center rounded-md border border-line bg-panel px-4 text-sm font-medium text-ink hover:bg-surface"
            >
              Retry
            </button>
          }
        />
      )}

      {!coverageState.loading && !coverageState.error && data && (
        <div className="grid gap-4 md:grid-cols-3">
          <section className="rounded-lg border border-line bg-panel p-4">
            <h2 className="text-sm font-semibold text-ink">Forecast coverage</h2>
            <p className="mt-2 text-2xl font-semibold text-ink">
              {data.forecast_coverage?.coverage_percent ?? "Unavailable"}%
            </p>
            <p className="text-sm text-muted">{data.forecast_coverage?.coverage_classification}</p>
            <p className="mt-2 text-xs text-muted">
              {data.forecast_coverage?.valid_slots} of {data.forecast_coverage?.expected_slots} expected slots
            </p>
          </section>

          <section className="rounded-lg border border-line bg-panel p-4">
            <h2 className="text-sm font-semibold text-ink">Observed coverage</h2>
            <p className="mt-2 text-2xl font-semibold text-ink">
              {data.observed_coverage?.availability_status ?? "Unavailable"}
            </p>
            <p className="text-sm text-muted">
              Source: {data.observed_coverage?.source ?? "not configured"}
            </p>
          </section>

          <section className="rounded-lg border border-line bg-panel p-4">
            <h2 className="text-sm font-semibold text-ink">Trust</h2>
            <p className="mt-2 text-2xl font-semibold text-ink">
              {data.trust?.trust_classification ?? "Unknown"}
            </p>
            <p className="text-sm text-muted">
              Missing data is never represented as zero.
            </p>
          </section>
        </div>
      )}
    </div>
  );
}

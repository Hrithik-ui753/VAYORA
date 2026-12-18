import { useState } from "react";
import { useAsync } from "../hooks/useAsync";
import { LoadingState } from "../components/ui/LoadingState";
import { EmptyState } from "../components/ui/EmptyState";
import { fetchForecastAccuracy, fetchGrounds } from "../api";

export function ForecastAccuracyPage() {
  const groundsState = useAsync(() => fetchGrounds(), []);
  const [groundId, setGroundId] = useState("");
  const grounds = groundsState.data?.data?.grounds ?? [];
  const selectedGroundId = groundId || grounds[0]?.ground_id || "";

  const accuracyState = useAsync(
    () => (selectedGroundId ? fetchForecastAccuracy(selectedGroundId) : Promise.resolve(null)),
    [selectedGroundId]
  );

  const data = accuracyState.data?.data ?? null;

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
            onClick={() => {
              groundsState.reload();
              accuracyState.reload();
            }}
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
        <h1 className="font-display text-3xl text-ink">Forecast accuracy</h1>
        <p className="mt-2 text-sm text-muted">
          Accuracy is calculated only when forecast and observation records can be matched. Insufficient data is shown explicitly.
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

      {accuracyState.loading && <LoadingState message="Loading forecast accuracy..." />}
      {accuracyState.error && (
        <EmptyState
          title="Accuracy unavailable"
          description={accuracyState.error.message}
          action={
            <button
              type="button"
              onClick={accuracyState.reload}
              className="inline-flex h-10 items-center rounded-md border border-line bg-panel px-4 text-sm font-medium text-ink hover:bg-surface"
            >
              Retry
            </button>
          }
        />
      )}

      {!accuracyState.loading && !accuracyState.error && data && (
        <div className="space-y-4">
          <section className="rounded-lg border border-line bg-panel p-4">
            <h2 className="text-sm font-semibold text-ink">Evaluation status</h2>
            <p className="mt-2 text-2xl font-semibold text-ink">{data.evaluation_status}</p>
            <p className="text-sm text-muted">
              Matched samples: {data.matched_sample_count} (minimum {data.required_sample_count})
            </p>
          </section>

          {Object.values(data.variables ?? {}).map((variable: any) => (
            <section key={variable.variable} className="rounded-lg border border-line bg-panel p-4">
              <h2 className="text-sm font-semibold text-ink">{variable.variable}</h2>
              <p className="text-sm text-muted">Status: {variable.status}</p>
              <p className="text-sm text-muted">Matched samples: {variable.matched_sample_count}</p>
              {variable.metrics && (
                <div className="mt-2 text-sm text-ink">
                  <p>MAE: {variable.metrics.mae}</p>
                  <p>RMSE: {variable.metrics.rmse}</p>
                  <p>MBE: {variable.metrics.mbe}</p>
                  <p>MAPE: {variable.metrics.mape_percent ?? "not applicable"}</p>
                </div>
              )}
            </section>
          ))}
        </div>
      )}
    </div>
  );
}

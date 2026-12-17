import { Link } from "react-router-dom";
import { RefreshCw } from "lucide-react";
import { Card, CardHeader } from "../ui/Card";
import { Alert } from "../ui/Alert";
import { Button } from "../ui/Button";
import { LoadingState } from "../ui/LoadingState";
import { ProvenanceBadge } from "../ui/ProvenanceBadge";
import { useHistoricalConditions } from "../../hooks/useHistoricalConditions";
import { buildPracticeContextItems, formatTimestamp } from "./historicalUtils";

export function PracticeContextCard({
  groundId,
  horizonHours,
}: {
  groundId: string;
  horizonHours: number;
}) {
  const { data, loading, error, reload } = useHistoricalConditions(groundId, horizonHours);
  const items = buildPracticeContextItems(data);
  const qualityLevel = data?.data_quality?.confidence?.level ?? "unknown";

  return (
    <Card className="min-w-0">
      <CardHeader
        title="Historical environmental context"
        description="Explanatory indicators from recent conditions. These do not change practice-window score, ranking, weights or confidence."
        action={
          <div className="flex flex-wrap gap-2">
            <ProvenanceBadge kind="experimental" />
            <ProvenanceBadge kind="calculated" />
          </div>
        }
      />
      {loading && <LoadingState message="Loading historical context..." />}
      {!loading && error && (
        <>
          <Alert tone="warn" title={error.title}>
            {error.message} Practice windows and scores are unaffected.
          </Alert>
          <div className="mt-3">
            <Button type="button" variant="secondary" size="sm" onClick={reload}>
              Retry historical context
            </Button>
          </div>
        </>
      )}
      {!loading && !error && data && (
        <>
          <div className="mb-3 flex flex-wrap items-center gap-2 text-xs text-muted">
            <span>Horizon: {horizonHours} hours</span>
            <span>· Generated: {formatTimestamp(data.generated_at)}</span>
            <span>· Confidence: {qualityLevel} (heuristic, not a probability)</span>
            {(data.provenance?.observations?.contains_mock_data ||
              data.provenance?.forecast_snapshots?.contains_mock_data ||
              data.provenance?.current_forecast?.is_mock) && (
              <span className="text-warn">· Includes synthetic mock data</span>
            )}
          </div>
          {items.length > 0 ? (
            <ul className="grid gap-2 sm:grid-cols-2">
              {items.map((item) => (
                <li key={item.id} className="rounded-md border border-line bg-surface p-3 text-xs">
                  <p className="font-medium text-ink">{item.label}</p>
                  <p className="mt-1 text-muted">{item.text}</p>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted">
              Historical context is unavailable for this ground. No environmental values are invented.
            </p>
          )}
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-xs text-muted">
            <span>
              Context only. Historical indicators do not reject a window or prove actual ground conditions.
            </span>
            <Link
              to={`/grounds/${encodeURIComponent(groundId)}#historical-conditions`}
              className="rounded-sm font-medium text-accent hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
            >
              View full historical conditions
            </Link>
          </div>
        </>
      )}
      {!loading && !error && !data && (
        <div className="flex flex-wrap items-center gap-3">
          <p className="text-sm text-muted">Historical context is unavailable for this ground.</p>
          <Button type="button" variant="secondary" size="sm" onClick={reload}>
            <RefreshCw className="h-4 w-4" aria-hidden="true" />
            Retry historical context
          </Button>
        </div>
      )}
    </Card>
  );
}

import { RefreshCw } from "lucide-react";
import { useSearchParams } from "react-router-dom";
import { Card, CardHeader } from "../components/ui/Card";
import { Badge } from "../components/ui/Badge";
import { EmptyState } from "../components/ui/EmptyState";
import { fetchGrounds, fetchCompare } from "../api";
import { useAsync } from "../hooks/useAsync";
import { formatNumber, confidenceTone } from "../utils/format";

export function ComparePage() {
  const [searchParams] = useSearchParams();
  const requested = searchParams.get("grounds")?.split(",").map((value) => value.trim()).filter(Boolean) ?? [];
  const { data, loading, error, reload } = useAsync(async () => {
    const groundsRes = await fetchGrounds();
    const availableIds = new Set(groundsRes.data.grounds.map((g) => g.ground_id));
    const selectedIds = requested.filter((id) => availableIds.has(id));
    const ids = (selectedIds.length >= 2 ? selectedIds : groundsRes.data.grounds.map((g) => g.ground_id)).slice(0, 10);
    if (ids.length < 2) return { grounds: groundsRes.data.grounds, compare: null, meta: groundsRes.meta };
    const compareRes = await fetchCompare(ids);
    return { grounds: groundsRes.data.grounds, compare: compareRes.data, meta: compareRes.meta };
  }, [searchParams]);

  if (loading) {
    return (
      <div className="space-y-6">
        <h1 className="font-display text-3xl text-ink">Compare grounds</h1>
        <p className="text-sm text-muted">Loading comparison...</p>
      </div>
    );
  }

  if (error) {
    return (
      <div className="space-y-6">
        <h1 className="font-display text-3xl text-ink">Compare grounds</h1>
        <EmptyState title="Unable to load comparison" description={error.message} icon={<RefreshCw className="h-8 w-8" />} />
        <button type="button" onClick={reload} className="text-sm font-medium text-accent hover:underline">
          Retry
        </button>
      </div>
    );
  }

  const result = data!.compare;
  const dataMode = data!.meta.data_mode;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-3xl text-ink">Compare grounds</h1>
          <p className="mt-1 text-sm text-muted">Side-by-side decision support across 2 to 10 grounds.</p>
          {dataMode && <p className="mt-1 text-xs text-muted">Data mode: {dataMode}</p>}
        </div>
        {result && <Badge tone="info">{result.grounds.length} grounds</Badge>}
      </div>

      {!result ? (
        <EmptyState
          title="Not enough grounds"
          description="At least two registered grounds are required for comparison."
        />
      ) : (
        <>
          <Card padding="none">
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="border-b border-line bg-surface">
                  <tr>
                    <th className="px-4 py-3 text-left font-medium text-muted">Ground</th>
                    <th className="px-4 py-3 text-right font-medium text-muted">Score</th>
                    <th className="px-4 py-3 text-right font-medium text-muted">Rank</th>
                    <th className="px-4 py-3 text-left font-medium text-muted">Mode</th>
                    <th className="px-4 py-3 text-right font-medium text-muted">Observed AQI</th>
                    <th className="px-4 py-3 text-right font-medium text-muted">Station km</th>
                    <th className="px-4 py-3 text-left font-medium text-muted">Confidence</th>
                  </tr>
                </thead>
                <tbody>
                  {result.grounds.map((s) => (
                    <tr key={s.ground_id} className="border-b border-line last:border-0">
                      <td className="px-4 py-3">
                        <p className="font-medium text-ink">{s.ground_name}</p>
                        <p className="text-xs text-muted">{s.city}</p>
                      </td>
                      <td className="px-4 py-3 text-right">
                        <div className="flex items-center justify-end gap-2">
                          <div className="h-1.5 w-16 rounded-full bg-surface">
                            <div
                              className="h-1.5 rounded-full bg-accent"
                              style={{ width: `${((s.score ?? 0) / 100) * 100}%` }}
                            />
                          </div>
                          <span className="tabular font-semibold text-ink">{formatNumber(s.score)}</span>
                        </div>
                      </td>
                      <td className="px-4 py-3 text-right tabular text-muted">{s.rank ?? "—"}</td>
                      <td className="px-4 py-3 text-muted">
                        {s.forecast_only ? "Forecast only" : "Observed + forecast"}
                      </td>
                      <td className="px-4 py-3 text-right tabular text-muted">
                        {s.observed_aqi !== null ? formatNumber(s.observed_aqi, 0) : "—"}
                      </td>
                      <td className="px-4 py-3 text-right tabular text-muted">
                        {s.station_distance_km !== null ? formatNumber(s.station_distance_km) : "—"}
                      </td>
                      <td className="px-4 py-3">
                        <Badge tone={confidenceTone(s.confidence.confidence_level)}>
                          {s.confidence.confidence_level}
                        </Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>

          {result.notes.length > 0 && (
            <Card>
              <CardHeader title="Notes" description="Comparison details." />
              <ul className="space-y-2 text-sm text-muted">
                {result.notes.map((n) => (
                  <li key={n}>{n}</li>
                ))}
              </ul>
            </Card>
          )}

          <Card>
            <CardHeader title="How to read this table" description="Decision support, not safety certification." />
            <ul className="space-y-2 text-sm text-muted">
              <li>Scores compare grounds within the selected set. They are not medical safety ratings.</li>
              <li>Forecast-only grounds use re-normalised weights and are marked accordingly.</li>
              <li>Observed CPCB AQI uses the Indian CPCB scale (0-500) and is never mixed with forecast concentrations.</li>
            </ul>
          </Card>
        </>
      )}
    </div>
  );
}
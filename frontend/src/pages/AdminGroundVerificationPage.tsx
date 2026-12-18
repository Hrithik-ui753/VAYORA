import { useEffect, useState } from "react";
import { fetchAdminDiscoveredFacilities, verifyDiscoveredFacility, rejectDiscoveredFacility, requestDiscoveredFacilityInfo, registerDiscoveredFacility } from "../api";

export function AdminGroundVerificationPage() {
  const [items, setItems] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  async function load() {
    setError(null);
    try {
      const res = await fetchAdminDiscoveredFacilities();
      setItems(res.data.facilities ?? []);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load();
  }, []);

  async function act(id: string, fn: () => Promise<any>) {
    if (busy) return;
    setBusy(id);
    try {
      await fn();
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Action failed");
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="space-y-6">
      <h1 className="font-display text-3xl text-ink">Ground verification</h1>
      {loading && <p>Loading...</p>}
      {error && <p className="text-red-600">{error} <button onClick={() => { setLoading(true); void load(); }}>Retry</button></p>}
      {!loading && items.length === 0 && <p>No discovered facilities.</p>}
      <div className="space-y-4">
        {items.map((f) => (
          <div key={f.discovery_id} className="rounded border p-4">
            <div className="font-medium">{f.name ?? "Unnamed facility"}</div>
            <div className="text-sm text-muted">{f.classification} · {f.verification_status}</div>
            <div className="text-sm">OSM: {f.osm_type}/{f.osm_id}</div>
            <div className="text-sm">Coords: {f.latitude}, {f.longitude}</div>
            {f.possible_duplicates?.length ? (
              <div className="text-sm text-amber-600">Possible duplicates: {f.possible_duplicates.join(", ")}</div>
            ) : null}
            <div className="mt-2 flex gap-2">
              <button disabled={busy === f.discovery_id} onClick={() => act(f.discovery_id, () => verifyDiscoveredFacility(f.discovery_id, "Verified"))}>Verify</button>
              <button disabled={busy === f.discovery_id} onClick={() => act(f.discovery_id, () => rejectDiscoveredFacility(f.discovery_id, "Rejected"))}>Reject</button>
              <button disabled={busy === f.discovery_id} onClick={() => act(f.discovery_id, () => requestDiscoveredFacilityInfo(f.discovery_id, "More info"))}>Request info</button>
              {f.verification_status === "verified" && (
                <button
                  disabled={busy === f.discovery_id}
                  onClick={() => {
                    if (!confirm("Register this facility?")) return;
                    act(f.discovery_id, () =>
                      registerDiscoveredFacility(f.discovery_id, {
                        ground_name: f.name ?? "Discovered ground",
                        city: "Unknown",
                        latitude: f.latitude,
                        longitude: f.longitude,
                        address: "Discovered via OpenStreetMap",
                      })
                    );
                  }}
                >
                  Register
                </button>
              )}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
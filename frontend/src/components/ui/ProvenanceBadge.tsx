import { Badge } from "./Badge";

export type ProvenanceKind =
  | "observed"
  | "modelled"
  | "calculated"
  | "experimental"
  | "unavailable"
  | "insufficient";

const LABELS: Record<ProvenanceKind, string> = {
  observed: "Observed data",
  modelled: "Modelled forecast",
  calculated: "Calculated indicator",
  experimental: "Experimental estimate",
  unavailable: "Unavailable",
  insufficient: "Insufficient historical coverage",
};

const TONES: Record<ProvenanceKind, "neutral" | "success" | "warn" | "danger" | "info"> = {
  observed: "success",
  modelled: "info",
  calculated: "neutral",
  experimental: "warn",
  unavailable: "neutral",
  insufficient: "warn",
};

export function ProvenanceBadge({
  kind,
  className = "",
}: {
  kind: ProvenanceKind;
  className?: string;
}) {
  return (
    <Badge tone={TONES[kind]} className={className}>
      {LABELS[kind]}
    </Badge>
  );
}

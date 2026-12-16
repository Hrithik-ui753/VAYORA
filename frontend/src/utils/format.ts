export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function formatNumber(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return value.toFixed(digits);
}

export function confidenceLabel(level: string): string {
  return level.replace("_", " ");
}

export function planningStatus(status: string): string {
  return status.replace(/_/g, " ");
}

export function confidenceTone(level: string): "success" | "info" | "warn" | "danger" | "neutral" {
  switch (level) {
    case "high":
      return "success";
    case "medium":
      return "info";
    case "low":
      return "warn";
    case "very_low":
      return "danger";
    default:
      return "neutral";
  }
}
// India has no daylight saving time; planning and display times use fixed IST (UTC+05:30).
const IST_OFFSET_MS = 5.5 * 60 * 60 * 1000;
const DAY_MS = 24 * 60 * 60 * 1000;

const MONTHS = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
];

function pad2(value: number): string {
  return String(value).padStart(2, "0");
}

function shiftedIstDate(iso: string): Date | null {
  const ms = new Date(iso).getTime();
  if (Number.isNaN(ms)) return null;
  return new Date(ms + IST_OFFSET_MS);
}

export function toIstParts(iso: string): { date: string; time: string } {
  const shifted = shiftedIstDate(iso);
  if (!shifted) return { date: "", time: "" };
  const year = shifted.getUTCFullYear();
  const month = pad2(shifted.getUTCMonth() + 1);
  const day = pad2(shifted.getUTCDate());
  const hour = pad2(shifted.getUTCHours());
  const minute = pad2(shifted.getUTCMinutes());
  return { date: `${year}-${month}-${day}`, time: `${hour}:${minute}` };
}

export function formatIst(iso: string | null | undefined): string {
  if (!iso) return "—";
  const shifted = shiftedIstDate(iso);
  if (!shifted) return iso;
  const day = pad2(shifted.getUTCDate());
  const month = MONTHS[shifted.getUTCMonth()];
  const year = shifted.getUTCFullYear();
  const hour = pad2(shifted.getUTCHours());
  const minute = pad2(shifted.getUTCMinutes());
  return `${day} ${month} ${year}, ${hour}:${minute} IST`;
}

// All displayed API timestamps are labelled and formatted in IST.
export function formatDate(iso: string | null | undefined): string {
  return formatIst(iso);
}

export function formatWindow(start: string, end: string): string {
  const startParts = toIstParts(start);
  const endParts = toIstParts(end);
  if (!startParts.date || !endParts.date) return `${start} to ${end}`;
  if (startParts.date === endParts.date) {
    return `${formatIst(start)} to ${endParts.time} IST (same day)`;
  }
  return `${formatIst(start)} to ${formatIst(end)}`;
}

// "Tomorrow" is derived from the current instant in IST, not the browser timezone.
export function defaultPlanDate(nowMs: number = Date.now()): string {
  return toIstParts(new Date(nowMs + DAY_MS).toISOString()).date;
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

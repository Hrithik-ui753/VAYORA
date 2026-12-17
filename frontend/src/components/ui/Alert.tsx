import { type ReactNode } from "react";
import { AlertTriangle, CheckCircle2, Info, XCircle } from "lucide-react";

export type AlertTone = "info" | "success" | "warn" | "danger";

const toneClasses: Record<AlertTone, string> = {
  info: "border-info/30 bg-info-soft text-info",
  success: "border-accent/30 bg-accent-soft text-accent",
  warn: "border-warn/30 bg-warn-soft text-warn",
  danger: "border-danger/30 bg-danger-soft text-danger",
};

const toneIcons = {
  info: Info,
  success: CheckCircle2,
  warn: AlertTriangle,
  danger: XCircle,
} as const;

export function Alert({
  tone = "info",
  title,
  children,
  role,
  className = "",
}: {
  tone?: AlertTone;
  title?: string;
  children?: ReactNode;
  role?: "status" | "alert" | "note";
  className?: string;
}) {
  const Icon = toneIcons[tone];
  return (
    <div
      role={role ?? (tone === "danger" || tone === "warn" ? "alert" : "status")}
      className={`flex items-start gap-2 rounded-md border px-3 py-2 text-sm ${toneClasses[tone]} ${className}`}
    >
      <Icon className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
      <div className="min-w-0">
        {title && <p className="font-medium">{title}</p>}
        {children && <div className={title ? "mt-0.5" : undefined}>{children}</div>}
      </div>
    </div>
  );
}

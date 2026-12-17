import { type ReactNode } from "react";
import { Inbox } from "lucide-react";

export function EmptyState({
  title,
  description,
  action,
  icon,
  headingLevel = 3,
  className = "",
}: {
  title: string;
  description: string;
  action?: ReactNode;
  icon?: ReactNode;
  headingLevel?: 2 | 3;
  className?: string;
}) {
  const Heading = headingLevel === 2 ? "h2" : "h3";
  return (
    <div
      className={`flex flex-col items-center justify-center rounded-lg border border-dashed border-line bg-surface px-6 py-12 text-center ${className}`}
    >
      <div className="mb-3 text-muted">{icon ?? <Inbox className="h-8 w-8" aria-hidden="true" />}</div>
      <Heading className="text-base font-semibold text-ink">{title}</Heading>
      <p className="mt-1 max-w-md text-sm text-muted">{description}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

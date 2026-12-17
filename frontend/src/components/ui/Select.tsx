import { forwardRef, type SelectHTMLAttributes } from "react";

const base =
  "h-10 rounded-md border border-line bg-panel px-3 text-sm text-ink transition-colors focus:border-accent focus:ring-2 focus:ring-accent/30 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:cursor-not-allowed disabled:opacity-50";

export const Select = forwardRef<HTMLSelectElement, SelectHTMLAttributes<HTMLSelectElement>>(
  ({ className = "", ...props }, ref) => (
    <select ref={ref} className={`${base} ${className}`} {...props} />
  )
);
Select.displayName = "Select";

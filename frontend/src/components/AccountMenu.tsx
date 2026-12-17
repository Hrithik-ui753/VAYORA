import { useEffect, useId, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { ChevronDown, LogIn, LogOut, UserRound } from "lucide-react";
import { useAuth } from "../auth";

interface AccountMenuProps {
  collapsed?: boolean;
  compact?: boolean;
  placement?: "up" | "down";
  onSignOut: () => void;
  onNavigate?: () => void;
}

const focusRing =
  "focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent";

export function AccountMenu({
  collapsed = false,
  compact = false,
  placement = "up",
  onSignOut,
  onNavigate,
}: AccountMenuProps) {
  const auth = useAuth();
  const [open, setOpen] = useState(false);
  const menuId = useId();
  const wrapperRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: MouseEvent) => {
      if (!wrapperRef.current?.contains(event.target as Node)) setOpen(false);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
        triggerRef.current?.focus();
      }
    };
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    panelRef.current?.focus();
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  const isLocalMode = !auth.isRequired;
  const displayName = auth.isAuthenticated
    ? auth.userEmail ?? "Signed in"
    : isLocalMode
      ? "Local mode"
      : "Sign in required";
  const initial = auth.isAuthenticated ? auth.userEmail?.trim().charAt(0).toUpperCase() || null : null;
  const triggerLabel = auth.isAuthenticated
    ? `Account menu — ${auth.userEmail ?? "signed in"}`
    : isLocalMode
      ? "Account menu — Local mode"
      : "Account menu — Sign in required";

  const triggerClasses = compact
    ? `inline-flex h-10 w-10 items-center justify-center rounded-md border border-line bg-panel text-ink ${focusRing}`
    : `flex w-full items-center gap-2 rounded-md px-2 py-2 text-left transition-colors hover:bg-surface ${focusRing}`;

  return (
    <div ref={wrapperRef} className="relative">
      <button
        ref={triggerRef}
        type="button"
        className={triggerClasses}
        onClick={() => setOpen((value) => !value)}
        aria-label={triggerLabel}
        aria-expanded={open}
        aria-controls={menuId}
        title={collapsed || compact ? displayName : undefined}
      >
        <span
          className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-line bg-surface text-xs font-semibold text-ink"
          aria-hidden="true"
        >
          {initial ?? <UserRound className="h-4 w-4" />}
        </span>
        {!collapsed && !compact && (
          <>
            <span className="min-w-0 flex-1">
              <span className="block text-[11px] font-medium uppercase tracking-wide text-muted">
                {isLocalMode && !auth.isAuthenticated ? "Development" : auth.isAuthenticated ? "Account" : "Session"}
              </span>
              <span className="block truncate text-sm font-medium text-ink">{displayName}</span>
            </span>
            <ChevronDown
              className={`h-4 w-4 shrink-0 text-muted transition-transform ${open ? "rotate-180" : ""}`}
              aria-hidden="true"
            />
          </>
        )}
      </button>

      {open && (
        <div
          ref={panelRef}
          id={menuId}
          role="group"
          aria-label="Account menu"
          tabIndex={-1}
          className={`absolute z-50 w-64 max-w-[80vw] rounded-lg border border-line bg-panel p-2 text-left shadow-md focus:outline-none ${
            placement === "up" ? "bottom-full left-0 mb-2" : "right-0 top-full mt-2"
          }`}
        >
          {auth.isAuthenticated ? (
            <>
              <div className="px-2 py-1.5">
                <p className="text-[11px] font-medium uppercase tracking-wide text-muted">Signed in</p>
                <p className="mt-0.5 break-anywhere text-sm font-medium text-ink">
                  {auth.userEmail ?? "Signed in"}
                </p>
                <p className="mt-1 text-xs text-muted">Cognito session · tokens kept in memory only</p>
              </div>
              <div className="my-1 border-t border-line" />
              <button
                type="button"
                onClick={() => {
                  setOpen(false);
                  onSignOut();
                }}
                className={`flex w-full items-center gap-2 rounded-md px-2 py-2 text-sm font-medium text-danger transition-colors hover:bg-danger-soft ${focusRing}`}
              >
                <LogOut className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span>Sign out</span>
              </button>
            </>
          ) : (
            <>
              <div className="px-2 py-1.5">
                <p className="text-[11px] font-medium uppercase tracking-wide text-muted">
                  {isLocalMode ? "Local development" : "Authentication required"}
                </p>
                <p className="mt-0.5 text-sm font-medium text-ink">
                  {isLocalMode ? "Local mode" : auth.isConfigured ? "Not signed in" : "Cognito not configured"}
                </p>
                <p className="mt-1 text-xs text-muted">
                  {isLocalMode
                    ? "Authentication is disabled in this development environment. No account is signed in."
                    : auth.isConfigured
                      ? "Sign in to access protected VAYORA pages."
                      : "Sign-in is required in this environment, but Cognito settings are missing."}
                </p>
              </div>
              <div className="my-1 border-t border-line" />
              <Link
                to="/login"
                onClick={() => {
                  setOpen(false);
                  onNavigate?.();
                }}
                className={`flex w-full items-center gap-2 rounded-md px-2 py-2 text-sm font-medium text-ink transition-colors hover:bg-surface ${focusRing}`}
              >
                <LogIn className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span>{isLocalMode ? "View sign-in setup" : "Sign in"}</span>
              </Link>
            </>
          )}
        </div>
      )}
    </div>
  );
}

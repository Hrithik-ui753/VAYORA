import { useEffect, useRef, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  Activity,
  BarChart3,
  Bell,
  Building2,
  CalendarClock,
  ChevronLeft,
  ChevronRight,
  Cloud,
  Gauge,
  Home,
  LogIn,
  Menu,
  X,
} from "lucide-react";
import { useAuth } from "../auth";
import { AccountMenu } from "../components/AccountMenu";

const navItems = [
  { to: "/dashboard", label: "Dashboard", icon: Home },
  { to: "/grounds", label: "Grounds", icon: Building2 },
  { to: "/compare", label: "Compare", icon: BarChart3 },
  { to: "/air-quality", label: "Air quality", icon: Cloud },
  { to: "/environmental-coverage", label: "Coverage", icon: Cloud },
  { to: "/forecast-accuracy", label: "Forecast accuracy", icon: BarChart3 },
  { to: "/practice-windows", label: "Practice windows", icon: Activity },
  { to: "/recommendations", label: "Recommendations", icon: Gauge },
  { to: "/practice-sessions", label: "Practice sessions", icon: CalendarClock },
  { to: "/notifications", label: "Notifications", icon: Bell },
];

const SIDEBAR_KEY = "vayora.sidebar.collapsed";

function BrandMark({ size = "md" }: { size?: "sm" | "md" }) {
  const box = size === "sm" ? "h-8 w-8" : "h-9 w-9";
  const icon = size === "sm" ? "h-4 w-4" : "h-5 w-5";
  return (
    <span className={`inline-flex ${box} shrink-0 items-center justify-center rounded-lg bg-ink text-white`}>
      <svg viewBox="0 0 24 24" className={icon} aria-hidden="true">
        <path d="M4 18 L12 6 L20 18" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
        <circle cx="12" cy="15" r="2.2" fill="#1f7a4d" />
      </svg>
    </span>
  );
}

export function AppShell() {
  const location = useLocation();
  const navigate = useNavigate();
  const auth = useAuth();
  const isLanding = location.pathname === "/";
  const [mobileOpen, setMobileOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(() => {
    try {
      return localStorage.getItem(SIDEBAR_KEY) === "1";
    } catch {
      return false;
    }
  });
  const mobileTriggerRef = useRef<HTMLButtonElement>(null);
  const mobileCloseRef = useRef<HTMLButtonElement>(null);
  const restoreMobileFocusRef = useRef(true);

  useEffect(() => {
    try {
      localStorage.setItem(SIDEBAR_KEY, collapsed ? "1" : "0");
    } catch {
      // ignore storage errors
    }
  }, [collapsed]);

  useEffect(() => {
    if (!mobileOpen) return;
    const previousOverflow = document.body.style.overflow;
    const trigger = mobileTriggerRef.current;
    document.body.style.overflow = "hidden";
    mobileCloseRef.current?.focus();

    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        restoreMobileFocusRef.current = true;
        setMobileOpen(false);
        return;
      }
      if (event.key !== "Tab") return;
      const drawer = document.getElementById("mobile-navigation");
      if (!drawer) return;
      const focusable = Array.from(
        drawer.querySelectorAll<HTMLElement>(
          'a[href], button:not([disabled]), input, select, textarea, [tabindex]:not([tabindex="-1"])'
        )
      ).filter((element) => !element.hasAttribute("aria-hidden"));
      if (focusable.length === 0) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };

    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = previousOverflow;
      if (restoreMobileFocusRef.current) {
        trigger?.focus();
      }
      restoreMobileFocusRef.current = true;
    };
  }, [mobileOpen]);

  const openMobile = () => {
    restoreMobileFocusRef.current = true;
    setMobileOpen(true);
  };

  const closeMobile = (restoreFocus = true) => {
    restoreMobileFocusRef.current = restoreFocus;
    setMobileOpen(false);
    if (!restoreFocus) {
      document.getElementById("main-content")?.focus();
    }
  };

  const handleSignOut = () => {
    closeMobile(false);
    auth.signOut();
    navigate("/login", { replace: true });
  };

  const sidebarWidth = collapsed ? "w-16" : "w-64";
  const contentMargin = isLanding ? "" : collapsed ? "md:ml-16" : "md:ml-64";
  const authStatusText = auth.isAuthenticated
    ? auth.userEmail ?? "Signed in"
    : auth.isConfigured
      ? "Sign in required"
      : "Local mode";

  return (
    <div className="min-h-screen bg-surface text-ink">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-[60] focus:rounded-md focus:border focus:border-accent focus:bg-panel focus:px-4 focus:py-2 focus:text-sm focus:font-medium focus:text-ink focus:shadow-md"
      >
        Skip to main content
      </a>

      {/* Desktop sidebar */}
      {!isLanding && (
        <aside
          className={`fixed inset-y-0 left-0 z-40 hidden flex-col border-r border-line bg-panel ${sidebarWidth} md:flex`}
          aria-label="Primary navigation"
        >
          <div className="flex h-16 items-center gap-2.5 border-b border-line px-4">
            <BrandMark />
            {!collapsed && (
              <div className="min-w-0">
                <p className="font-display text-lg leading-none text-ink">VAYORA</p>
                <p className="mt-0.5 text-xs text-muted">Clear Air Window</p>
              </div>
            )}
          </div>

          <nav className="flex-1 space-y-1 overflow-y-auto px-2 py-4">
            {navItems.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                aria-label={collapsed ? item.label : undefined}
                className={({ isActive }) =>
                  `group flex items-center gap-3 rounded-md px-3 py-2.5 text-sm font-medium transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent ${
                    isActive
                      ? "border-l-4 border-accent bg-ink text-white"
                      : "border-l-4 border-transparent text-muted hover:bg-surface hover:text-ink"
                  }`
                }
                title={collapsed ? item.label : undefined}
              >
                <item.icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                {!collapsed && <span className="truncate">{item.label}</span>}
              </NavLink>
            ))}
          </nav>

          <div className="space-y-2 border-t border-line p-2">
            {auth.isAuthenticated || !auth.isRequired ? (
              <AccountMenu collapsed={collapsed} onSignOut={handleSignOut} />
            ) : (
              <>
                {!collapsed && <p className="truncate px-3 text-xs text-muted">{authStatusText}</p>}
                <NavLink
                  to="/login"
                  aria-label="Sign in"
                  title={collapsed ? "Sign in" : undefined}
                  className="flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium text-muted transition-colors hover:bg-surface hover:text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
                >
                  <LogIn className="h-4 w-4 shrink-0" aria-hidden="true" />
                  {!collapsed && <span>Sign in</span>}
                </NavLink>
              </>
            )}
            <button
              type="button"
              onClick={() => setCollapsed((v) => !v)}
              className="flex w-full items-center gap-3 rounded-md px-3 py-2 text-sm font-medium text-muted transition-colors hover:bg-surface hover:text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
              aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            >
              {collapsed ? <ChevronRight className="h-4 w-4" aria-hidden="true" /> : <ChevronLeft className="h-4 w-4" aria-hidden="true" />}
              {!collapsed && <span>Collapse</span>}
            </button>
          </div>
        </aside>
      )}

      {/* Mobile top bar + drawer */}
      {!isLanding && (
        <div className="md:hidden">
          <header className="sticky top-0 z-30 flex h-14 items-center justify-between gap-3 border-b border-line bg-panel/95 px-4 backdrop-blur">
            <button
              ref={mobileTriggerRef}
              type="button"
              className="inline-flex h-10 w-10 items-center justify-center rounded-md border border-line bg-panel text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
              onClick={openMobile}
              aria-label="Open navigation"
              aria-expanded={mobileOpen}
              aria-controls="mobile-navigation"
            >
              <Menu className="h-4 w-4" aria-hidden="true" />
            </button>
            <NavLink to="/" className="flex items-center gap-2" onClick={() => closeMobile(false)}>
              <BrandMark size="sm" />
              <span className="font-display text-base text-ink">VAYORA</span>
            </NavLink>
            {auth.isAuthenticated || !auth.isRequired ? (
              <AccountMenu
                compact
                placement="down"
                onSignOut={handleSignOut}
                onNavigate={() => closeMobile(false)}
              />
            ) : (
              <NavLink
                to="/login"
                className="inline-flex h-10 w-10 items-center justify-center rounded-md border border-line bg-panel text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
                aria-label="Sign in"
                onClick={() => closeMobile(false)}
              >
                <LogIn className="h-4 w-4" aria-hidden="true" />
              </NavLink>
            )}
          </header>

          {mobileOpen && (
            <div className="fixed inset-0 z-50">
              <button
                type="button"
                className="absolute inset-0 bg-ink/40"
                aria-label="Close navigation overlay"
                onClick={() => closeMobile(true)}
              />
              <aside
                id="mobile-navigation"
                role="dialog"
                aria-modal="true"
                aria-label="Navigation menu"
                className="absolute inset-y-0 left-0 flex w-72 max-w-[85vw] flex-col border-r border-line bg-panel shadow-md"
              >
                <div className="flex h-14 items-center justify-between border-b border-line px-4">
                  <div className="flex items-center gap-2.5">
                    <BrandMark size="sm" />
                    <div>
                      <p className="font-display text-base leading-none text-ink">VAYORA</p>
                      <p className="mt-0.5 text-xs text-muted">Clear Air Window</p>
                    </div>
                  </div>
                  <button
                    ref={mobileCloseRef}
                    type="button"
                    className="inline-flex h-10 w-10 items-center justify-center rounded-md border border-line bg-panel text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
                    onClick={() => closeMobile(true)}
                    aria-label="Close navigation"
                  >
                    <X className="h-4 w-4" aria-hidden="true" />
                  </button>
                </div>
                <nav className="flex-1 space-y-1 overflow-y-auto px-2 py-4" aria-label="Mobile navigation links">
                  {navItems.map((item) => (
                    <NavLink
                      key={item.to}
                      to={item.to}
                      onClick={() => closeMobile(false)}
                      className={({ isActive }) =>
                        `flex items-center gap-3 rounded-md px-3 py-2.5 text-sm font-medium transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent ${
                          isActive
                            ? "border-l-4 border-accent bg-ink text-white"
                            : "border-l-4 border-transparent text-muted hover:bg-surface hover:text-ink"
                        }`
                      }
                    >
                      <item.icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                      <span>{item.label}</span>
                    </NavLink>
                  ))}
                </nav>
                <div className="border-t border-line p-2">
                  {auth.isAuthenticated || !auth.isRequired ? (
                    <AccountMenu onSignOut={handleSignOut} onNavigate={() => closeMobile(false)} />
                  ) : (
                    <NavLink
                      to="/login"
                      onClick={() => closeMobile(false)}
                      className="flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium text-muted transition-colors hover:bg-surface hover:text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
                    >
                      <LogIn className="h-4 w-4 shrink-0" aria-hidden="true" />
                      <span>Sign in</span>
                    </NavLink>
                  )}
                </div>
              </aside>
            </div>
          )}
        </div>
      )}

      <div className={`${contentMargin} min-h-screen transition-all duration-200`}>
        <main
          id="main-content"
          tabIndex={-1}
          className={isLanding ? "" : "mx-auto max-w-7xl px-4 py-8 sm:px-6"}
        >
          <Outlet />
        </main>
        <footer className="border-t border-line bg-panel">
          <div className="mx-auto max-w-7xl px-4 py-5 text-xs text-muted sm:px-6">
            VAYORA Clear Air Window. Forecasts are modelled regional outputs. Observed values use the Indian CPCB AQI scale.
            Scores are comparative planning indicators, not medical safety ratings.
          </div>
        </footer>
      </div>
    </div>
  );
}

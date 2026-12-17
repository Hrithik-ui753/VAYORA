import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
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

const navItems = [
  { to: "/dashboard", label: "Dashboard", icon: Home },
  { to: "/grounds", label: "Grounds", icon: Building2 },
  { to: "/compare", label: "Compare", icon: BarChart3 },
  { to: "/air-quality", label: "Air quality", icon: Cloud },
  { to: "/practice-windows", label: "Practice windows", icon: Activity },
  { to: "/recommendations", label: "Recommendations", icon: Gauge },
  { to: "/practice-sessions", label: "Practice sessions", icon: CalendarClock },
  { to: "/notifications", label: "Notifications", icon: Bell },
];

const SIDEBAR_KEY = "vayora.sidebar.collapsed";

export function AppShell() {
  const location = useLocation();
  const isLanding = location.pathname === "/";
  const [mobileOpen, setMobileOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(() => {
    try {
      return localStorage.getItem(SIDEBAR_KEY) === "1";
    } catch {
      return false;
    }
  });

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setMobileOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => {
    try {
      localStorage.setItem(SIDEBAR_KEY, collapsed ? "1" : "0");
    } catch {
      // ignore storage errors
    }
  }, [collapsed]);

  const sidebarWidth = collapsed ? "w-16" : "w-64";
  const contentMargin = isLanding ? "" : collapsed ? "md:ml-16" : "md:ml-64";

  return (
    <div className="min-h-screen bg-surface text-ink">
      {/* Desktop sidebar */}
      {!isLanding && (
      <aside
        className={`fixed inset-y-0 left-0 z-40 hidden flex-col border-r border-line bg-panel ${sidebarWidth} md:flex`}
        aria-label="Primary navigation"
      >
        <div className="flex h-16 items-center gap-2.5 border-b border-line px-4">
          <span className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-ink text-white">
            <svg viewBox="0 0 24 24" className="h-5 w-5" aria-hidden="true">
              <path d="M4 18 L12 6 L20 18" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
              <circle cx="12" cy="15" r="2.2" fill="#1f7a4d" />
            </svg>
          </span>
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
          <button
            type="button"
            onClick={() => setCollapsed((v) => !v)}
            className="flex w-full items-center gap-3 rounded-md px-3 py-2 text-sm font-medium text-muted transition-colors hover:bg-surface hover:text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          >
            {collapsed ? <ChevronRight className="h-4 w-4" aria-hidden="true" /> : <ChevronLeft className="h-4 w-4" aria-hidden="true" />}
            {!collapsed && <span>Collapse</span>}
          </button>
          <NavLink
            to="/login"
            className="flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium text-muted transition-colors hover:bg-surface hover:text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
          >
            <LogIn className="h-4 w-4 shrink-0" aria-hidden="true" />
            {!collapsed && <span>Sign in</span>}
          </NavLink>
        </div>
      </aside>
      )}

      {/* Mobile top bar + drawer */}
      {!isLanding && (
      <div className="md:hidden">
        <header className="sticky top-0 z-30 flex h-14 items-center justify-between gap-3 border-b border-line bg-panel/95 px-4 backdrop-blur">
          <button
            type="button"
            className="inline-flex h-9 w-9 items-center justify-center rounded-md border border-line bg-panel text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
            onClick={() => setMobileOpen(true)}
            aria-label="Open navigation"
            aria-expanded={mobileOpen}
          >
            <Menu className="h-4 w-4" aria-hidden="true" />
          </button>
          <NavLink to="/" className="flex items-center gap-2" onClick={() => setMobileOpen(false)}>
            <span className="inline-flex h-8 w-8 items-center justify-center rounded-lg bg-ink text-white">
              <svg viewBox="0 0 24 24" className="h-4 w-4" aria-hidden="true">
                <path d="M4 18 L12 6 L20 18" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
                <circle cx="12" cy="15" r="2.2" fill="#1f7a4d" />
              </svg>
            </span>
            <span className="font-display text-base text-ink">VAYORA</span>
          </NavLink>
          <NavLink
            to="/login"
            className="inline-flex h-9 items-center gap-1.5 rounded-md border border-line bg-panel px-3 text-sm font-medium text-ink"
            aria-label="Sign in"
            onClick={() => setMobileOpen(false)}
          >
            <LogIn className="h-4 w-4" aria-hidden="true" />
          </NavLink>
        </header>

        {mobileOpen && (
          <div className="fixed inset-0 z-50">
            <button
              type="button"
              className="absolute inset-0 bg-ink/40"
              aria-label="Close navigation"
              onClick={() => setMobileOpen(false)}
            />
            <aside
              className="absolute inset-y-0 left-0 flex w-72 flex-col border-r border-line bg-panel shadow-md"
              aria-label="Mobile navigation"
            >
              <div className="flex h-14 items-center justify-between border-b border-line px-4">
                <div className="flex items-center gap-2.5">
                  <span className="inline-flex h-8 w-8 items-center justify-center rounded-lg bg-ink text-white">
                    <svg viewBox="0 0 24 24" className="h-4 w-4" aria-hidden="true">
                      <path d="M4 18 L12 6 L20 18" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
                      <circle cx="12" cy="15" r="2.2" fill="#1f7a4d" />
                    </svg>
                  </span>
                  <div>
                    <p className="font-display text-base leading-none text-ink">VAYORA</p>
                    <p className="mt-0.5 text-xs text-muted">Clear Air Window</p>
                  </div>
                </div>
                <button
                  type="button"
                  className="inline-flex h-9 w-9 items-center justify-center rounded-md border border-line bg-panel text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
                  onClick={() => setMobileOpen(false)}
                  aria-label="Close navigation"
                >
                  <X className="h-4 w-4" aria-hidden="true" />
                </button>
              </div>
              <nav className="flex-1 space-y-1 overflow-y-auto px-2 py-4">
                {navItems.map((item) => (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    onClick={() => setMobileOpen(false)}
                    className={({ isActive }) =>
                      `flex items-center gap-3 rounded-md px-3 py-2.5 text-sm font-medium transition-colors ${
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
                <NavLink
                  to="/login"
                  onClick={() => setMobileOpen(false)}
                  className="flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium text-muted transition-colors hover:bg-surface hover:text-ink"
                >
                  <LogIn className="h-4 w-4 shrink-0" aria-hidden="true" />
                  <span>Sign in</span>
                </NavLink>
              </div>
            </aside>
          </div>
        )}
      </div>
      )}

      <div className={`${contentMargin} min-h-screen transition-all duration-200`}>
        <main className={isLanding ? "" : "mx-auto max-w-7xl px-4 py-8 sm:px-6"}>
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
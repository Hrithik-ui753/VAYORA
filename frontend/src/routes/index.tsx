import { lazy, Suspense } from "react";
import { Link, Navigate, Outlet, createBrowserRouter, RouterProvider, useLocation } from "react-router-dom";
import { AppShell } from "../layouts/AppShell";
import { EmptyState } from "../components/ui/EmptyState";
import { LoadingState } from "../components/ui/LoadingState";
import { useAuth } from "../auth";

const LandingPage = lazy(() => import("../pages/LandingPage").then((m) => ({ default: m.LandingPage })));
const DashboardPage = lazy(() => import("../pages/DashboardPage").then((m) => ({ default: m.DashboardPage })));
const GroundsPage = lazy(() => import("../pages/GroundsPage").then((m) => ({ default: m.GroundsPage })));
const GroundDetailPage = lazy(() => import("../pages/GroundDetailPage").then((m) => ({ default: m.GroundDetailPage })));
const ComparePage = lazy(() => import("../pages/ComparePage").then((m) => ({ default: m.ComparePage })));
const AirQualityPage = lazy(() => import("../pages/AirQualityPage").then((m) => ({ default: m.AirQualityPage })));
const EnvironmentalCoveragePage = lazy(() => import("../pages/EnvironmentalCoveragePage").then((m) => ({ default: m.EnvironmentalCoveragePage })));
const ForecastAccuracyPage = lazy(() => import("../pages/ForecastAccuracyPage").then((m) => ({ default: m.ForecastAccuracyPage })));
const PracticeWindowsPage = lazy(() => import("../pages/PracticeWindowsPage").then((m) => ({ default: m.PracticeWindowsPage })));
const RecommendationsPage = lazy(() => import("../pages/RecommendationsPage").then((m) => ({ default: m.RecommendationsPage })));
const NotificationsPage = lazy(() => import("../pages/NotificationsPage").then((m) => ({ default: m.NotificationsPage })));
const PracticeSessionsPage = lazy(() => import("../pages/PracticeSessionsPage").then((m) => ({ default: m.PracticeSessionsPage })));
const AdminGroundVerificationPage = lazy(() => import("../pages/AdminGroundVerificationPage").then((m) => ({ default: m.AdminGroundVerificationPage })));
const LoginPage = lazy(() => import("../pages/LoginPage").then((m) => ({ default: m.LoginPage })));

function PageFallback() {
  return (
    <div className="flex min-h-[40vh] items-center justify-center py-16">
      <LoadingState message="Loading page..." />
    </div>
  );
}

export function ProtectedRoute() {
  const auth = useAuth();
  const location = useLocation();

  // Local development without Cognito may use the backend's local-owner mode.
  // No account is shown in that mode; protected app pages remain reachable and
  // are clearly labelled "Local mode" in the shell.
  if (!auth.isRequired) {
    return <Outlet key={auth.sessionKey} />;
  }

  if (!auth.isAuthenticated) {
    const from = `${location.pathname}${location.search}`;
    return (
      <Navigate
        to="/login"
        replace
        state={{
          from: from && from !== "/login" ? from : undefined,
          reason: auth.sessionExpired ? "expired" : "signin",
        }}
      />
    );
  }

  return <Outlet key={auth.sessionKey} />;
}

function NotFoundPage() {
  return (
    <div className="space-y-6">
      <h1 className="font-display text-3xl text-ink">Page not found</h1>
      <EmptyState
        headingLevel={2}
        title="This page does not exist"
        description="The address may be mistyped or the page may have moved. Use the navigation or return to the dashboard."
        action={
          <Link
            to="/dashboard"
            className="inline-flex h-10 items-center rounded-md border border-line bg-panel px-4 text-sm font-medium text-ink hover:bg-surface focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
          >
            Go to dashboard
          </Link>
        }
      />
    </div>
  );
}

const router = createBrowserRouter([
  {
    path: "/",
    element: <AppShell />,
    children: [
      { index: true, element: <Suspense fallback={<PageFallback />}><LandingPage /></Suspense> },
      {
        element: <ProtectedRoute />,
        children: [
          { path: "dashboard", element: <Suspense fallback={<PageFallback />}><DashboardPage /></Suspense> },
          { path: "grounds", element: <Suspense fallback={<PageFallback />}><GroundsPage /></Suspense> },
          { path: "grounds/:groundId", element: <Suspense fallback={<PageFallback />}><GroundDetailPage /></Suspense> },
          { path: "compare", element: <Suspense fallback={<PageFallback />}><ComparePage /></Suspense> },
          { path: "air-quality", element: <Suspense fallback={<PageFallback />}><AirQualityPage /></Suspense> },
          { path: "environmental-coverage", element: <Suspense fallback={<PageFallback />}><EnvironmentalCoveragePage /></Suspense> },
          { path: "forecast-accuracy", element: <Suspense fallback={<PageFallback />}><ForecastAccuracyPage /></Suspense> },
          { path: "practice-windows", element: <Suspense fallback={<PageFallback />}><PracticeWindowsPage /></Suspense> },
          { path: "recommendations", element: <Suspense fallback={<PageFallback />}><RecommendationsPage /></Suspense> },
          { path: "practice-sessions", element: <Suspense fallback={<PageFallback />}><PracticeSessionsPage /></Suspense> },
          { path: "notifications", element: <Suspense fallback={<PageFallback />}><NotificationsPage /></Suspense> },
          { path: "admin/grounds/verification", element: <Suspense fallback={<PageFallback />}><AdminGroundVerificationPage /></Suspense> },
        ],
      },
      { path: "login", element: <Suspense fallback={<PageFallback />}><LoginPage /></Suspense> },
      { path: "*", element: <NotFoundPage /> },
    ],
  },
]);

export function AppRoutes() {
  return <RouterProvider router={router} />;
}

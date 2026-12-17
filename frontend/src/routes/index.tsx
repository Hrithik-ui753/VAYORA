import { lazy, Suspense } from "react";
import { createBrowserRouter, RouterProvider } from "react-router-dom";
import { AppShell } from "../layouts/AppShell";

const LandingPage = lazy(() => import("../pages/LandingPage").then((m) => ({ default: m.LandingPage })));
const DashboardPage = lazy(() => import("../pages/DashboardPage").then((m) => ({ default: m.DashboardPage })));
const GroundsPage = lazy(() => import("../pages/GroundsPage").then((m) => ({ default: m.GroundsPage })));
const GroundDetailPage = lazy(() => import("../pages/GroundDetailPage").then((m) => ({ default: m.GroundDetailPage })));
const ComparePage = lazy(() => import("../pages/ComparePage").then((m) => ({ default: m.ComparePage })));
const AirQualityPage = lazy(() => import("../pages/AirQualityPage").then((m) => ({ default: m.AirQualityPage })));
const PracticeWindowsPage = lazy(() => import("../pages/PracticeWindowsPage").then((m) => ({ default: m.PracticeWindowsPage })));
const RecommendationsPage = lazy(() => import("../pages/RecommendationsPage").then((m) => ({ default: m.RecommendationsPage })));
const NotificationsPage = lazy(() => import("../pages/NotificationsPage").then((m) => ({ default: m.NotificationsPage })));
const PracticeSessionsPage = lazy(() => import("../pages/PracticeSessionsPage").then((m) => ({ default: m.PracticeSessionsPage })));
const LoginPage = lazy(() => import("../pages/LoginPage").then((m) => ({ default: m.LoginPage })));

function PageFallback() {
  return (
    <div className="flex items-center justify-center py-16 text-sm text-muted">
      Loading...
    </div>
  );
}

const router = createBrowserRouter([
  {
    path: "/",
    element: <AppShell />,
    children: [
      { index: true, element: <Suspense fallback={<PageFallback />}><LandingPage /></Suspense> },
      { path: "dashboard", element: <Suspense fallback={<PageFallback />}><DashboardPage /></Suspense> },
      { path: "grounds", element: <Suspense fallback={<PageFallback />}><GroundsPage /></Suspense> },
      { path: "grounds/:groundId", element: <Suspense fallback={<PageFallback />}><GroundDetailPage /></Suspense> },
      { path: "compare", element: <Suspense fallback={<PageFallback />}><ComparePage /></Suspense> },
      { path: "air-quality", element: <Suspense fallback={<PageFallback />}><AirQualityPage /></Suspense> },
      { path: "practice-windows", element: <Suspense fallback={<PageFallback />}><PracticeWindowsPage /></Suspense> },
      { path: "recommendations", element: <Suspense fallback={<PageFallback />}><RecommendationsPage /></Suspense> },
      { path: "practice-sessions", element: <Suspense fallback={<PageFallback />}><PracticeSessionsPage /></Suspense> },
      { path: "notifications", element: <Suspense fallback={<PageFallback />}><NotificationsPage /></Suspense> },
      { path: "login", element: <Suspense fallback={<PageFallback />}><LoginPage /></Suspense> },
    ],
  },
]);

export function AppRoutes() {
  return <RouterProvider router={router} />;
}
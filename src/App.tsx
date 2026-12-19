import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { lazy, Suspense, type ReactNode } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { Toaster as Sonner } from "@/components/ui/sonner";
import { Toaster } from "@/components/ui/toaster";
import { TooltipProvider } from "@/components/ui/tooltip";
import { AuthProvider } from "@/hooks/useAuth";
import { ThemeProvider } from "@/hooks/useTheme";
import { OpenEyeConnectionProvider } from "@/hooks/useOpenEyeConnection";
import { ScrollToTop } from "@/components/ScrollToTop";
import { ChatWidget } from "@/components/ChatWidget";
import { ProtectedRoute } from "@/components/ProtectedRoute";
import { DashboardErrorBoundary } from "@/components/DashboardErrorBoundary";
const DashboardLayout = lazy(() =>
  import("@/components/dashboard/DashboardLayout").then((m) => ({ default: m.DashboardLayout })),
);
import Index from "./pages/Index.tsx";
import Login from "./pages/Login.tsx";
import ResetPassword from "./pages/ResetPassword.tsx";
import Blog from "./pages/Blog.tsx";
import BlogPost from "./pages/BlogPost.tsx";
import Changelog from "./pages/Changelog.tsx";
import Community from "./pages/Community.tsx";
import UseCases from "./pages/UseCases.tsx";
import About from "./pages/About.tsx";
import Docs from "./pages/Docs.tsx";
import DocPage from "./pages/DocPage.tsx";
import Pricing from "./pages/Pricing.tsx";
import Models from "./pages/Models.tsx";
import ModelPage from "./pages/ModelPage.tsx";
import LandingPage from "./pages/LandingPage.tsx";
import { landingPages } from "./data/landingPages";
import Architecture from "./pages/Architecture.tsx";
import NotFound from "./pages/NotFound.tsx";
import TermsOfService from "./pages/TermsOfService.tsx";
import PrivacyPolicy from "./pages/PrivacyPolicy.tsx";
import Contact from "./pages/Contact.tsx";
const Overview = lazy(() => import("./pages/dashboard/Overview.tsx"));
const Inference = lazy(() => import("./pages/dashboard/Inference.tsx"));
const LiveStream = lazy(() => import("./pages/dashboard/LiveStream.tsx"));
const History = lazy(() => import("./pages/dashboard/History.tsx"));
const ModelsHub = lazy(() => import("./pages/dashboard/ModelsHub.tsx"));
const SettingsHub = lazy(() => import("./pages/dashboard/SettingsHub.tsx"));
const Metrics = lazy(() => import("./pages/dashboard/Metrics.tsx"));
const Export = lazy(() => import("./pages/dashboard/Export.tsx"));
const SceneGraphPage = lazy(() => import("./pages/dashboard/SceneGraph.tsx"));
const MLOps = lazy(() => import("./pages/dashboard/MLOps.tsx"));
const AgentLoop = lazy(() => import("./pages/dashboard/AgentLoop.tsx"));
const MemoryPage = lazy(() => import("./pages/dashboard/Memory.tsx"));
const FleetDashboard = lazy(() => import("./pages/dashboard/fleet/FleetDashboard.tsx"));
const DeviceDetail = lazy(() => import("./pages/dashboard/fleet/DeviceDetail.tsx"));
const Deployments = lazy(() => import("./pages/dashboard/fleet/Deployments.tsx"));
const DeploymentDetail = lazy(() => import("./pages/dashboard/fleet/DeploymentDetail.tsx"));
const DeviceGroups = lazy(() => import("./pages/dashboard/fleet/DeviceGroups.tsx"));
const MaintenancePage = lazy(() => import("./pages/dashboard/fleet/Maintenance.tsx"));
const FleetAlerts = lazy(() => import("./pages/dashboard/fleet/FleetAlerts.tsx"));
const Demo = lazy(() => import("./pages/dashboard/Demo.tsx"));
const AgenticDemo = lazy(() => import("./pages/dashboard/AgenticDemo.tsx"));
const Governance = lazy(() => import("./pages/dashboard/Governance.tsx"));
const Profile = lazy(() => import("./pages/dashboard/Profile.tsx"));
import Presentation from "./pages/Presentation.tsx";
import PitchDeck from "./pages/PitchDeck.tsx";
import BusinessPlan from "./pages/BusinessPlan.tsx";
import LiveDemo from "./pages/LiveDemo.tsx";
import HackathonDemo from "./pages/HackathonDemo.tsx";

function DashboardLoading() {
  return (
    <div className="flex min-h-screen items-center justify-center text-sm text-muted-foreground" role="status">
      Loading dashboard…
    </div>
  );
}

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 5_000,
      retry: 1,
    },
  },
});

/**
 * Everything inside the router. Shared by the browser entry (BrowserRouter)
 * and the build-time prerender (StaticRouter, see entry-server.tsx).
 */
export const AppRoutes = () => (
  <>
    <ScrollToTop />
    <AuthProvider>
      <Routes>
        <Route path="/" element={<Index />} />
        <Route path="/login" element={<Login />} />
        <Route path="/reset-password" element={<ResetPassword />} />
        <Route path="/blog" element={<Blog />} />
        <Route path="/blog/:slug" element={<BlogPost />} />
        <Route path="/changelog" element={<Changelog />} />
        <Route path="/community" element={<Community />} />
        <Route path="/use-cases" element={<UseCases />} />
        <Route path="/about" element={<About />} />
        <Route path="/docs" element={<Docs />} />
        <Route path="/docs/:slug" element={<DocPage />} />
        <Route path="/pricing" element={<Pricing />} />
        <Route path="/models" element={<Models />} />
        <Route path="/models/:slug" element={<ModelPage />} />
        <Route path="/architecture" element={<Architecture />} />
        {landingPages.map((p) => (
          <Route key={p.slug} path={`/${p.slug}`} element={<LandingPage slug={p.slug} />} />
        ))}
        <Route path="/presentation" element={<Presentation />} />
        <Route path="/pitch-deck" element={<PitchDeck />} />
        <Route path="/business-plan" element={<BusinessPlan />} />
        <Route path="/demo" element={<LiveDemo />} />
        <Route path="/hackathon" element={<HackathonDemo />} />
        <Route path="/terms" element={<TermsOfService />} />
        <Route path="/privacy" element={<PrivacyPolicy />} />
        <Route path="/contact" element={<Contact />} />

        <Route
          path="/dashboard"
          element={
            <ProtectedRoute>
              <DashboardErrorBoundary>
                <OpenEyeConnectionProvider>
                  {/* The dashboard is split into its own chunks so public pages
                      don't download it; it's never prerendered. */}
                  <Suspense fallback={<DashboardLoading />}>
                    <DashboardLayout />
                  </Suspense>
                </OpenEyeConnectionProvider>
              </DashboardErrorBoundary>
            </ProtectedRoute>
          }
        >
          <Route index element={<Overview />} />
          <Route path="demo" element={<Demo />} />
          <Route path="inference" element={<Inference />} />
          <Route path="live" element={<LiveStream />} />
          <Route path="history" element={<History />} />
          <Route path="models" element={<ModelsHub />} />
          <Route path="models/settings" element={<ModelsHub />} />
          <Route path="models/benchmark" element={<ModelsHub />} />
          <Route path="metrics" element={<Metrics />} />
          <Route path="scene-graph" element={<SceneGraphPage />} />
          <Route path="export" element={<Export />} />
          <Route path="settings" element={<SettingsHub />} />
          <Route path="settings/api-keys" element={<SettingsHub />} />
          <Route path="settings/credits" element={<SettingsHub />} />
          <Route path="credits" element={<Navigate to="/dashboard/settings/credits" replace />} />
          <Route path="mlops" element={<MLOps />} />
          <Route path="agent" element={<AgentLoop />} />
          <Route path="memory" element={<MemoryPage />} />
          <Route path="agentic" element={<AgenticDemo />} />
          <Route path="fleet" element={<FleetDashboard />} />
          <Route path="fleet/devices/:deviceId" element={<DeviceDetail />} />
          <Route path="fleet/deployments" element={<Deployments />} />
          <Route path="fleet/deployments/:id" element={<DeploymentDetail />} />
          <Route path="fleet/groups" element={<DeviceGroups />} />
          <Route path="fleet/maintenance" element={<MaintenancePage />} />
          <Route path="fleet/alerts" element={<FleetAlerts />} />
          <Route path="governance" element={<Governance />} />
          <Route path="profile" element={<Profile />} />
          <Route path="*" element={<NotFound />} />
        </Route>

        {/* ADD ALL CUSTOM ROUTES ABOVE THE CATCH-ALL "*" ROUTE */}
        <Route path="*" element={<NotFound />} />
      </Routes>
      <ChatWidget />
    </AuthProvider>
  </>
);

export const AppProviders = ({ children }: { children: ReactNode }) => (
  <QueryClientProvider client={queryClient}>
    <ThemeProvider>
    <TooltipProvider>
      <Toaster />
      <Sonner />
      {children}
    </TooltipProvider>
    </ThemeProvider>
  </QueryClientProvider>
);

const App = () => (
  <AppProviders>
    <BrowserRouter>
      <AppRoutes />
    </BrowserRouter>
  </AppProviders>
);

export default App;

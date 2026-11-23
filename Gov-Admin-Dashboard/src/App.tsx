import { lazy } from "react";
import { Toaster } from "@/components/ui/toaster";
import { Toaster as Sonner } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import { LandingPage } from "./pages/LandingPage";
import { DashboardLayout } from "./components/layout/DashboardLayout";
// pages load on demand so the first visit on a slow connection stays small
const GramPanchayatDashboard = lazy(() => import("./pages/gram-panchayat/Dashboard").then((m) => ({ default: m.GramPanchayatDashboard })));
const ZillaParishadDashboard = lazy(() => import("./pages/zilla-parishad/Dashboard").then((m) => ({ default: m.ZillaParishadDashboard })));
const ComplaintsPage = lazy(() => import("./pages/complaints/ComplaintsPage").then((m) => ({ default: m.ComplaintsPage })));
const DocumentsPage = lazy(() => import("./pages/documents/DocumentsPage").then((m) => ({ default: m.DocumentsPage })));
const VacanciesPage = lazy(() => import("./pages/vacancies/VacanciesPage"));
const NewsPage = lazy(() => import("./pages/news/NewsPage").then((m) => ({ default: m.NewsPage })));
const SchemesPage = lazy(() => import("./pages/schemes/SchemesPage"));
const BulkCallingPage = lazy(() => import("./pages/bulk-calling/BulkCallingPage").then((m) => ({ default: m.BulkCallingPage })));
const RegionalOverview = lazy(() => import("./pages/zilla-parishad/RegionalOverview").then((m) => ({ default: m.RegionalOverview })));
const SchemeWatchPage = lazy(() => import("./pages/scheme-watch/SchemeWatchPage"));
const PanchayatAccountsPage = lazy(() => import("./pages/zilla-parishad/PanchayatAccountsPage").then((m) => ({ default: m.PanchayatAccountsPage })));
import NotFound from "./pages/NotFound";
import { LoginPage } from "./pages/auth/LoginPage";
import { AuthProvider, useAuth } from "./context/AuthContext";

const queryClient = new QueryClient({
  defaultOptions: { queries: { refetchOnWindowFocus: false, staleTime: 15_000 } },
});

function ProtectedRoute({
  children,
  allowedRole,
}: {
  children: JSX.Element;
  allowedRole: "gram_panchayat_admin" | "zilla_parishad_admin";
}) {
  const { user, loading } = useAuth();

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center text-muted-foreground">
        Checking session...
      </div>
    );
  }

  if (!user) {
    return <Navigate to="/login" replace />;
  }

  // If user role doesn't match, redirect to their appropriate portal
  if (user.role !== allowedRole) {
    if (user.role === "gram_panchayat_admin") {
      return <Navigate to="/gram-panchayat" replace />;
    } else if (user.role === "zilla_parishad_admin") {
      return <Navigate to="/zilla-parishad" replace />;
    } else {
      // For citizens or other roles, redirect to home
      return <Navigate to="/" replace />;
    }
  }

  return children;
}

const App = () => (
  <QueryClientProvider client={queryClient}>
    <AuthProvider>
      <TooltipProvider>
        <Toaster />
        <Sonner />
        <BrowserRouter>
          <Routes>
            <Route path="/" element={<LandingPage />} />
            <Route path="/login" element={<LoginPage />} />

            {/* Gram Panchayat Routes */}
            <Route
              path="/gram-panchayat"
              element={
                <ProtectedRoute allowedRole="gram_panchayat_admin">
                  <DashboardLayout type="gram_panchayat" />
                </ProtectedRoute>
              }
            >
              <Route index element={<GramPanchayatDashboard />} />
              <Route path="complaints" element={<ComplaintsPage type="gram_panchayat" />} />
              <Route path="documents" element={<DocumentsPage type="gram_panchayat" />} />
              <Route path="vacancies" element={<VacanciesPage type="gram_panchayat" />} />
              <Route path="news" element={<NewsPage type="gram_panchayat" />} />
              <Route path="schemes" element={<SchemesPage type="gram_panchayat" />} />
              <Route path="bulk-calling" element={<BulkCallingPage />} />
              <Route path="scheme-watch" element={<SchemeWatchPage />} />
            </Route>

            {/* Zilla Parishad Routes */}
            <Route
              path="/zilla-parishad"
              element={
                <ProtectedRoute allowedRole="zilla_parishad_admin">
                  <DashboardLayout type="zilla_parishad" />
                </ProtectedRoute>
              }
            >
              <Route index element={<ZillaParishadDashboard />} />
              <Route path="complaints" element={<ComplaintsPage type="zilla_parishad" />} />
              <Route path="documents" element={<DocumentsPage type="zilla_parishad" />} />
              <Route path="vacancies" element={<VacanciesPage type="zilla_parishad" />} />
              <Route path="news" element={<NewsPage type="zilla_parishad" />} />
              <Route path="schemes" element={<SchemesPage type="zilla_parishad" />} />
              <Route path="regional" element={<RegionalOverview />} />
              <Route path="bulk-calling" element={<BulkCallingPage />} />
              <Route path="scheme-watch" element={<SchemeWatchPage />} />
              <Route path="panchayat-accounts" element={<PanchayatAccountsPage />} />
              {/* old bookmark: schedule settings now live in Scheme Watch */}
              <Route path="settings" element={<Navigate to="/zilla-parishad/scheme-watch?tab=schedule" replace />} />
            </Route>

            <Route path="*" element={<NotFound />} />
          </Routes>
        </BrowserRouter>
      </TooltipProvider>
    </AuthProvider>
  </QueryClientProvider>
);

export default App;

import React, { Suspense, lazy } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { AuthProvider, useAuth } from "./contexts/AuthContext";
import { DemoProvider } from "./contexts/DemoContext";
import { ThemeProvider } from "./contexts/ThemeContext";
import { ToastProvider } from "./contexts/ToastContext";
import { AppShell } from "./layouts/AppShell";
import { LandingPage } from "./pages/LandingPage";
import { LoginPage } from "./pages/LoginPage";

const DashboardPage = lazy(() =>
  import("./pages/DashboardPage").then((m) => ({ default: m.DashboardPage }))
);
const AlertQueuePage = lazy(() =>
  import("./pages/AlertQueuePage").then((m) => ({ default: m.AlertQueuePage }))
);
const Account360Page = lazy(() =>
  import("./pages/Account360Page").then((m) => ({ default: m.Account360Page }))
);
const UpiFraudPage = lazy(() =>
  import("./pages/UpiFraudPage").then((m) => ({ default: m.UpiFraudPage }))
);
const MoneyMulePage = lazy(() =>
  import("./pages/MoneyMulePage").then((m) => ({ default: m.MoneyMulePage }))
);
const AccountTakeoverPage = lazy(() =>
  import("./pages/AccountTakeoverPage").then((m) => ({ default: m.AccountTakeoverPage }))
);
const InvestigationsPage = lazy(() =>
  import("./pages/InvestigationsPage").then((m) => ({ default: m.InvestigationsPage }))
);
const ImportDataPage = lazy(() =>
  import("./pages/ImportDataPage").then((m) => ({ default: m.ImportDataPage }))
);
const AnalyticsPage = lazy(() =>
  import("./pages/AnalyticsPage").then((m) => ({ default: m.AnalyticsPage }))
);
const SettingsPage = lazy(() =>
  import("./pages/SettingsPage").then((m) => ({ default: m.SettingsPage }))
);

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 15_000,
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
});

const RouteFallback: React.FC = () => (
  <div className="p-8 text-center text-xs text-slate-400">Loading FinShield module...</div>
);

const ProtectedRoute: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { user, loading, sessionExpired } = useAuth();
  if (loading) {
    return (
      <div className="min-h-screen bg-[#0B1220] flex items-center justify-center text-xs text-slate-400">
        Verifying FinShield AI session...
      </div>
    );
  }
  if (!user) {
    return <Navigate to={sessionExpired ? "/login?reason=session_expired" : "/login"} replace />;
  }
  return <>{children}</>;
};

export const App: React.FC = () => {
  return (
    <ErrorBoundary>
      <QueryClientProvider client={queryClient}>
        <ThemeProvider>
          <ToastProvider>
            <AuthProvider>
              <DemoProvider>
                <BrowserRouter>
                  <Suspense fallback={<RouteFallback />}>
                    <Routes>
                      <Route path="/" element={<LandingPage />} />
                      <Route path="/login" element={<LoginPage />} />
                      <Route
                        path="/app"
                        element={
                          <ProtectedRoute>
                            <AppShell />
                          </ProtectedRoute>
                        }
                      >
                        <Route index element={<Navigate to="/app/overview" replace />} />
                        <Route path="overview" element={<DashboardPage />} />
                        <Route path="alerts" element={<AlertQueuePage />} />
                        <Route path="accounts" element={<Account360Page />} />
                        <Route path="accounts/:id" element={<Account360Page />} />
                        <Route path="upi-fraud" element={<UpiFraudPage />} />
                        <Route path="money-mule" element={<MoneyMulePage />} />
                        <Route path="account-takeover" element={<AccountTakeoverPage />} />
                        <Route path="investigations" element={<InvestigationsPage />} />
                        <Route path="investigations/:id" element={<InvestigationsPage />} />
                        <Route path="import" element={<ImportDataPage />} />
                        <Route path="analytics" element={<AnalyticsPage />} />
                        <Route path="settings" element={<SettingsPage />} />
                      </Route>
                      <Route path="*" element={<Navigate to="/" replace />} />
                    </Routes>
                  </Suspense>
                </BrowserRouter>
              </DemoProvider>
            </AuthProvider>
          </ToastProvider>
        </ThemeProvider>
      </QueryClientProvider>
    </ErrorBoundary>
  );
};

export default App;

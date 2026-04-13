import { Navigate, Route, Routes } from "react-router-dom";

import { Layout } from "./components/Layout";
import { useRequireAuth } from "./hooks/useAuth";
import { CustomerDetailPage } from "./pages/CustomerDetail";
import { DashboardPage } from "./pages/Dashboard";
import { LoginPage } from "./pages/Login";
import { NotFoundPage } from "./pages/NotFound";
import { OptimizationsPage } from "./pages/Optimizations";
import { ServerDetailPage } from "./pages/ServerDetail";
import { CostOverridesTab } from "./pages/settings/CostOverrides";
import { CustomersTab } from "./pages/settings/Customers";
import { ExternalServicesTab } from "./pages/settings/ExternalServices";
import { GeneralTab } from "./pages/settings/General";
import { ProvidersTab } from "./pages/settings/Providers";
import { ServerTypesTab } from "./pages/settings/ServerTypes";
import { StaticHostsTab } from "./pages/settings/StaticHosts";
import { SettingsPage } from "./pages/settings/Settings";

function ProtectedShell() {
  const { authed, isLoading } = useRequireAuth();
  if (isLoading || authed === null) {
    return <div className="p-8 text-muted">Loading…</div>;
  }
  if (!authed) {
    return null; // useRequireAuth has already navigated to /login
  }
  return <Layout />;
}

export function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route element={<ProtectedShell />}>
        <Route index element={<DashboardPage />} />
        <Route path="customer/:slug" element={<CustomerDetailPage />} />
        <Route path="server/:hostname" element={<ServerDetailPage />} />
        <Route path="optimizations" element={<OptimizationsPage />} />
        <Route path="settings" element={<SettingsPage />}>
          <Route index element={<Navigate to="/settings/general" replace />} />
          <Route path="general" element={<GeneralTab />} />
          <Route path="customers" element={<CustomersTab />} />
          <Route path="providers" element={<ProvidersTab />} />
          <Route path="static-hosts" element={<StaticHostsTab />} />
          <Route path="external-services" element={<ExternalServicesTab />} />
          <Route path="server-types" element={<ServerTypesTab />} />
          <Route path="cost-overrides" element={<CostOverridesTab />} />
        </Route>
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}

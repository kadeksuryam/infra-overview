/**
 * TanStack React Query v5 hooks — follows the query key factory pattern
 * recommended by TkDodo (maintainer). Each domain has a `keys` factory
 * so invalidation is type-safe and hierarchical.
 *
 * Mutations use `onSettled` (not `onSuccess`) for invalidation so the
 * cache resynchronises even on error. Toast feedback is integrated via
 * sonner.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import { api } from "./client";
import type {
  AdminCustomer,
  AdminExternalService,
  AdminProvider,
  AdminStaticHost,
  CustomerDetail,
  CustomerSummary,
  HealthResponse,
  OptimizationSuggestion,
  Page,
  ProviderStats,
  ServerCostOverride,
  ServerDetail,
  ServerTypeInfo,
  ServerWithContext,
  SyncStatusResponse,
  TrendResult,
} from "@/types";

// ---------------------------------------------------------------------------
// Query key factories — hierarchical, type-safe invalidation
// ---------------------------------------------------------------------------

export const keys = {
  health: ["health"] as const,
  syncStatus: ["sync-status"] as const,

  customers: {
    all: ["customers"] as const,
    list: () => [...keys.customers.all, "list"] as const,
    detail: (slug: string) => [...keys.customers.all, "detail", slug] as const,
  },

  servers: {
    all: ["servers"] as const,
    list: (filters: Record<string, string>) =>
      [...keys.servers.all, "list", filters] as const,
    detail: (hostname: string) =>
      [...keys.servers.all, "detail", hostname] as const,
  },

  providers: ["providers"] as const,
  optimizations: (filters: Record<string, string>) =>
    ["optimizations", filters] as const,
  trends: (hostname?: string, alertOnly?: boolean) =>
    ["trends", hostname, alertOnly] as const,

  admin: {
    customers: {
      all: ["admin", "customers"] as const,
    },
    providers: {
      all: ["admin", "providers"] as const,
    },
    staticHosts: {
      all: ["admin", "static-hosts"] as const,
    },
    externalServices: {
      all: ["admin", "external-services"] as const,
    },
    costOverrides: {
      all: ["admin", "cost-overrides"] as const,
    },
    serverTypes: {
      all: ["admin", "server-types"] as const,
    },
    settings: {
      all: ["admin", "settings"] as const,
    },
  },
};

// ---------------------------------------------------------------------------
// Public health / sync
// ---------------------------------------------------------------------------

export function useHealth() {
  return useQuery({
    queryKey: keys.health,
    queryFn: () => api.get<HealthResponse>("/api/v1/health"),
    refetchInterval: 30_000,
  });
}

export function useSyncStatus(opts?: { refetchInterval?: number | false }) {
  return useQuery({
    queryKey: keys.syncStatus,
    queryFn: () => api.get<SyncStatusResponse>("/api/v1/sync-status"),
    refetchInterval: opts?.refetchInterval ?? false,
  });
}

// ---------------------------------------------------------------------------
// Customers
// ---------------------------------------------------------------------------

export function useCustomers() {
  return useQuery({
    queryKey: keys.customers.list(),
    queryFn: () => api.get<Page<CustomerSummary>>("/api/v1/customers?limit=200"),
    refetchInterval: 60_000,
  });
}

export function useCustomer(slug: string | undefined) {
  return useQuery({
    queryKey: keys.customers.detail(slug ?? ""),
    queryFn: () => api.get<CustomerDetail>(`/api/v1/customers/${slug}`),
    enabled: !!slug,
  });
}

// ---------------------------------------------------------------------------
// Servers
// ---------------------------------------------------------------------------

export function useServers(filters: Record<string, string> = {}) {
  const search = new URLSearchParams({ limit: "200", ...filters }).toString();
  return useQuery({
    queryKey: keys.servers.list(filters),
    queryFn: () => api.get<Page<ServerWithContext>>(`/api/v1/servers?${search}`),
  });
}

export function useServer(hostname: string | undefined) {
  return useQuery({
    queryKey: keys.servers.detail(hostname ?? ""),
    queryFn: () => api.get<ServerDetail>(`/api/v1/servers/${hostname}`),
    enabled: !!hostname,
  });
}

// ---------------------------------------------------------------------------
// Providers / optimizations / trends
// ---------------------------------------------------------------------------

export function useProviders() {
  return useQuery({
    queryKey: keys.providers,
    queryFn: () => api.get<ProviderStats[]>("/api/v1/providers"),
  });
}

export function useOptimizations(filters: Record<string, string> = {}) {
  const search = new URLSearchParams({ limit: "200", ...filters }).toString();
  return useQuery({
    queryKey: keys.optimizations(filters),
    queryFn: () =>
      api.get<Page<OptimizationSuggestion>>(
        `/api/v1/optimizations?${search}`,
      ),
  });
}

export function useTrends(hostname?: string, alertOnly = false) {
  const params = new URLSearchParams();
  if (hostname) params.set("hostname", hostname);
  if (alertOnly) params.set("alert_only", "true");
  return useQuery({
    queryKey: keys.trends(hostname, alertOnly),
    queryFn: () =>
      api.get<Page<TrendResult>>(`/api/v1/trends?${params.toString()}`),
  });
}

// ---------------------------------------------------------------------------
// Auth: login / logout / probe
// ---------------------------------------------------------------------------

/** Auth probe — checks if the user has a valid session. Used by useRequireAuth. */
export function useAuthProbe() {
  return useQuery({
    queryKey: keys.customers.list(),
    queryFn: () => api.get<unknown>("/api/v1/customers?limit=1"),
    retry: false,
    refetchOnWindowFocus: false,
    staleTime: 60_000,
  });
}

export function useLogin() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (password: string) =>
      api.post<{ ok: boolean; csrfToken: string }>("/login", { password }),
    onSettled: () => {
      // After login, invalidate the auth probe so it refetches
      qc.invalidateQueries({ queryKey: keys.customers.all });
    },
  });
}

export function useLogout() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api.post<void>("/logout"),
    onSettled: () => {
      qc.clear(); // Wipe all cached data on logout
    },
  });
}

// ---------------------------------------------------------------------------
// Refresh trigger
// ---------------------------------------------------------------------------

export function useRefresh() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api.post<{ status: string }>("/api/v1/refresh"),
    onSettled: () => {
      qc.invalidateQueries({ queryKey: keys.syncStatus });
    },
  });
}

// ---------------------------------------------------------------------------
// Admin: customers
// ---------------------------------------------------------------------------

export function useAdminCustomers() {
  return useQuery({
    queryKey: keys.admin.customers.all,
    queryFn: () =>
      api.get<{ items: AdminCustomer[] }>("/api/v1/admin/customers"),
  });
}

export function useCreateAdminCustomer() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Partial<AdminCustomer> & Record<string, unknown>) =>
      api.post<{ id: number }>("/api/v1/admin/customers", body),
    onSuccess: () => toast.success("Customer created"),
    onSettled: () => {
      qc.invalidateQueries({ queryKey: keys.admin.customers.all });
      qc.invalidateQueries({ queryKey: keys.customers.all });
    },
  });
}

export function useUpdateAdminCustomer() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: Record<string, unknown> }) =>
      api.put<AdminCustomer>(`/api/v1/admin/customers/${id}`, body),
    onSuccess: () => toast.success("Customer updated"),
    onSettled: () => {
      qc.invalidateQueries({ queryKey: keys.admin.customers.all });
      qc.invalidateQueries({ queryKey: keys.customers.all });
    },
  });
}

export function useDeleteAdminCustomer() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) =>
      api.delete<void>(`/api/v1/admin/customers/${id}`),
    onSuccess: () => toast.success("Customer deleted"),
    onSettled: () => {
      qc.invalidateQueries({ queryKey: keys.admin.customers.all });
      qc.invalidateQueries({ queryKey: keys.customers.all });
    },
  });
}

// ---------------------------------------------------------------------------
// Admin: providers
// ---------------------------------------------------------------------------

export function useAdminProviders() {
  return useQuery({
    queryKey: keys.admin.providers.all,
    queryFn: () =>
      api.get<{ items: AdminProvider[] }>("/api/v1/admin/providers"),
  });
}

export function useCreateAdminProvider() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      api.post<{ id: number }>("/api/v1/admin/providers", body),
    onSuccess: () => toast.success("Provider created"),
    onSettled: () =>
      qc.invalidateQueries({ queryKey: keys.admin.providers.all }),
  });
}

export function useUpdateAdminProvider() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: Record<string, unknown> }) =>
      api.put<{ id: number }>(`/api/v1/admin/providers/${id}`, body),
    onSuccess: () => toast.success("Provider updated"),
    onSettled: () =>
      qc.invalidateQueries({ queryKey: keys.admin.providers.all }),
  });
}

export function useDeleteAdminProvider() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) =>
      api.delete<void>(`/api/v1/admin/providers/${id}`),
    onSuccess: () => toast.success("Provider deleted"),
    onSettled: () =>
      qc.invalidateQueries({ queryKey: keys.admin.providers.all }),
  });
}

export function useTestProvider() {
  return useMutation({
    mutationFn: (body: { type: string; credentials: Record<string, unknown> }) =>
      api.post<{ ok: boolean; message?: string; error?: string }>(
        "/api/v1/admin/providers/test",
        body,
      ),
    onSuccess: (data) => {
      if (data.ok) toast.success(data.message ?? "Connection OK");
      else toast.error(data.error ?? "Connection failed");
    },
  });
}

export function useTriggerSync() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api.post<{ status: string }>("/api/v1/admin/sync"),
    onSuccess: () => toast.success("Sync triggered"),
    onSettled: () => {
      qc.invalidateQueries({ queryKey: keys.syncStatus });
      qc.invalidateQueries({ queryKey: keys.customers.all });
    },
  });
}

// ---------------------------------------------------------------------------
// Admin: static hosts
// ---------------------------------------------------------------------------

export function useAdminStaticHosts() {
  return useQuery({
    queryKey: keys.admin.staticHosts.all,
    queryFn: () =>
      api.get<{ items: AdminStaticHost[] }>("/api/v1/admin/static-hosts"),
  });
}

export function useCreateStaticHost() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Partial<AdminStaticHost>) =>
      api.post<{ id: number }>("/api/v1/admin/static-hosts", body),
    onSuccess: () => toast.success("Static host created"),
    onSettled: () =>
      qc.invalidateQueries({ queryKey: keys.admin.staticHosts.all }),
  });
}

export function useUpdateStaticHost() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: Partial<AdminStaticHost> }) =>
      api.put<AdminStaticHost>(`/api/v1/admin/static-hosts/${id}`, body),
    onSuccess: () => toast.success("Static host updated"),
    onSettled: () =>
      qc.invalidateQueries({ queryKey: keys.admin.staticHosts.all }),
  });
}

export function useDeleteStaticHost() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) =>
      api.delete<void>(`/api/v1/admin/static-hosts/${id}`),
    onSuccess: () => toast.success("Static host deleted"),
    onSettled: () =>
      qc.invalidateQueries({ queryKey: keys.admin.staticHosts.all }),
  });
}

// ---------------------------------------------------------------------------
// Admin: external services
// ---------------------------------------------------------------------------

export function useAdminExternalServices() {
  return useQuery({
    queryKey: keys.admin.externalServices.all,
    queryFn: () =>
      api.get<{ items: AdminExternalService[] }>(
        "/api/v1/admin/external-services",
      ),
  });
}

export function useCreateExternalService() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Partial<AdminExternalService>) =>
      api.post<{ id: number }>("/api/v1/admin/external-services", body),
    onSuccess: () => toast.success("External service created"),
    onSettled: () =>
      qc.invalidateQueries({ queryKey: keys.admin.externalServices.all }),
  });
}

export function useUpdateExternalService() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      id,
      body,
    }: {
      id: number;
      body: Partial<AdminExternalService>;
    }) =>
      api.put<AdminExternalService>(
        `/api/v1/admin/external-services/${id}`,
        body,
      ),
    onSuccess: () => toast.success("External service updated"),
    onSettled: () =>
      qc.invalidateQueries({ queryKey: keys.admin.externalServices.all }),
  });
}

export function useDeleteExternalService() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) =>
      api.delete<void>(`/api/v1/admin/external-services/${id}`),
    onSuccess: () => toast.success("External service deleted"),
    onSettled: () =>
      qc.invalidateQueries({ queryKey: keys.admin.externalServices.all }),
  });
}

// ---------------------------------------------------------------------------
// Admin: cost overrides + server types
// ---------------------------------------------------------------------------

export function useCostOverrides() {
  return useQuery({
    queryKey: keys.admin.costOverrides.all,
    queryFn: () =>
      api.get<{ items: ServerCostOverride[] }>(
        "/api/v1/admin/cost-overrides",
      ),
  });
}

export function useUpsertCostOverride() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: ServerCostOverride) =>
      api.post<{ hostname: string }>("/api/v1/admin/cost-overrides", body),
    onSuccess: () => toast.success("Cost override saved"),
    onSettled: () =>
      qc.invalidateQueries({ queryKey: keys.admin.costOverrides.all }),
  });
}

export function useDeleteCostOverride() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (hostname: string) =>
      api.delete<void>(`/api/v1/admin/cost-overrides/${hostname}`),
    onSuccess: () => toast.success("Cost override deleted"),
    onSettled: () =>
      qc.invalidateQueries({ queryKey: keys.admin.costOverrides.all }),
  });
}

export function useServerTypeCatalog() {
  return useQuery({
    queryKey: keys.admin.serverTypes.all,
    queryFn: () =>
      api.get<{ items: ServerTypeInfo[] }>("/api/v1/admin/server-types"),
  });
}

// ---------------------------------------------------------------------------
// App settings
// ---------------------------------------------------------------------------

export type AppSettings = Record<string, string>;

export function useAppSettings() {
  return useQuery({
    queryKey: keys.admin.settings.all,
    queryFn: () => api.get<AppSettings>("/api/v1/admin/settings"),
  });
}

export function useSaveAppSettings() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: AppSettings) =>
      api.put<AppSettings>("/api/v1/admin/settings", data),
    onSuccess: () => toast.success("Settings saved"),
    onError: () => toast.error("Failed to save settings"),
    onSettled: () =>
      qc.invalidateQueries({ queryKey: keys.admin.settings.all }),
  });
}

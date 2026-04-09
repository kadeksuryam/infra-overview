/**
 * TanStack Query hooks for every read endpoint, plus a small set of
 * mutation helpers used by the settings UI.
 *
 * Query keys are stable arrays so React Query can deduplicate and
 * invalidate by prefix.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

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
  SearchHit,
  ServerCostOverride,
  ServerDetail,
  ServerTypeInfo,
  ServerWithContext,
  SyncStatusResponse,
  TrendResult,
} from "@/types";

// ---- Public health/sync ------------------------------------------------

export function useHealth() {
  return useQuery({
    queryKey: ["health"],
    queryFn: () => api.get<HealthResponse>("/api/v1/health"),
    refetchInterval: 30_000,
  });
}

export function useSyncStatus(opts?: { refetchInterval?: number | false }) {
  return useQuery({
    queryKey: ["sync-status"],
    queryFn: () => api.get<SyncStatusResponse>("/api/v1/sync-status"),
    refetchInterval: opts?.refetchInterval ?? false,
  });
}

// ---- Customers ---------------------------------------------------------

export function useCustomers() {
  return useQuery({
    queryKey: ["customers"],
    queryFn: () => api.get<Page<CustomerSummary>>("/api/v1/customers?limit=200"),
    refetchInterval: 60_000,
  });
}

export function useCustomer(slug: string | undefined) {
  return useQuery({
    queryKey: ["customer", slug],
    queryFn: () => api.get<CustomerDetail>(`/api/v1/customers/${slug}`),
    enabled: !!slug,
  });
}

// ---- Servers -----------------------------------------------------------

export function useServers(filters: Record<string, string> = {}) {
  const search = new URLSearchParams({ limit: "200", ...filters }).toString();
  return useQuery({
    queryKey: ["servers", filters],
    queryFn: () => api.get<Page<ServerWithContext>>(`/api/v1/servers?${search}`),
  });
}

export function useServer(hostname: string | undefined) {
  return useQuery({
    queryKey: ["server", hostname],
    queryFn: () => api.get<ServerDetail>(`/api/v1/servers/${hostname}`),
    enabled: !!hostname,
  });
}

// ---- Providers / resources / services / search / optimizations / trends ----

export function useProviders() {
  return useQuery({
    queryKey: ["providers"],
    queryFn: () => api.get<ProviderStats[]>("/api/v1/providers"),
  });
}

export function useOptimizations(filters: Record<string, string> = {}) {
  const search = new URLSearchParams({ limit: "200", ...filters }).toString();
  return useQuery({
    queryKey: ["optimizations", filters],
    queryFn: () => api.get<Page<OptimizationSuggestion>>(`/api/v1/optimizations?${search}`),
  });
}

export function useTrends(hostname?: string, alertOnly = false) {
  const params = new URLSearchParams();
  if (hostname) params.set("hostname", hostname);
  if (alertOnly) params.set("alert_only", "true");
  return useQuery({
    queryKey: ["trends", hostname, alertOnly],
    queryFn: () => api.get<Page<TrendResult>>(`/api/v1/trends?${params.toString()}`),
  });
}

export function useSearch(query: string) {
  return useQuery({
    queryKey: ["search", query],
    queryFn: () =>
      api.get<SearchHit[]>(`/api/v1/search?q=${encodeURIComponent(query)}`),
    enabled: query.length >= 2,
  });
}

// ---- Refresh trigger ---------------------------------------------------

export function useRefresh() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api.post<{ status: string }>("/api/v1/refresh"),
    onSuccess: () => {
      // Bump the sync status query so the polling indicator picks up
      qc.invalidateQueries({ queryKey: ["sync-status"] });
    },
  });
}

// ---- Admin: customers --------------------------------------------------

export function useAdminCustomers() {
  return useQuery({
    queryKey: ["admin", "customers"],
    queryFn: () => api.get<{ items: AdminCustomer[] }>("/api/v1/admin/customers"),
  });
}

export function useCreateAdminCustomer() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Partial<AdminCustomer> & Record<string, unknown>) =>
      api.post<{ id: number }>("/api/v1/admin/customers", body),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin", "customers"] }),
  });
}

export function useUpdateAdminCustomer() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: Record<string, unknown> }) =>
      api.put<AdminCustomer>(`/api/v1/admin/customers/${id}`, body),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin", "customers"] }),
  });
}


export function useDeleteAdminCustomer() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => api.delete<void>(`/api/v1/admin/customers/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin", "customers"] }),
  });
}

// ---- Admin: providers --------------------------------------------------

export function useAdminProviders() {
  return useQuery({
    queryKey: ["admin", "providers"],
    queryFn: () => api.get<{ items: AdminProvider[] }>("/api/v1/admin/providers"),
  });
}

export function useCreateAdminProvider() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      api.post<{ id: number }>("/api/v1/admin/providers", body),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin", "providers"] }),
  });
}

export function useUpdateAdminProvider() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: Record<string, unknown> }) =>
      api.put<{ id: number }>(`/api/v1/admin/providers/${id}`, body),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin", "providers"] }),
  });
}


export function useDeleteAdminProvider() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => api.delete<void>(`/api/v1/admin/providers/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin", "providers"] }),
  });
}

export function useTestProvider() {
  return useMutation({
    mutationFn: (body: { type: string; credentials: Record<string, unknown> }) =>
      api.post<{ ok: boolean; message?: string; error?: string }>(
        "/api/v1/admin/providers/test",
        body,
      ),
  });
}

export function useTriggerSync() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api.post<{ status: string }>("/api/v1/admin/sync"),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["sync-status"] });
      qc.invalidateQueries({ queryKey: ["customers"] });
    },
  });
}

// ---- Admin: static hosts -----------------------------------------------

export function useAdminStaticHosts() {
  return useQuery({
    queryKey: ["admin", "static-hosts"],
    queryFn: () => api.get<{ items: AdminStaticHost[] }>("/api/v1/admin/static-hosts"),
  });
}

export function useCreateStaticHost() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Partial<AdminStaticHost>) =>
      api.post<{ id: number }>("/api/v1/admin/static-hosts", body),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin", "static-hosts"] }),
  });
}

export function useUpdateStaticHost() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: Partial<AdminStaticHost> }) =>
      api.put<AdminStaticHost>(`/api/v1/admin/static-hosts/${id}`, body),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin", "static-hosts"] }),
  });
}


export function useDeleteStaticHost() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => api.delete<void>(`/api/v1/admin/static-hosts/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin", "static-hosts"] }),
  });
}

// ---- Admin: external services ------------------------------------------

export function useAdminExternalServices() {
  return useQuery({
    queryKey: ["admin", "external-services"],
    queryFn: () =>
      api.get<{ items: AdminExternalService[] }>("/api/v1/admin/external-services"),
  });
}

export function useCreateExternalService() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Partial<AdminExternalService>) =>
      api.post<{ id: number }>("/api/v1/admin/external-services", body),
    onSuccess: () =>
      qc.invalidateQueries({ queryKey: ["admin", "external-services"] }),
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
      api.put<AdminExternalService>(`/api/v1/admin/external-services/${id}`, body),
    onSuccess: () =>
      qc.invalidateQueries({ queryKey: ["admin", "external-services"] }),
  });
}


export function useDeleteExternalService() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) =>
      api.delete<void>(`/api/v1/admin/external-services/${id}`),
    onSuccess: () =>
      qc.invalidateQueries({ queryKey: ["admin", "external-services"] }),
  });
}

// ---- Admin: cost overrides + server types ------------------------------

export function useCostOverrides() {
  return useQuery({
    queryKey: ["admin", "cost-overrides"],
    queryFn: () =>
      api.get<{ items: ServerCostOverride[] }>("/api/v1/admin/cost-overrides"),
  });
}

export function useUpsertCostOverride() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: ServerCostOverride) =>
      api.post<{ hostname: string }>("/api/v1/admin/cost-overrides", body),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin", "cost-overrides"] }),
  });
}

export function useDeleteCostOverride() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (hostname: string) =>
      api.delete<void>(`/api/v1/admin/cost-overrides/${hostname}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin", "cost-overrides"] }),
  });
}

export function useServerTypeCatalog() {
  return useQuery({
    queryKey: ["admin", "server-types"],
    queryFn: () => api.get<{ items: ServerTypeInfo[] }>("/api/v1/admin/server-types"),
  });
}

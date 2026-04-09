/**
 * TypeScript types mirroring the Django backend's serialized output.
 *
 * These are kept in lockstep with `backend/core/dtos.py` (via the
 * `model_dump(mode="json")` calls in inventory/views.py and admin views).
 * Hand-written for now; could be generated via drf-spectacular +
 * openapi-typescript later.
 */

// ---- Pagination envelope ------------------------------------------------

export interface Page<T> {
  items: T[];
  total: number;
  total_filtered: number;
  limit: number;
  offset: number;
}

// ---- Inventory ----------------------------------------------------------

export interface CustomerSummary {
  name: string;
  slug: string;
  project_count: number;
  server_count: number;
  running_count: number;
  providers: string[];
  total_cost_monthly_eur: number | null;
}

export interface CustomerDetail {
  name: string;
  slug: string;
  projects: ProjectDetail[];
  total_cost_monthly_eur: number | null;
}

export interface ProjectDetail {
  name: string;
  customer: string;
  servers: Server[];
  resources: Resource[];
  external_services: ExternalService[];
  total_cost_monthly_eur: number | null;
}

export interface Server {
  hostname: string;
  project: string | null;
  environment: string | null;
  provider: string;
  status: string;
  ip_public: string | null;
  ip_private: string | null;
  ip_wireguard: string | null;
  server_type: string | null;
  location: string | null;
  location_city: string | null;
  location_country: string | null;
  network_zone: string | null;
  cpu_cores: number | null;
  ram_gb: number | null;
  disk_gb: number | null;
  included_traffic_gb: number | null;
  outgoing_traffic_gb: number | null;
  current_usage_eur: number | null;
  roles: string[];
  containers: Container[];
  health_checks: HealthStatus[];
  resources: Resource[];
  metrics: ServerMetrics | null;
  cost_monthly_eur: number | null;
  cost_currency: string;
  cost_model: string | null;
  last_seen: string;
  created: string | null;
}

export interface ServerWithContext extends Server {
  customer: string;
  project: string;
}

/** GET /api/v1/servers/{hostname} — server detail with cached extras. */
export interface ServerDetail extends ServerWithContext {
  optimization: OptimizationSuggestion | null;
  utilization: UtilizationSummary | null;
  trends: TrendResult[];
  trends_updated_at: string | null;
  uptime_data: UptimeRow[];
  recent_incidents: HealthIncident[];
  grafana_url: string | null;
  grafana_dashboard_uid: string;
}

export interface UptimeRow {
  hostname: string;
  check_name: string;
  uptime_24h: number | null;
  uptime_7d: number | null;
  uptime_30d: number | null;
  total_checks_24h: number | null;
  total_checks_7d: number | null;
  total_checks_30d: number | null;
}

export interface HealthIncident {
  id: number;
  customer_slug: string;
  hostname: string;
  check_name: string;
  check_type: string;
  started_at: string;
  ended_at: string | null;
  previous_status: string;
  incident_status: string;
  duration_seconds: number | null;
}

export interface Resource {
  type: string;
  name: string;
  details: Record<string, unknown>;
  cost_monthly_eur: number | null;
  provider: string;
  attached_to: string | null;
}

export interface ExternalService {
  name: string;
  platform: string;
  description: string | null;
  url: string | null;
  cost_monthly_eur: number | null;
}

export interface HealthStatus {
  source: string;
  name: string;
  status: string;
  url: string | null;
  last_check: string | null;
  response_time_ms: number | null;
  check_type: string | null;
}

export interface ServerMetrics {
  cpu_usage_percent: number | null;
  cpu_cores: number | null;
  memory_total_bytes: number | null;
  memory_used_bytes: number | null;
  memory_usage_percent: number | null;
  disks: DiskUsage[];
  load_1m: number | null;
  load_5m: number | null;
  load_15m: number | null;
  uptime_seconds: number | null;
  network: NetworkInterface[];
  process_count: number | null;
  collected_at: string | null;
  source: string | null;
}

export interface DiskUsage {
  mountpoint: string;
  device: string | null;
  total_bytes: number;
  used_bytes: number;
  usage_percent: number;
}

export interface NetworkInterface {
  name: string;
  rx_bytes_per_sec: number;
  tx_bytes_per_sec: number;
}

export interface Container {
  name: string;
  image: string;
  status: string;
  ports: string | null;
  created: string | null;
  cpu_percent: number | null;
  memory_usage_bytes: number | null;
  memory_limit_bytes: number | null;
}

// ---- Analytics / optimizations ------------------------------------------

export interface OptimizationSuggestion {
  customer?: string | null;
  server_hostname: string;
  type: string; // "downgrade" | "upgrade" | "resize_disk"
  severity: string; // "info" | "warning" | "critical"
  current_type: string | null;
  suggested_type: string | null;
  current_cost: number | null;
  suggested_cost: number | null;
  savings_monthly: number | null;
  reason: string;
  metrics_summary: UtilizationSummary | null;
}

export interface UtilizationSummary {
  cpu_avg_7d: number | null;
  cpu_avg_30d: number | null;
  cpu_peak_7d: number | null;
  ram_avg_7d: number | null;
  ram_avg_30d: number | null;
  ram_peak_7d: number | null;
  data_available_days: number | null;
}

export interface TrendResult {
  hostname: string;
  metric: string;
  weeks: number;
  slope_per_week: number;
  current_value: number;
  predicted_4w: number;
  predicted_12w: number;
  r_squared: number;
  alert: string | null;
}

export interface ServerTypeInfo {
  name: string;
  provider: string;
  cpu_cores: number;
  ram_gb: number;
  disk_gb: number | null;
  cpu_type: string;
  cost_monthly: number | null;
  cost_currency: string;
  location: string | null;
}

// ---- Health/sync ---------------------------------------------------------

export interface HealthResponse {
  status: string;
  last_updated: string | null;
  scheduler_running: boolean;
}

export interface SyncStatusResponse {
  syncing: boolean;
  last_updated: string | null;
}

// ---- Search --------------------------------------------------------------

export interface SearchHit {
  type: "customer" | "server";
  name: string;
  url: string;
  detail?: string;
  status?: string;
}

// ---- Provider stats -----------------------------------------------------

export interface ProviderStats {
  provider: string;
  server_count: number;
  resource_count: number;
}

// ---- Admin entities (settings UI) ---------------------------------------

export interface AdminCustomer {
  id: number;
  name: string;
  slug: string;
  prometheus_url: string | null;
  prometheus_token: string | null;
  grafana_url: string | null;
  grafana_dashboard_uid: string;
  uptime_kuma_url: string | null;
  uptime_kuma_api_key: string | null;
  healthcheck_endpoints: string | null;
  healthcheck_timeout: number;
}

export interface AdminProvider {
  id: number;
  type: string;
  name: string;
  customer_slug: string | null;
  enabled: boolean;
  last_sync_status: string | null;
  last_sync_error: string | null;
  last_sync_at: string | null;
  server_count: number;
}

export interface AdminStaticHost {
  id: number;
  hostname: string;
  customer_slug: string | null;
  project: string;
  environment: string;
  provider: string;
  ip: string | null;
  cost_monthly: number | null;
}

export interface AdminExternalService {
  id: number;
  customer_slug: string | null;
  project: string;
  platform: string;
  name: string;
  description: string | null;
  url: string | null;
  cost_monthly_eur: number | null;
}

export interface ServerCostOverride {
  hostname: string;
  cost_monthly_eur: number;
  note: string | null;
}

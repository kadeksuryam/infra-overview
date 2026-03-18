from __future__ import annotations

from datetime import datetime, timezone

from pydantic import BaseModel, Field


class Container(BaseModel):
    name: str
    image: str
    status: str  # "running", "exited"
    ports: str | None = None
    created: str | None = None
    cpu_percent: float | None = None
    memory_usage_bytes: int | None = None
    memory_limit_bytes: int | None = None


class DiskUsage(BaseModel):
    mountpoint: str
    device: str | None = None
    total_bytes: int
    used_bytes: int
    usage_percent: float


class NetworkInterface(BaseModel):
    name: str
    rx_bytes_per_sec: float
    tx_bytes_per_sec: float


class ServerMetrics(BaseModel):
    cpu_usage_percent: float | None = None
    cpu_cores: int | None = None
    memory_total_bytes: int | None = None
    memory_used_bytes: int | None = None
    memory_usage_percent: float | None = None
    disks: list[DiskUsage] = Field(default_factory=list)
    load_1m: float | None = None
    load_5m: float | None = None
    load_15m: float | None = None
    uptime_seconds: float | None = None
    network: list[NetworkInterface] = Field(default_factory=list)
    process_count: int | None = None
    collected_at: datetime | None = None
    source: str | None = None  # "prometheus", "direct_scrape"


class Resource(BaseModel):
    type: str  # "volume", "floating_ip", "network", "storage_box"
    name: str
    details: dict = Field(default_factory=dict)
    cost_monthly_eur: float | None = None
    provider: str  # "hetzner_cloud", "hetzner_robot", etc.
    attached_to: str | None = None  # server hostname


class ExternalService(BaseModel):
    name: str
    platform: str  # "cloudflare", "mailgun", "sentry", etc.
    description: str | None = None
    url: str | None = None
    cost_monthly_eur: float | None = None


class HealthStatus(BaseModel):
    source: str  # "uptime_kuma", "healthcheck", "probe"
    name: str
    status: str  # "up", "down", "degraded", "maintenance", "unknown"
    url: str | None = None
    last_check: datetime | None = None
    response_time_ms: int | None = None
    check_type: str | None = None  # "http", "tcp", "icmp" (from blackbox module)


class Server(BaseModel):
    hostname: str
    project: str | None = None
    environment: str | None = None
    provider: str  # "hetzner_cloud", "hetzner_robot", "proxmox", "manual"
    status: str = "unknown"  # "running", "off", "unknown"
    ip_public: str | None = None
    ip_private: str | None = None
    ip_wireguard: str | None = None
    server_type: str | None = None
    location: str | None = None
    location_city: str | None = None
    location_country: str | None = None
    network_zone: str | None = None
    cpu_cores: int | None = None
    ram_gb: float | None = None
    disk_gb: int | None = None
    included_traffic_gb: int | None = None
    outgoing_traffic_gb: float | None = None
    current_usage_eur: float | None = None  # billing period cost so far (provider-specific)
    roles: list[str] = Field(default_factory=list)
    containers: list[Container] = Field(default_factory=list)
    health_checks: list[HealthStatus] = Field(default_factory=list)
    resources: list[Resource] = Field(default_factory=list)
    metrics: ServerMetrics | None = None
    cost_monthly_eur: float | None = None
    cost_currency: str = "EUR"
    cost_model: str | None = None  # "monthly_flat", "hourly_on_demand", "reserved_1yr"
    last_seen: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    created: datetime | None = None


class Project(BaseModel):
    name: str
    customer: str
    servers: list[Server] = Field(default_factory=list)
    resources: list[Resource] = Field(default_factory=list)
    external_services: list[ExternalService] = Field(default_factory=list)
    total_cost_monthly_eur: float | None = None


class Customer(BaseModel):
    name: str
    slug: str
    projects: list[Project] = Field(default_factory=list)
    total_cost_monthly_eur: float | None = None


# Intermediate models used by providers/collectors

class DiscoveredServer(BaseModel):
    hostname: str
    provider: str  # provider type: "hetzner_cloud", "hetzner_robot", "aws", etc.
    provider_name: str  # config name / label for this provider connection
    project: str | None = None  # project name (set by provider; e.g. from tags, metadata, or config name)
    status: str = "unknown"
    ip_public: str | None = None
    ip_private: str | None = None
    server_type: str | None = None
    location: str | None = None
    location_city: str | None = None
    location_country: str | None = None
    network_zone: str | None = None
    provider_id: str | None = None
    cpu_cores: int | None = None
    ram_gb: float | None = None
    disk_gb: int | None = None
    included_traffic_gb: int | None = None
    outgoing_traffic_gb: float | None = None
    current_usage_eur: float | None = None
    cost_monthly_eur: float | None = None
    cost_currency: str = "EUR"
    created: datetime | None = None


class DiscoveredResource(BaseModel):
    type: str
    name: str
    provider: str
    provider_name: str
    project: str | None = None  # project name (set by provider)
    details: dict = Field(default_factory=dict)
    cost_monthly_eur: float | None = None
    attached_to: str | None = None


class HostConfig(BaseModel):
    hostname: str
    project: str
    environment: str
    roles: list[str] = Field(default_factory=list)


class ConnectorResult(BaseModel):
    hostname: str
    containers: list[Container] = Field(default_factory=list)
    health_checks: list[HealthStatus] = Field(default_factory=list)
    metrics: ServerMetrics | None = None
    success: bool = True
    error: str | None = None


class ServerTypeInfo(BaseModel):
    name: str  # "cx22", "t3.medium"
    provider: str  # "hetzner_cloud", "aws"
    cpu_cores: int
    ram_gb: float
    disk_gb: int | None = None
    cpu_type: str = "shared"  # "shared", "dedicated"
    cost_monthly: float | None = None
    cost_currency: str = "EUR"
    location: str | None = None


class UtilizationSummary(BaseModel):
    cpu_avg_7d: float | None = None
    cpu_avg_30d: float | None = None
    cpu_peak_7d: float | None = None
    ram_avg_7d: float | None = None
    ram_avg_30d: float | None = None
    ram_peak_7d: float | None = None
    data_available_days: int | None = None  # estimated days of Prometheus data


class OptimizationSuggestion(BaseModel):
    server_hostname: str
    type: str  # "downgrade", "upgrade", "resize_disk"
    severity: str  # "info", "warning", "critical"
    current_type: str | None = None
    suggested_type: str | None = None
    current_cost: float | None = None
    suggested_cost: float | None = None
    savings_monthly: float | None = None
    reason: str
    metrics_summary: UtilizationSummary | None = None


class TrendResult(BaseModel):
    hostname: str
    metric: str  # "cpu", "ram"
    weeks: int  # number of data points used
    slope_per_week: float  # percentage points per week
    current_value: float  # latest weekly average %
    predicted_4w: float  # predicted value in 4 weeks
    predicted_12w: float  # predicted value in 12 weeks
    r_squared: float  # goodness of fit (0-1)
    alert: str | None = None  # "capacity_warning" if predicted to exceed threshold

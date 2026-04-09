"""Pydantic DTOs — direct port of `app/models.py`.

These are NOT Django models; they're the in-memory shapes that providers,
connectors, the reconciler, and the optimizer pass around. The Django ORM
models in `inventory/models.py` (etc.) are the persistence layer; these are
the domain layer.
"""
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
    provider: str
    attached_to: str | None = None  # server hostname


class ExternalServiceDTO(BaseModel):
    name: str
    platform: str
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
    check_type: str | None = None  # "http", "tcp", "icmp"


class Server(BaseModel):
    hostname: str
    project: str | None = None
    environment: str | None = None
    provider: str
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
    current_usage_eur: float | None = None
    roles: list[str] = Field(default_factory=list)
    containers: list[Container] = Field(default_factory=list)
    health_checks: list[HealthStatus] = Field(default_factory=list)
    resources: list[Resource] = Field(default_factory=list)
    metrics: ServerMetrics | None = None
    cost_monthly_eur: float | None = None
    cost_currency: str = "EUR"
    cost_model: str | None = None
    last_seen: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    created: datetime | None = None


class Project(BaseModel):
    name: str
    customer: str
    servers: list[Server] = Field(default_factory=list)
    resources: list[Resource] = Field(default_factory=list)
    external_services: list[ExternalServiceDTO] = Field(default_factory=list)
    total_cost_monthly_eur: float | None = None


class CustomerDTO(BaseModel):
    name: str
    slug: str
    projects: list[Project] = Field(default_factory=list)
    total_cost_monthly_eur: float | None = None


# --- Intermediate DTOs returned by providers/collectors -------------------


class DiscoveredServer(BaseModel):
    hostname: str
    provider: str
    provider_name: str
    project: str | None = None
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
    project: str | None = None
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
    name: str
    provider: str
    cpu_cores: int
    ram_gb: float
    disk_gb: int | None = None
    cpu_type: str = "shared"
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
    data_available_days: int | None = None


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
    metric: str
    weeks: int
    slope_per_week: float
    current_value: float
    predicted_4w: float
    predicted_12w: float
    r_squared: float
    alert: str | None = None

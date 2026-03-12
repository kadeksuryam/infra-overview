from __future__ import annotations

from datetime import datetime, timezone


def _utc_now() -> str:
    """Return current UTC time as ISO format string."""
    return datetime.now(timezone.utc).isoformat()


SCHEMA = """
CREATE TABLE IF NOT EXISTS customers (
    slug TEXT PRIMARY KEY,
    data TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS collection_runs (
    id SERIAL PRIMARY KEY,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL DEFAULT 'running',
    errors TEXT
);

CREATE TABLE IF NOT EXISTS admin_providers (
    id SERIAL PRIMARY KEY,
    type TEXT NOT NULL,
    name TEXT NOT NULL UNIQUE,
    customer_slug TEXT,
    credentials TEXT NOT NULL,
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    last_sync_status TEXT,
    last_sync_error TEXT,
    last_sync_at TEXT,
    server_count INTEGER DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS admin_customers (
    id SERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    slug TEXT NOT NULL UNIQUE,
    prometheus_url TEXT,
    prometheus_token TEXT,
    node_exporter_port INTEGER DEFAULT 9100,
    cadvisor_port INTEGER DEFAULT 8080,
    grafana_url TEXT,
    grafana_dashboard_uid TEXT DEFAULT 'node-exporter',
    uptime_kuma_url TEXT,
    uptime_kuma_api_key TEXT,
    healthcheck_endpoints TEXT,
    healthcheck_timeout INTEGER DEFAULT 5,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS admin_static_hosts (
    id SERIAL PRIMARY KEY,
    hostname TEXT NOT NULL UNIQUE,
    customer_slug TEXT,
    project TEXT NOT NULL,
    environment TEXT NOT NULL,
    provider TEXT NOT NULL,
    ip TEXT,
    cost_monthly DOUBLE PRECISION,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS admin_external_services (
    id SERIAL PRIMARY KEY,
    customer_slug TEXT,
    project TEXT NOT NULL,
    platform TEXT NOT NULL,
    name TEXT NOT NULL,
    description TEXT,
    url TEXT,
    cost_monthly_eur DOUBLE PRECISION,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cached_utilization (
    hostname TEXT PRIMARY KEY,
    data TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cached_optimizations (
    server_hostname TEXT PRIMARY KEY,
    data TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS server_type_catalog (
    name TEXT NOT NULL,
    provider TEXT NOT NULL,
    cpu_cores INTEGER NOT NULL,
    ram_gb DOUBLE PRECISION NOT NULL,
    disk_gb INTEGER,
    cpu_type TEXT DEFAULT 'shared',
    cost_monthly DOUBLE PRECISION,
    cost_currency TEXT DEFAULT 'EUR',
    location TEXT,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (name, provider)
);

CREATE TABLE IF NOT EXISTS cached_trends (
    hostname TEXT NOT NULL,
    metric TEXT NOT NULL,
    data TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (hostname, metric)
);

CREATE TABLE IF NOT EXISTS revoked_sessions (
    token_hash TEXT PRIMARY KEY,
    revoked_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_revoked_sessions_at ON revoked_sessions(revoked_at);
CREATE INDEX IF NOT EXISTS idx_customers_slug ON customers(slug);
CREATE INDEX IF NOT EXISTS idx_admin_providers_name ON admin_providers(name);
CREATE INDEX IF NOT EXISTS idx_admin_providers_customer ON admin_providers(customer_slug);
CREATE INDEX IF NOT EXISTS idx_admin_static_hosts_hostname ON admin_static_hosts(hostname);
CREATE INDEX IF NOT EXISTS idx_admin_static_hosts_customer ON admin_static_hosts(customer_slug);
CREATE INDEX IF NOT EXISTS idx_admin_external_services_customer ON admin_external_services(customer_slug);
CREATE INDEX IF NOT EXISTS idx_cached_utilization_hostname ON cached_utilization(hostname);
CREATE INDEX IF NOT EXISTS idx_cached_optimizations_hostname ON cached_optimizations(server_hostname);
CREATE INDEX IF NOT EXISTS idx_cached_trends_hostname ON cached_trends(hostname);
"""

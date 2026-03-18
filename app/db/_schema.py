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

CREATE TABLE IF NOT EXISTS server_cost_overrides (
    hostname TEXT PRIMARY KEY,
    cost_monthly_eur DOUBLE PRECISION NOT NULL,
    note TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS health_check_history (
    id BIGSERIAL PRIMARY KEY,
    customer_slug TEXT NOT NULL,
    hostname TEXT NOT NULL,
    check_name TEXT NOT NULL,
    check_type TEXT NOT NULL,
    status TEXT NOT NULL,
    response_time_ms INTEGER,
    checked_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS health_incidents (
    id BIGSERIAL PRIMARY KEY,
    customer_slug TEXT NOT NULL,
    hostname TEXT NOT NULL,
    check_name TEXT NOT NULL,
    check_type TEXT NOT NULL,
    started_at TIMESTAMPTZ NOT NULL,
    ended_at TIMESTAMPTZ,
    previous_status TEXT NOT NULL,
    incident_status TEXT NOT NULL,
    duration_seconds INTEGER
);

CREATE TABLE IF NOT EXISTS cached_uptime (
    hostname TEXT NOT NULL,
    check_name TEXT NOT NULL,
    uptime_24h DOUBLE PRECISION,
    uptime_7d DOUBLE PRECISION,
    uptime_30d DOUBLE PRECISION,
    total_checks_24h INTEGER,
    total_checks_7d INTEGER,
    total_checks_30d INTEGER,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (hostname, check_name)
);

CREATE INDEX IF NOT EXISTS idx_revoked_sessions_at ON revoked_sessions(revoked_at);
CREATE INDEX IF NOT EXISTS idx_admin_providers_name ON admin_providers(name);
CREATE INDEX IF NOT EXISTS idx_admin_providers_customer ON admin_providers(customer_slug);
CREATE INDEX IF NOT EXISTS idx_admin_static_hosts_hostname ON admin_static_hosts(hostname);
CREATE INDEX IF NOT EXISTS idx_admin_static_hosts_customer ON admin_static_hosts(customer_slug);
CREATE INDEX IF NOT EXISTS idx_admin_external_services_customer ON admin_external_services(customer_slug);
CREATE INDEX IF NOT EXISTS idx_cached_utilization_hostname ON cached_utilization(hostname);
CREATE INDEX IF NOT EXISTS idx_cached_optimizations_hostname ON cached_optimizations(server_hostname);
CREATE INDEX IF NOT EXISTS idx_cached_trends_hostname ON cached_trends(hostname);
CREATE INDEX IF NOT EXISTS idx_hch_host_name_time ON health_check_history (hostname, check_name, checked_at DESC);
CREATE INDEX IF NOT EXISTS idx_hch_customer_time ON health_check_history (customer_slug, checked_at DESC);
CREATE INDEX IF NOT EXISTS idx_hch_checked_at ON health_check_history (checked_at);
CREATE INDEX IF NOT EXISTS idx_hi_host_name ON health_incidents (hostname, check_name, started_at DESC);
CREATE INDEX IF NOT EXISTS idx_hi_ongoing ON health_incidents (customer_slug) WHERE ended_at IS NULL;
"""

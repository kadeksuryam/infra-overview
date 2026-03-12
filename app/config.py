from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml

logger = logging.getLogger(__name__)


@dataclass
class CustomerConfig:
    name: str
    slug: str
    projects: list[str]


@dataclass
class ExternalServiceConfig:
    project: str
    platform: str
    name: str
    description: str | None = None
    url: str | None = None
    cost_monthly_eur: float | None = None


@dataclass
class ProviderConfig:
    type: str
    name: str
    # Remaining fields are provider-specific
    extras: dict = field(default_factory=dict)

    def resolve_env(self, key: str) -> str | None:
        env_var = self.extras.get(key)
        if env_var is None:
            return None
        return os.environ.get(env_var)


@dataclass
class StaticHostConfig:
    hostname: str
    project: str
    environment: str
    provider: str
    ip: str | None = None
    cost_monthly: float | None = None


@dataclass
class InfraRepoConfig:
    url: str
    branch: str = "main"
    hostcfg_path: str = "hostcfg"
    peers_path: str = "hostcfg/wg-hub/peers.yml"


@dataclass
class PrometheusConfig:
    enabled: bool = False
    url: str | None = None
    token: str | None = None
    timeout_seconds: int = 10


@dataclass
class NodeMetricsConfig:
    enabled: bool = True
    node_exporter_port: int = 9100
    cadvisor_port: int = 8080
    timeout_seconds: int = 5
    skip_hosts: list[str] = field(default_factory=list)


@dataclass
class GrafanaConfig:
    url: str | None = None
    dashboard_uid: str = "node-exporter"


@dataclass
class UptimeKumaConfig:
    enabled: bool = False
    url: str | None = None
    api_key: str | None = None


@dataclass
class HealthcheckEndpoint:
    hostname: str
    url: str
    expected_status: int = 200


@dataclass
class HealthcheckConfig:
    enabled: bool = False
    timeout_seconds: int = 5
    endpoints: list[HealthcheckEndpoint] = field(default_factory=list)


@dataclass
class ConnectorsConfig:
    prometheus: PrometheusConfig = field(default_factory=PrometheusConfig)
    node_metrics: NodeMetricsConfig = field(default_factory=NodeMetricsConfig)
    uptime_kuma: UptimeKumaConfig = field(default_factory=UptimeKumaConfig)
    healthchecks: HealthcheckConfig = field(default_factory=HealthcheckConfig)
    grafana: GrafanaConfig = field(default_factory=GrafanaConfig)


@dataclass
class AppConfig:
    customers: list[CustomerConfig]
    external_services: list[ExternalServiceConfig]
    providers: list[ProviderConfig]
    static_hosts: list[StaticHostConfig]
    infra_repo: InfraRepoConfig | None
    connectors: ConnectorsConfig
    poll_interval_seconds: int = 300
    database_path: str = "/app/data/overview.db"
    database_url: str = ""

    def customer_for_project(self, project: str) -> CustomerConfig | None:
        for c in self.customers:
            if project in c.projects:
                return c
        return None

    def external_services_for_project(self, project: str) -> list[ExternalServiceConfig]:
        return [s for s in self.external_services if s.project == project]


def load_bootstrap_config(path: str | Path) -> AppConfig:
    """Load only bootstrap settings from config.yaml.

    Returns an AppConfig with infra_repo, poll_interval, database_path
    but empty entity lists and disabled connectors. Entity data comes
    from the admin DB after seeding.
    """
    path = Path(path)
    with open(path) as f:
        raw = yaml.safe_load(f)

    if not isinstance(raw, dict):
        raise ValueError("Config must be a YAML mapping")

    infra_repo = None
    if "infra_repo" in raw and raw["infra_repo"]:
        ir = raw["infra_repo"]
        infra_repo = InfraRepoConfig(
            url=ir["url"],
            branch=ir.get("branch", "main"),
            hostcfg_path=ir.get("hostcfg_path", "hostcfg"),
            peers_path=ir.get("peers_path", "hostcfg/wg-hub/peers.yml"),
        )

    database_url = os.environ.get("DATABASE_URL") or raw.get("database_url", "")
    database_path = raw.get("database_path", "/app/data/overview.db")

    return AppConfig(
        customers=[],
        external_services=[],
        providers=[],
        static_hosts=[],
        infra_repo=infra_repo,
        connectors=ConnectorsConfig(),
        poll_interval_seconds=raw.get("poll_interval_seconds", 300),
        database_path=database_path,
        database_url=database_url,
    )


def load_config_from_env() -> AppConfig:
    """Build AppConfig purely from environment variables. No config.yaml needed."""
    database_url = os.environ.get("DATABASE_URL", "")

    infra_repo = None
    infra_url = os.environ.get("INFRA_REPO_URL")
    if infra_url:
        infra_repo = InfraRepoConfig(
            url=infra_url,
            branch=os.environ.get("INFRA_REPO_BRANCH", "main"),
            hostcfg_path=os.environ.get("INFRA_REPO_HOSTCFG_PATH", "hostcfg"),
            peers_path=os.environ.get("INFRA_REPO_PEERS_PATH", "hostcfg/wg-hub/peers.yml"),
        )

    return AppConfig(
        customers=[],
        external_services=[],
        providers=[],
        static_hosts=[],
        infra_repo=infra_repo,
        connectors=ConnectorsConfig(),
        poll_interval_seconds=int(os.environ.get("POLL_INTERVAL_SECONDS", "300")),
        database_path=os.environ.get("DATABASE_PATH", "/app/data/overview.db"),
        database_url=database_url,
    )


def _resolve_env(value: str) -> str | None:
    return os.environ.get(value)


def load_config(path: str | Path) -> AppConfig:
    path = Path(path)
    with open(path) as f:
        raw = yaml.safe_load(f)

    if not isinstance(raw, dict):
        raise ValueError("Config must be a YAML mapping")

    # Customers
    customers = []
    for entry in raw.get("customers", []):
        customers.append(CustomerConfig(
            name=entry["name"],
            slug=entry["slug"],
            projects=entry.get("projects", []),
        ))

    # External services
    external_services = []
    for entry in raw.get("external_services", []):
        external_services.append(ExternalServiceConfig(
            project=entry["project"],
            platform=entry["platform"],
            name=entry["name"],
            description=entry.get("description"),
            url=entry.get("url"),
            cost_monthly_eur=entry.get("cost_monthly_eur"),
        ))

    # Providers
    providers = []
    for entry in raw.get("providers", []):
        ptype = entry["type"]
        pname = entry["name"]
        extras = {k: v for k, v in entry.items() if k not in ("type", "name")}
        providers.append(ProviderConfig(type=ptype, name=pname, extras=extras))

    # Static hosts
    static_hosts = []
    for entry in raw.get("static_hosts", []):
        static_hosts.append(StaticHostConfig(
            hostname=entry["hostname"],
            project=entry["project"],
            environment=entry["environment"],
            provider=entry["provider"],
            ip=entry.get("ip"),
        ))

    # Infra repo
    infra_repo = None
    if "infra_repo" in raw and raw["infra_repo"]:
        ir = raw["infra_repo"]
        infra_repo = InfraRepoConfig(
            url=ir["url"],
            branch=ir.get("branch", "main"),
            hostcfg_path=ir.get("hostcfg_path", "hostcfg"),
            peers_path=ir.get("peers_path", "hostcfg/wg-hub/peers.yml"),
        )

    # Connectors
    connectors_raw = raw.get("connectors", {})
    connectors = ConnectorsConfig()

    if "prometheus" in connectors_raw:
        pm = connectors_raw["prometheus"]
        connectors.prometheus = PrometheusConfig(
            enabled=pm.get("enabled", False),
            url=pm.get("url"),
            token=_resolve_env(pm["token_env"]) if "token_env" in pm else pm.get("token"),
            timeout_seconds=pm.get("timeout_seconds", 10),
        )

    if "node_metrics" in connectors_raw:
        nm = connectors_raw["node_metrics"]
        connectors.node_metrics = NodeMetricsConfig(
            enabled=nm.get("enabled", True),
            node_exporter_port=nm.get("node_exporter_port", 9100),
            cadvisor_port=nm.get("cadvisor_port", 8080),
            timeout_seconds=nm.get("timeout_seconds", 5),
            skip_hosts=nm.get("skip_hosts", []),
        )

    if "grafana" in connectors_raw:
        gr = connectors_raw["grafana"]
        connectors.grafana = GrafanaConfig(
            url=gr.get("url"),
            dashboard_uid=gr.get("dashboard_uid", "node-exporter"),
        )

    if "uptime_kuma" in connectors_raw:
        uk = connectors_raw["uptime_kuma"]
        connectors.uptime_kuma = UptimeKumaConfig(
            enabled=uk.get("enabled", False),
            url=_resolve_env(uk["url_env"]) if "url_env" in uk else None,
            api_key=_resolve_env(uk["api_key_env"]) if "api_key_env" in uk else None,
        )

    if "healthchecks" in connectors_raw:
        hc = connectors_raw["healthchecks"]
        endpoints = []
        for ep in hc.get("endpoints", []):
            endpoints.append(HealthcheckEndpoint(
                hostname=ep["hostname"],
                url=ep["url"],
                expected_status=ep.get("expected_status", 200),
            ))
        connectors.healthchecks = HealthcheckConfig(
            enabled=hc.get("enabled", False),
            timeout_seconds=hc.get("timeout_seconds", 5),
            endpoints=endpoints,
        )

    database_url = os.environ.get("DATABASE_URL") or raw.get("database_url", "")
    database_path = raw.get("database_path", "/app/data/overview.db")

    return AppConfig(
        customers=customers,
        external_services=external_services,
        providers=providers,
        static_hosts=static_hosts,
        infra_repo=infra_repo,
        connectors=connectors,
        poll_interval_seconds=raw.get("poll_interval_seconds", 300),
        database_path=database_path,
        database_url=database_url,
    )

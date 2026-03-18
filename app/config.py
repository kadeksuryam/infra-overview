from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field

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
    database_url: str = ""

    def customer_for_project(self, project: str) -> CustomerConfig | None:
        for c in self.customers:
            if project in c.projects:
                return c
        return None

    def external_services_for_project(self, project: str) -> list[ExternalServiceConfig]:
        return [s for s in self.external_services if s.project == project]


def load_config_from_env() -> AppConfig:
    """Build AppConfig purely from environment variables."""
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
        database_url=database_url,
    )


